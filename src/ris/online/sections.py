"""Section-aware local parsing of arbitrary arXiv papers (P2.16).

* Source: the arXiv e-print (LaTeX) when it exists, read in memory and never extracted. A PDF-only submission falls
  back to the PDF's text layer with numbered-heading detection.
* Each section gets a kind: abstract, introduction, related_work, method, experiments, ablation, discussion,
  limitations, conclusion, references, appendix or other, and a locator (archive or PDF hash plus character span or
  pages).
* Retention follows the paper's license (docs/architecture/v2-scholarly-api-audit.md): under CC BY, CC BY-SA or CC0
  the source bytes go to the content-addressed store and section text is kept. Otherwise the text is parsed in
  memory and only derived data is kept: the full-text index, a short excerpt, locators and the source SHA-256.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

PARSER = "ris.online.sections@7"  # @7: "\\\\[1.5mm]" line breaks no longer read as display maths
# @6: withdrawal detected by the newest version having no files
# @5: code links read from the LaTeX (\\href, \\url, comments skipped) with their role
# @4: Greek letters and symbols kept in text; references resolved to numbers
# earlier: @2: tables, figure mentions, raw equation context, bibliography; @3: sentence ends
PERMISSIVE = ("creativecommons.org/licenses/by/", "creativecommons.org/licenses/by-sa/",
              "creativecommons.org/publicdomain/zero/")
KINDS = [
    ("abstract", r"^abstract$"),
    ("introduction", r"introduction|^overview$|^motivation$"),
    ("related_work", r"related work|background|prior work|literature"),
    ("ablation", r"ablation"),
    ("limitations", r"limitation"),
    ("experiments", r"experiment|evaluation|results|benchmark|empirical"),
    ("method", r"method|approach|model|architecture|framework|proposed|preliminar|formulation|algorithm|design"),
    ("discussion", r"discussion|analysis"),
    ("conclusion", r"conclusion|summary|future work"),
    ("references", r"^references$|bibliography"),
    ("appendix", r"appendix|supplementary|supplemental"),
]


@dataclass
class Section:
    ord: int
    kind: str
    title: str
    text: str
    locator: dict = field(default_factory=dict)


@dataclass
class Parsed:
    paper_id: str
    revision: str
    source_kind: str                 # latex | pdf
    source_sha256: str
    retained: bool
    license_url: str | None
    sections: list[Section]
    equations: list[dict] = field(default_factory=list)
    figures: list[dict] = field(default_factory=list)   # LaTeX figure captions (numbers resolved later, if at all)
    links: list[str] = field(default_factory=list)       # code links found in the text
    tables: list[dict] = field(default_factory=list)     # LaTeX result tables (ris.online.tables)
    bibliography: int = 0                                # number of bibliography entries, when known
    categories: list[str] = field(default_factory=list)  # arXiv categories, primary first
    flags: list[str] = field(default_factory=list)       # e.g. "withdrawn", from the authors' arXiv comment
    code_links: list[dict] = field(default_factory=list)  # {url, role: official | cited, context} from the source


def kind_of(title: str) -> str:
    t = re.sub(r"[^a-z ]+", " ", (title or "").lower()).strip()
    for kind, rx in KINDS:
        if re.search(rx, t):
            return kind
    return "other"


def permissive(license_url: str | None) -> bool:
    return any(p in (license_url or "") for p in PERMISSIVE)


CODE_CUE = re.compile(r"\b(our|the|all)\s+(source\s+)?(code|implementation|models?)\b.{0,60}\b(available|released?|public)"
                      r"|\bcode\s+(and\s+[\w-]+\s+)?(is|are|will\s+be)\s+(made\s+)?(publicly\s+)?(available|released)"
                      r"|\b(we|will)\s+(publicly\s+)?release\b|\bproject\s+page\b|\bopen[- ]sourced?\b"
                      r"|\bavailable\s+(at|on|from)\b|\bcode\s*:|\bour\b[^.]{0,40}\brelease", re.I | re.S)
# A label right before the link: "Code: ...", \metadata[Code]{\url{...}}, a "Repository & \url{...}" table row.
CODE_LABEL = re.compile(r"\b(code|repository|repo|implementation|github)\b[^.\n]{0,25}$", re.I)
GITHUB_URL = re.compile(r"https?://(?:www\.)?github\.com/[\w.-]+/[\w.-]+")


def code_links(text: str, plain=None) -> list[dict]:
    """GitHub links in a paper's LaTeX (or text), each with the sentence around it and its role: ``official`` when
    the authors say it holds their code or release ("Our code is available at ..."), else ``cited`` (a tool, model
    or dataset the paper uses). Commented-out LaTeX is skipped; \\href and \\url targets are read as links."""
    body = re.sub(r"(?<!\\)%.*", "", text)
    out: dict[str, dict] = {}
    for m in GITHUB_URL.finditer(body):
        url = re.sub(r"\.git$", "", m.group(0).rstrip(".")).rstrip(".")
        before = body[max(0, m.start() - 300):m.start()]
        ends = list(re.finditer(r"[.!?]\}?\s|\n\s*\n", before))  # the link's own sentence only
        ctx = before[ends[-1].end():] if ends else before
        ctx += body[m.start():m.end() + 120].split(". ")[0]
        ctx = re.sub(r"\s+", " ", plain(ctx) if plain else ctx).strip()
        label = body[max(0, m.start() - 40):m.start()]
        role = "official" if CODE_CUE.search(ctx) or CODE_LABEL.search(label) else "cited"
        key = "/".join(url.split("/")[3:5]).lower()
        if key not in out or (role == "official" and out[key]["role"] != "official"):
            out[key] = {"url": url, "role": role, "context": ctx[-260:]}
    return sorted(out.values(), key=lambda d: d["role"] != "official")[:10]


def from_latex(blob: bytes) -> tuple[list[Section], list[dict], list[dict]]:
    full = from_latex_full(blob)
    return full["sections"], full["equations"], full["figures"]


REF = r"\\(?:ref|cref|Cref|autoref)\*?\{([^}]*)\}"

# Symbols that plain text would otherwise lose ("bounds $\alpha$ and $\beta$" must not become "bounds and").
SYMBOLS = {"alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε", "varepsilon": "ε", "zeta": "ζ",
           "eta": "η", "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν",
           "xi": "ξ", "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "φ", "varphi": "φ",
           "chi": "χ", "psi": "ψ", "omega": "ω", "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
           "Pi": "Π", "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω", "times": "×", "cdot": "·", "leq": "≤",
           "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "approx": "≈", "sim": "∼", "infty": "∞", "in": "∈",
           "rightarrow": "→", "to": "→", "leftarrow": "←", "pm": "±", "ell": "ℓ", "nabla": "∇", "partial": "∂",
           "sum": "Σ", "prod": "Π", "sqrt": "√"}


def readable(latex: str, numbers: dict[str, str] | None = None) -> str:
    """LaTeX to text for V2 (figures.latex.plain stays as it is for the qualified V1 figure records): keeps Greek
    letters and common symbols, keeps escaped underscores and percent signs, and replaces a reference by the number
    LaTeX prints for it ("Table~\\ref{tab:x}" -> "Table 4"); an unknown label is dropped as before."""
    from ris.figures import latex as lx

    t = re.sub(REF, lambda r: (numbers or {}).get(r.group(1), ""), latex)
    t = re.sub(r"\\([A-Za-z]+)(?![A-Za-z])", lambda m: SYMBOLS.get(m.group(1), m.group(0)), t)
    t = t.replace("\\_", "_").replace("\\%", "%").replace("\\&", "&")
    return lx.plain(t)


def _numbers(doc: str, figure_labels: list[list[str]]) -> dict[str, str]:
    """The number LaTeX prints for each figure and table label (a label belongs to the float it sits in)."""
    out = {}
    for n, labels in enumerate(figure_labels, start=1):
        for lab in labels:
            out.setdefault(lab, str(n))
    for n, m in enumerate(re.finditer(r"\\begin\{table\*?\}(.*?)\\end\{table\*?\}", doc, re.S), start=1):
        for lab in re.findall(r"\\label\{([^}]*)\}", m.group(1)):
            out.setdefault(lab, str(n))
    return out


def _raw_context(files: dict[str, str], loc: dict, before: int = 700, after: int = 500) -> tuple[str, str]:
    text = files.get(loc.get("file") or "", "")
    lines = text.split("\n")
    start = sum(len(x) + 1 for x in lines[:max(0, loc.get("line_start", 1) - 1)])
    end = sum(len(x) + 1 for x in lines[:loc.get("line_end", loc.get("line_start", 1))])
    strip = lambda t: re.sub(r"(?<!\\)%[^\n]*", "", t)  # noqa: E731
    return strip(text[max(0, start - before):start]), strip(text[end:end + after])


def _bibliography(blob: bytes) -> int:
    """Entries in the e-print's compiled bibliography (.bbl), or else its .bib files. 0 when neither is included."""
    import io
    import tarfile

    try:
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as tar:
            texts = {m.name: tar.extractfile(m).read().decode("utf-8", "replace") for m in tar.getmembers()
                     if m.isfile() and m.name.endswith((".bbl", ".bib")) and m.size < 5_000_000}
    except (tarfile.TarError, OSError, EOFError):
        return 0
    bbl = sum(len(re.findall(r"\\bibitem\b", t)) for n, t in texts.items() if n.endswith(".bbl"))
    return bbl or sum(len(re.findall(r"^\s*@\w+\s*\{", t, re.M)) for n, t in texts.items() if n.endswith(".bib"))


def from_latex_full(blob: bytes) -> dict:
    """One parse of an e-print: sections, equations (with the raw LaTeX around them, for variable definitions), figures
    (with the sentences that cite them), result tables and the bibliography size."""
    from ris.figures import latex as lx
    from ris.modelarch.align import equations, tex_files
    from ris.online import tables as tb

    tex, assets = lx.read_eprint(blob)
    main = lx.main_file(tex)
    if main is None:
        return {"sections": [], "equations": [], "figures": [], "tables": [], "bibliography": 0, "code_links": []}
    doc = lx.expand(tex, main)
    sha = hashlib.sha256(blob).hexdigest()
    latex_figures = lx.figures(tex, assets)
    numbers = _numbers(doc, [f.labels for f in latex_figures])

    def plain(t: str) -> str:
        return readable(t, numbers)

    sections: list[Section] = []
    m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", doc, re.S)
    if m:
        sections.append(Section(0, "abstract", "Abstract", plain(m.group(1)),
                                {"source": "latex", "archive_sha256": sha, "span": [m.start(1), m.end(1)]}))
    heads = [(h.start(), h.end(), lx.balanced(doc, h.end() - 1)) for h in
             re.finditer(r"\\section\*?\s*(?:\[[^\]]*\])?\s*\{", doc)]
    appendix = doc.find("\\appendix")
    for i, (start, _end, (title, body_start)) in enumerate(heads):
        stop = heads[i + 1][0] if i + 1 < len(heads) else len(doc)
        stop = min(stop, doc.find("\\end{document}") if "\\end{document}" in doc[start:] else stop)
        text = plain(re.sub(r"\\begin\{(figure|table)\*?\}.*?\\end\{\1\*?\}", " ", doc[body_start:stop], flags=re.S))
        title_plain = plain(title)
        kind = "appendix" if 0 <= appendix < start else kind_of(title_plain)
        sections.append(Section(len(sections), kind, title_plain or f"Section {i + 1}", text,
                                {"source": "latex", "archive_sha256": sha, "span": [body_start, stop]}))
    files = tex_files(blob)
    eqs = equations(files, sha)[:40]
    for e in eqs:
        e["raw_before"], e["raw_after"] = _raw_context(files, e["locator"])
    body = re.sub(r"\\begin\{(figure|table)\*?\}.*?\\end\{\1\*?\}", lambda m: " " * len(m.group(0)), doc, flags=re.S)
    figs = []
    for n, f in enumerate(latex_figures, start=1):
        mentions = []
        for lab in f.labels:
            for m in re.finditer(REF, body):
                if m.group(1) != lab:
                    continue
                window = body[max(0, m.start() - 1500):m.start()]
                ends = list(re.finditer(r"[.!?]\s|\n\s*\n", window))
                a = m.start() - len(window) + (ends[-1].end() if ends else 0)
                nxt = re.search(r"[.!?](\s|$)|\n\s*\n", body[m.end():m.end() + 1500])
                b = m.end() + (nxt.start() + 1 if nxt else 200)
                sent = re.sub(r"\s+", " ", plain(body[a:b])).strip()  # the authors' own word, with the number
                if 30 <= len(sent) <= 500 and sent not in mentions:
                    mentions.append(sent)
        figs.append({"caption": plain(f.captions[0]) if f.captions else "", "labels": f.labels, "section": f.section,
                     "order": n, "mentions": mentions[:4]})
    spans = [(sec.locator["span"][0], sec.locator["span"][1], sec.title) for sec in sections if sec.locator.get("span")]
    tables = tb.extract(doc, plain, spans)
    bib = _bibliography(blob)
    return {"sections": sections, "equations": eqs, "figures": figs, "tables": tables, "bibliography": bib,
            "code_links": code_links(doc, plain)}


HEADING = re.compile(r"^(?:(\d+(?:\.\d+)*)\.?\s+)?([A-Z][A-Za-z0-9 ,:&()/-]{2,70})$")
UNNUMBERED = {"abstract", "references", "acknowledgments", "acknowledgements", "appendix", "conclusion",
              "conclusions", "introduction", "related work", "limitations"}


def from_pdf(data: bytes) -> list[Section]:
    from ris.extraction.pdf_native import page_texts

    sha = hashlib.sha256(data).hexdigest()
    sections: list[Section] = []
    cur = Section(0, "other", "Front matter", "", {"source": "pdf", "pdf_sha256": sha, "pages": [1, 1]})
    for page in page_texts(data):
        for line in page.text.splitlines():
            ln = line.strip()
            m = HEADING.match(ln)
            top_level = m and ((m.group(1) and "." not in m.group(1)) or m.group(2).lower() in UNNUMBERED)
            if top_level and len(ln.split()) <= 8:
                if cur.text.strip():
                    sections.append(cur)
                title = m.group(2).strip()
                cur = Section(len(sections), kind_of(title), title, "",
                              {"source": "pdf", "pdf_sha256": sha, "pages": [page.page, page.page]})
            else:
                cur.text += ln + "\n"
                cur.locator["pages"][1] = page.page
    if cur.text.strip():
        sections.append(cur)
    return sections


def parse_arxiv(arxiv_id: str, *, client=None, license_url: str | None = None,
                revision: str | None = None) -> tuple[Parsed, dict]:
    """Fetch and parse one paper, the latest revision unless ``revision`` (e.g. "v1") is given. Returns the parse and
    the raw bytes kept only for this call (for figures)."""
    from ris.sources.arxiv import ArxivClient

    client = client or ArxivClient()
    (entry,), _ = client.metadata([arxiv_id], snapshot=False)
    if revision and not re.fullmatch(r"v\d{1,3}", revision):
        raise ValueError(f"revision like v1 expected, got {revision!r}")
    revision = revision or f"v{entry.latest_version}"
    base = entry.arxiv.base
    from ris.sources.http import FetchError

    notes = []
    while True:  # a withdrawal notice (or any version without files) has no source: use the version before it
        try:
            blob, media = client.fetch(f"https://arxiv.org/e-print/{base}{revision}", "application/x-eprint")
            break
        except FetchError as exc:
            n = int(revision[1:])
            if exc.status != 404 or n <= 1:
                raise
            notes.append(f"{revision} has no files on arXiv")
            revision = f"v{n - 1}"
    if not notes and int(revision[1:]) < entry.latest_version:  # an older version: is the newest a withdrawal?
        import httpx

        try:
            r = httpx.head(f"https://arxiv.org/e-print/{base}v{entry.latest_version}", follow_redirects=True,
                           timeout=20.0, headers={"User-Agent": "ris-research-assistant"})
            if r.status_code == 404:
                notes.append(f"v{entry.latest_version} has no files on arXiv")
        except httpx.HTTPError:
            pass
    keep = permissive(license_url)
    sections, eqs, figs, kind, tables, bib = [], [], [], "latex", [], 0
    if media != "application/pdf":
        full = from_latex_full(blob)
        sections, eqs, figs, tables, bib = (full["sections"], full["equations"], full["figures"], full["tables"],
                                            full["bibliography"])
        found_links = full["code_links"]
    raw = {"eprint": blob, "eprint_media": media}
    if not sections:  # PDF-only submission or no usable LaTeX
        pdf = blob if media == "application/pdf" else client.fetch(f"https://arxiv.org/pdf/{base}{revision}",
                                                                   "application/pdf")[0]
        sections, kind, raw["pdf"] = from_pdf(pdf), "pdf", pdf
        blob = pdf
    if kind != "latex" or not sections:  # a PDF's text: the same roles from the words around each link
        found_links = code_links(" ".join(s.text for s in sections))
    links = [d["url"] for d in found_links]
    parsed = Parsed(paper_id=f"arxiv:{base}", revision=revision, source_kind=kind,
                    source_sha256=hashlib.sha256(blob).hexdigest(), retained=keep, license_url=license_url,
                    sections=sections, equations=eqs, figures=figs, links=links, code_links=found_links,
                    tables=tables, bibliography=bib,
                    categories=[c for c in [entry.primary_category, *entry.categories] if c][:6],
                    # the newest version having no files is how arXiv records a withdrawal
                    flags=(["withdrawn"] if re.search(r"\bwithdrawn\b", entry.comment or "", re.I)
                           or (notes and notes[0].startswith(f"v{entry.latest_version} ")) else [])
                    + [f"analysed {revision}: " + "; ".join(notes)] * bool(notes))
    return parsed, raw


def store(conn, parsed: Parsed, *, scope: str = "global", artifact_store=None, raw: dict | None = None) -> int:
    """Persist the parse in shared memory (inside the caller's transaction). Bytes go to the artifact store only when
    the license permits. Returns the number of sections written."""
    if parsed.retained and artifact_store is not None and raw:
        for key in ("eprint", "pdf"):
            if raw.get(key):
                artifact_store.put(raw[key], media_type="application/pdf" if key == "pdf" else "application/x-eprint",
                                   source_uri=f"{parsed.paper_id}{parsed.revision}#{key}")
    conn.execute("""INSERT INTO paper_revisions VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                 (parsed.paper_id, parsed.revision, parsed.source_kind, parsed.source_sha256, parsed.retained))
    conn.execute("UPDATE papers SET retain_bytes=%s, license_url=COALESCE(license_url, %s) WHERE paper_id=%s",
                 (parsed.retained, parsed.license_url, parsed.paper_id))
    # one parse per revision: a newer parser replaces the sections an older one wrote (section ids omit the parser)
    conn.execute("DELETE FROM sections WHERE paper_id=%s AND revision=%s", (parsed.paper_id, parsed.revision))
    for s in parsed.sections:
        sid = f"{parsed.paper_id}{parsed.revision}#s{s.ord}"
        conn.execute(
            """INSERT INTO sections(section_id, paper_id, revision, parser, ord, kind, title, body, locator, scope,
                                    retained, excerpt, tsv)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                       setweight(to_tsvector('english', %s), 'A') || setweight(to_tsvector('english', %s), 'B'))""",
            (sid, parsed.paper_id, parsed.revision, PARSER, s.ord, s.kind, s.title,
             s.text if parsed.retained else "", _json(s.locator), scope, parsed.retained, _excerpt(s.text),
             s.title, s.text[:200_000]))
    return len(parsed.sections)


def _excerpt(text: str, n: int = 320) -> str:
    t = re.sub(r"\s+", " ", text or "").strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + " …"


def _json(x) -> str:
    import json

    return json.dumps(x)


def main(argv: list[str] | None = None) -> None:
    """Live probe (P2.16): python -m ris.online.sections <arxiv_id> -- parse, classify sections, apply retention."""
    import sys

    from ris.artifacts.store import ArtifactStore
    from ris.common.paths import data_dir
    from ris.figures.engine import license_for

    argv = sys.argv[1:] if argv is None else argv
    aid = argv[0] if argv else "2505.20355"
    lic = license_for(aid, ArtifactStore(data_dir() / "artifacts"))
    parsed, _ = parse_arxiv(aid, license_url=lic.url)
    kinds = [s.kind for s in parsed.sections]
    print(f"{parsed.paper_id}{parsed.revision} source={parsed.source_kind} license={lic.name} retained={parsed.retained} "
          f"sections={len(kinds)} equations={len(parsed.equations)} figures={len(parsed.figures)}")
    print("  kinds:", kinds)
    sys.exit(0 if parsed.sections and parsed.retained == permissive(lic.url) else 1)


if __name__ == "__main__":
    main()
