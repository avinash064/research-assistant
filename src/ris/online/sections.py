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

PARSER = "ris.online.sections@1"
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


def kind_of(title: str) -> str:
    t = re.sub(r"[^a-z ]+", " ", (title or "").lower()).strip()
    for kind, rx in KINDS:
        if re.search(rx, t):
            return kind
    return "other"


def permissive(license_url: str | None) -> bool:
    return any(p in (license_url or "") for p in PERMISSIVE)


def from_latex(blob: bytes) -> tuple[list[Section], list[dict], list[dict]]:
    from ris.figures import latex as lx
    from ris.modelarch.align import equations, tex_files

    tex, assets = lx.read_eprint(blob)
    main = lx.main_file(tex)
    if main is None:
        return [], [], []
    doc = lx.expand(tex, main)
    sha = hashlib.sha256(blob).hexdigest()
    sections: list[Section] = []
    m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", doc, re.S)
    if m:
        sections.append(Section(0, "abstract", "Abstract", lx.plain(m.group(1)),
                                {"source": "latex", "archive_sha256": sha, "span": [m.start(1), m.end(1)]}))
    heads = [(h.start(), h.end(), lx.balanced(doc, h.end() - 1)) for h in
             re.finditer(r"\\section\*?\s*(?:\[[^\]]*\])?\s*\{", doc)]
    appendix = doc.find("\\appendix")
    for i, (start, _end, (title, body_start)) in enumerate(heads):
        stop = heads[i + 1][0] if i + 1 < len(heads) else len(doc)
        stop = min(stop, doc.find("\\end{document}") if "\\end{document}" in doc[start:] else stop)
        text = lx.plain(re.sub(r"\\begin\{(figure|table)\*?\}.*?\\end\{\1\*?\}", " ", doc[body_start:stop], flags=re.S))
        title_plain = lx.plain(title)
        kind = "appendix" if 0 <= appendix < start else kind_of(title_plain)
        sections.append(Section(len(sections), kind, title_plain or f"Section {i + 1}", text,
                                {"source": "latex", "archive_sha256": sha, "span": [body_start, stop]}))
    eqs = equations(tex_files(blob), sha)[:40]
    figs = [{"caption": lx.plain(f.captions[0]) if f.captions else "", "labels": f.labels, "section": f.section}
            for f in lx.figures(tex, assets)]
    return sections, eqs, figs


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


def parse_arxiv(arxiv_id: str, *, client=None, license_url: str | None = None) -> tuple[Parsed, dict]:
    """Fetch and parse one paper. Returns the parse and the raw bytes kept only for this call (for figures)."""
    from ris.sources.arxiv import ArxivClient

    client = client or ArxivClient()
    (entry,), _ = client.metadata([arxiv_id], snapshot=False)
    revision = f"v{entry.latest_version}"
    base = entry.arxiv.base
    blob, media = client.fetch(f"https://arxiv.org/e-print/{base}{revision}", "application/x-eprint")
    keep = permissive(license_url)
    sections, eqs, figs, kind = [], [], [], "latex"
    if media != "application/pdf":
        sections, eqs, figs = from_latex(blob)
    raw = {"eprint": blob, "eprint_media": media}
    if not sections:  # PDF-only submission or no usable LaTeX
        pdf = blob if media == "application/pdf" else client.fetch(f"https://arxiv.org/pdf/{base}{revision}",
                                                                   "application/pdf")[0]
        sections, kind, raw["pdf"] = from_pdf(pdf), "pdf", pdf
        blob = pdf
    links = sorted(set(re.findall(r"https?://github\.com/[\w.-]+/[\w.-]+", " ".join(s.text for s in sections))))
    parsed = Parsed(paper_id=f"arxiv:{base}", revision=revision, source_kind=kind,
                    source_sha256=hashlib.sha256(blob).hexdigest(), retained=keep, license_url=license_url,
                    sections=sections, equations=eqs, figures=figs, links=[l.rstrip(".") for l in links][:10])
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
    conn.execute("DELETE FROM sections WHERE paper_id=%s AND revision=%s AND parser=%s",
                 (parsed.paper_id, parsed.revision, PARSER))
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
