"""Editorial check of a book edition's PDF against the original figure records (P6.11, P2.15).

Run: python -m ris.figures.bookcheck <edition>     e.g. reference-05

Per original figure, reading the printed PDF with pypdfium2:

* **caption_verbatim**: the author's caption, letters and digits only, occurs in the PDF text. Spacing, line breaks
  and LaTeX hyphenation cannot hide a missing or changed word.
* **hyphens_kept**: every hyphenated word of the author's caption is printed with its hyphen (a hyphen LaTeX puts at
  a line end counts). This is the check that caught ``datasetspecific`` in reference-04.
* **image_on_page**: the page holding the caption also holds an image object (the printed figure).
* **attribution**: ``Figure <n> from <author> et al.`` with the paper's arXiv id and the reuse policy appears on the
  figure's own page (in print a figure floats; a source left in a nearby paragraph can end up pages away).

It also checks the edition as a whole: IR diagrams are vector in the PDF (paths, no raster image) and SVG in the
EPUB, and Netron links appear in HTML only. Exit 0 only when every figure and these edition checks pass. Writes ``docs/qualification/book-figures-<edition>.{json,md}``.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.common.paths import data_dir, repo_root

FLAGS = (re.I,)


def letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", re.sub(r"[￾­]", "", text.lower()))


def page_texts(pdf_path: Path) -> tuple[list[str], list[int]]:
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    doc = pdfium.PdfDocument(str(pdf_path))
    texts, images = [], []
    for i in range(len(doc)):
        page = doc[i]
        texts.append(page.get_textpage().get_text_range().replace("\r", ""))
        images.append(sum(1 for o in page.get_objects(max_depth=3) if o.type == raw.FPDF_PAGEOBJ_IMAGE))
    return texts, images


def hyphen_printed(word: str, text: str) -> bool:
    """``dataset-specific`` printed as is, or broken by LaTeX at the hyphen (``dataset-``/``dataset\\ufffe`` at a
    line end, then ``specific``)."""
    left, right = word.split("-", 1)
    pat = re.escape(left) + r"(?:-|￾)\s*" + re.escape(right).replace(r"\-", r"(?:-|￾)\s*")
    return re.search(pat, text, re.I) is not None


def check(edition: str) -> dict:
    data = data_dir()
    pdf = data / "editions" / edition / "_build" / "pdf" / "book.pdf"
    texts, images = page_texts(pdf)
    flat = [letters(t) for t in texts]
    rows = []
    for path in sorted((data / "figures").glob("[0-9]*.json")):
        doc = json.loads(path.read_text())
        aid = doc["summary"]["arxiv_id"]
        for r in doc["records"]:
            body = re.sub(r"^\s*(Fig\.|Figure)\s*\w+\s*[.:]?\s*", "", r["caption"] or "")
            want = letters(body)
            pages = [i for i, t in enumerate(flat) if want and want in t]
            p = pages[0] if pages else None
            near = texts[p] if p is not None else ""  # attribution must sit on the figure's own page
            hyphenated = sorted(set(re.findall(r"\b[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+\b", body)))
            attribution = bool(re.search(rf"Figure\s+{re.escape(r['printed_number'])}\s+from\s+.+?et\s+al\.", near, re.S)
                               and aid in near.replace("￾", "").replace("\n", "")
                               and "Reuse policy" in near)
            row = {"figure_id": r["figure_id"], "printed_number": r["printed_number"], "arxiv_id": aid,
                   "pdf_page": p + 1 if p is not None else None,
                   "caption_verbatim": p is not None,
                   "hyphens_kept": all(hyphen_printed(w, near) for w in hyphenated) if p is not None else False,
                   "hyphenated_words": hyphenated,
                   "image_on_page": bool(p is not None and images[p] > 0),
                   "attribution": attribution}
            row["ok"] = all(row[k] for k in ("caption_verbatim", "hyphens_kept", "image_on_page", "attribution"))
            rows.append(row)
    return {"schema": "ris.book-figure-check/1", "edition": edition, "generated_utc": utc_now(),
            "pdf": str(pdf.relative_to(data)), "pages": len(texts), "figures": len(rows),
            "passed": sum(r["ok"] for r in rows), "rows": rows, "editions": editions(data / "editions" / edition)}


def editions(book: Path) -> dict:
    """IR diagrams are vector in the PDF and SVG in the EPUB; Netron links appear in HTML only (they need the local
    Studio and are dead in an e-book or on paper)."""
    import glob
    import zipfile

    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    doc = pdfium.PdfDocument(str(book / "_build" / "pdf" / "book.pdf"))
    diagrams = []
    for i in range(len(doc)):
        page = doc[i]
        t = page.get_textpage().get_text_range()
        cap = re.search(r"Figure \d+\.\d+: [^\n]*(main modules|Operators of)", t)
        if not cap:
            continue
        objs = list(page.get_objects(max_depth=6))
        diagrams.append({"page": i + 1, "caption": cap.group(0)[:80],
                         "forms": sum(o.type == raw.FPDF_PAGEOBJ_FORM for o in objs),
                         "paths": sum(o.type == raw.FPDF_PAGEOBJ_PATH for o in objs),
                         "images": sum(o.type == raw.FPDF_PAGEOBJ_IMAGE for o in objs)})
    pdf_text = "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
    (epub,) = glob.glob(str(book / "_build" / "epub" / "*.epub"))
    with zipfile.ZipFile(epub) as z:
        svgs = [n for n in z.namelist() if n.endswith(".svg")]
        xhtml = "\n".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xhtml"))
    html = "\n".join(Path(p).read_text() for p in glob.glob(str(book / "_book" / "*.html")))
    out = {"pdf_vector_diagrams": diagrams, "epub_svg_diagrams": len(svgs),
           "netron_links": {"html": len(re.findall(r'href="[^"]*/netron/index\.html', html)),
                            "epub": xhtml.count("/netron/"), "pdf": pdf_text.count("/netron/")}}
    out["ok"] = (bool(diagrams) and all(d["forms"] and d["paths"] and not d["images"] for d in diagrams)
                 and len(svgs) >= len(diagrams) and out["netron_links"]["html"] > 0
                 and out["netron_links"]["epub"] == 0 and out["netron_links"]["pdf"] == 0)
    return out


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        raise SystemExit("usage: python -m ris.figures.bookcheck <edition>")
    rep = check(argv[0])
    out = repo_root() / "docs" / "qualification" / f"book-figures-{argv[0]}"
    atomic_write_json(out.with_suffix(".json"), rep)
    bad = [r for r in rep["rows"] if not r["ok"]]
    md = [f"# Original figures in edition {argv[0]}\n",
          f"Generated {rep['generated_utc']} by `python -m ris.figures.bookcheck {argv[0]}` from "
          f"`$RIS_DATA_DIR/{rep['pdf']}` ({rep['pages']} pages).\n",
          f"**{rep['passed']} of {rep['figures']} figures pass every check.**\n",
          "| Check | Meaning | Passed |", "|---|---|---|"]
    for k, meaning in (("caption_verbatim", "the author's caption, letter for letter, is in the printed text"),
                       ("hyphens_kept", "every hyphen the authors wrote is printed"),
                       ("image_on_page", "the caption's page carries an image object"),
                       ("attribution", "attribution with the arXiv id and the reuse policy is on the figure's page")):
        md.append(f"| {k} | {meaning} | {sum(r[k] for r in rep['rows'])}/{rep['figures']} |")
    if bad:
        md += ["\n## Failures\n", "| Figure | Page | Failed checks |", "|---|---|---|"]
        md += [f"| {r['figure_id']} | {r['pdf_page']} | {', '.join(k for k in ('caption_verbatim', 'hyphens_kept', 'image_on_page', 'attribution') if not r[k])} |"
               for r in bad]
    ed = rep["editions"]
    md += ["\n## Diagrams and links\n",
           f"- IR diagrams in the PDF: {len(ed['pdf_vector_diagrams'])}, all vector "
           f"({sum(d['paths'] for d in ed['pdf_vector_diagrams'])} paths, "
           f"{sum(d['images'] for d in ed['pdf_vector_diagrams'])} raster images)"
           if all(d["paths"] and not d["images"] for d in ed["pdf_vector_diagrams"]) else
           f"- IR diagrams in the PDF: NOT all vector: {ed['pdf_vector_diagrams']}",
           f"- SVG diagrams in the EPUB: {ed['epub_svg_diagrams']}",
           f"- Netron links: HTML {ed['netron_links']['html']}, EPUB {ed['netron_links']['epub']}, "
           f"PDF {ed['netron_links']['pdf']} (HTML only: they need the local Studio)",
           f"- Result: {'pass' if ed['ok'] else 'FAIL'}"]
    atomic_write_text(out.with_suffix(".md"), "\n".join(md) + "\n")
    print(f"{argv[0]}: {rep['passed']}/{rep['figures']} figures pass ({rep['pages']} pages)")
    for r in bad:
        print("  FAIL", r["figure_id"], {k: r[k] for k in ("pdf_page", "caption_verbatim", "hyphens_kept",
                                                         "image_on_page", "attribution")})
    print(f"  diagrams and links: {'pass' if ed['ok'] else 'FAIL'} {ed['netron_links']}, "
          f"{len(ed['pdf_vector_diagrams'])} vector diagrams, {ed['epub_svg_diagrams']} EPUB SVGs")
    sys.exit(0 if not bad and ed["ok"] else 1)


if __name__ == "__main__":
    main()
