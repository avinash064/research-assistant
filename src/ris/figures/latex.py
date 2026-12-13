"""Plan A: original figures from the arXiv LaTeX source (F02).

The e-print is untrusted: it is read in memory with size limits and never extracted to disk; member paths are
normalised and anything absolute or containing ``..`` is skipped. The main file is the one with
``\\documentclass`` and ``\\begin{document}``; ``\\input``/``\\include`` are expanded in document order so figure
environments, their order and their sections come out as the author wrote them.

Per figure environment: every ``\\includegraphics`` path (resolved against ``\\graphicspath``, the including file's
folder and the usual extensions), the caption(s) with balanced braces, sub-captions, labels, the section it sits in,
and the sections that cite its label with ``\\ref``-style commands.
"""
from __future__ import annotations

import gzip
import io
import posixpath
import re
import tarfile
from dataclasses import dataclass, field

ASSET_EXT = (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg")
MAX_TEX, MAX_ASSET, MAX_TOTAL = 5 * 2**20, 60 * 2**20, 400 * 2**20

_ENV = re.compile(r"\\begin\{(figure\*?|wrapfigure|SCfigure\*?)\}(.*?)\\end\{\1\}", re.S)
_GFX = re.compile(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")
_LABEL = re.compile(r"\\label\s*\{([^}]+)\}")
_SECTION = re.compile(r"\\(section|subsection|appendix)\*?(?:\s*\[[^\]]*\])?\s*(\{)?")
_INPUT = re.compile(r"\\(?:input|include)\s*\{([^}]+)\}")
_REF = re.compile(r"\\(?:ref|autoref|cref|Cref|figref)\s*\{([^}]+)\}")


@dataclass
class LatexFigure:
    index: int                      # order of the environment in the expanded document
    env: str
    captions: list[str]             # raw LaTeX of each \caption{...}
    subcaptions: list[str]
    labels: list[str]
    graphics: list[str]             # paths as written
    assets: list[dict] = field(default_factory=list)  # {path, data, media_type}
    missing: list[str] = field(default_factory=list)
    section: str | None = None
    cited_in: list[str] = field(default_factory=list)
    # one per \caption, in order: the caption and the graphics placed after the previous caption (side-by-side
    # figures share an environment; sub-figure captions also appear here)
    segments: list[dict] = field(default_factory=list)

    @property
    def caption_plain(self) -> str:
        return plain(self.captions[0]) if self.captions else ""


def read_eprint(blob: bytes) -> tuple[dict[str, str], dict[str, bytes]]:
    tex: dict[str, str] = {}
    assets: dict[str, bytes] = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as tar:
            total = 0
            for m in tar.getmembers():
                raw = m.name[2:] if m.name.startswith("./") else m.name
                name = posixpath.normpath(raw) if raw else ""
                if not m.isfile() or not name or name.startswith(("/", "..")) or name == ".":
                    continue
                low = name.lower()
                limit = MAX_TEX if low.endswith(".tex") else MAX_ASSET if low.endswith(ASSET_EXT) else 0
                if not limit or m.size > limit:
                    continue
                total += m.size
                if total > MAX_TOTAL:
                    break
                f = tar.extractfile(m)
                if f is None:
                    continue
                data = f.read()
                if low.endswith(".tex"):
                    tex[name] = data.decode("utf-8", errors="replace")
                else:
                    assets[name] = data
    except tarfile.ReadError:  # a single gzip-compressed .tex file
        data = gzip.decompress(blob) if blob[:2] == b"\x1f\x8b" else blob
        if len(data) <= MAX_TEX:
            tex["main.tex"] = data.decode("utf-8", errors="replace")
    return tex, assets


def strip_comments(text: str) -> str:
    return re.sub(r"(?<!\\)%[^\n]*", "", text)


def main_file(tex: dict[str, str]) -> str | None:
    """The root document: of the files with ``\\documentclass`` (a source can also hold a rebuttal or a cover
    letter), the one whose expanded text, with every ``\\input`` resolved, is longest."""
    cands = [n for n, t in tex.items() if "\\documentclass" in strip_comments(t)]
    with_body = [n for n in cands if "\\begin{document}" in tex[n]]
    pool = with_body or cands
    return max(pool, key=lambda n: (len(expand(tex, n)), n)) if pool else None


def expand(tex: dict[str, str], name: str, depth: int = 0) -> str:
    body = strip_comments(tex.get(name, ""))
    if depth > 8:
        return body
    base = posixpath.dirname(name)

    def sub(m: re.Match) -> str:
        target = m.group(1).strip()
        for cand in (target, target + ".tex", posixpath.join(base, target), posixpath.join(base, target + ".tex")):
            cand = posixpath.normpath(cand)
            if cand in tex and cand != name:
                return expand(tex, cand, depth + 1)
        return ""

    return _INPUT.sub(sub, body)


def balanced(text: str, start: int) -> tuple[str, int]:
    """Content of the brace group opening at ``text[start] == '{'`` and the index after it."""
    depth, i = 0, start
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return text[start + 1:i], i + 1
        i += 1
    return text[start + 1:], len(text)


def commands(text: str, name: str) -> list[str]:
    out = []
    for m in re.finditer(r"\\" + name + r"\*?\s*(?:\[[^\]]*\])?\s*\{", text):
        content, _ = balanced(text, m.end() - 1)
        out.append(content)
    return out


def plain(latex: str) -> str:
    t = re.sub(r"\\(cite|citep|citet|ref|label|eqref|autoref|cref)\*?\s*(\[[^\]]*\])?\{[^}]*\}", "", latex)
    t = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?", " ", t)
    t = t.replace("{", "").replace("}", "").replace("~", " ").replace("$", "")
    return re.sub(r"\s+", " ", t).strip()


def _sections(doc: str) -> list[tuple[int, str]]:
    out = []
    for m in _SECTION.finditer(doc):
        if m.group(1) == "appendix":
            out.append((m.start(), "Appendix"))
        elif m.group(2):
            title, _ = balanced(doc, m.end() - 1)
            out.append((m.start(), plain(title)))
    return out


def figures(tex: dict[str, str], assets: dict[str, bytes]) -> list[LatexFigure]:
    main = main_file(tex)
    if main is None:
        return []
    doc = expand(tex, main)
    gpath = re.search(r"\\graphicspath\s*\{((?:\s*\{[^}]*\})+)\s*\}", doc)
    dirs = [""] + (re.findall(r"\{([^}]*)\}", gpath.group(1)) if gpath else [])
    secs = _sections(doc)
    lower = {k.lower(): k for k in assets}
    out = []
    for i, m in enumerate(_ENV.finditer(doc)):
        body = m.group(2)
        fig = LatexFigure(index=i, env=m.group(1), captions=commands(body, "caption"),
                          subcaptions=commands(body, "subcaption") + re.findall(r"\\subfloat\s*\[([^\]]*)\]", body),
                          labels=_LABEL.findall(body), graphics=[g.strip() for g in _GFX.findall(body)])
        before = [t for pos, t in secs if pos < m.start()]
        fig.section = before[-1] if before else None
        caps = [(cm.end() - 1, balanced(body, cm.end() - 1)) for cm in
                re.finditer(r"\\caption\*?\s*(?:\[[^\]]*\])?\s*\{", body)]
        gfx = [(gm.start(), gm.group(1).strip()) for gm in _GFX.finditer(body)]
        prev = -1
        for k, (_start, (text, end)) in enumerate(caps):
            last = k == len(caps) - 1
            fig.segments.append({"caption": text, "graphics": [g for pos, g in gfx if prev < pos < end or
                                                                (last and pos >= end)]})
            prev = end
        for g in fig.graphics:
            hit = None
            for d in dirs + [posixpath.dirname(main)]:
                stem = posixpath.normpath(posixpath.join(d, g))
                for cand in [stem] + [stem + e for e in ASSET_EXT]:
                    key = cand if cand in assets else lower.get(cand.lower())
                    if key:
                        hit = key
                        break
                if hit:
                    break
            if hit:
                ext = posixpath.splitext(hit)[1].lower()
                fig.assets.append({"path": hit, "graphic": g, "data": assets[hit], "media_type": {
                    ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                    ".eps": "application/postscript", ".svg": "image/svg+xml"}[ext]})
            else:
                fig.missing.append(g)
        out.append(fig)
    # sections that cite each figure's label
    by_label = {lab: f for f in out for lab in f.labels}
    for m in _REF.finditer(doc):
        for lab in m.group(1).split(","):
            f = by_label.get(lab.strip())
            if f is None:
                continue
            before = [t for pos, t in secs if pos < m.start()]
            sec = before[-1] if before else "Front matter"
            if sec not in f.cited_in:
                f.cited_in.append(sec)
    return out
