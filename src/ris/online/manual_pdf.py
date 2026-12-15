"""Build docs/USER_MANUAL.pdf from docs/USER_MANUAL.md and its screenshots.

Run: python -m ris.online.manual_pdf            # writes docs/USER_MANUAL.pdf

Pandoc (Quarto's) turns the Markdown into one self-contained HTML page with print styling; headless Chrome prints it
to A4 with page numbers, working links and a document outline. Rebuild after every change to the manual.
"""
from __future__ import annotations

import base64
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from ris.common.paths import repo_root
from ris.modelarch.netron_render import PipeCDP, chrome

CSS = """
@page { size: A4; margin: 16mm 15mm 18mm 15mm; }
html { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 10pt; color: #1b1f24; }
body { margin: 0; line-height: 1.45; }
h1 { font-size: 24pt; margin: 30mm 0 4mm; color: #123; }
h2 { font-size: 16pt; color: #123; border-bottom: 2px solid #1f5fbf; padding-bottom: 2mm; margin-top: 0;
     break-before: page; }
h3 { font-size: 12pt; color: #1f3b63; margin: 6mm 0 2mm; break-after: avoid; }
p, li { orphans: 3; widows: 3; }
a { color: #1f5fbf; text-decoration: none; }
code { font-family: Menlo, monospace; font-size: 8.6pt; background: #f1f3f6; padding: 0 2px; border-radius: 3px; }
pre { background: #f1f3f6; padding: 3mm; border-radius: 4px; white-space: pre-wrap; word-break: break-word;
      font-size: 8.4pt; break-inside: avoid; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; width: 100%; margin: 3mm 0; font-size: 8.8pt; break-inside: auto; }
tr { break-inside: avoid; }
th, td { border: 1px solid #d5dbe3; padding: 1.6mm 2mm; vertical-align: top; text-align: left; }
th { background: #eef3fa; }
img { max-width: 100%; border: 1px solid #d5dbe3; border-radius: 4px; break-inside: avoid; display: block;
      margin: 3mm auto 1mm; }
img[alt^="Phone"] { display: inline-block; width: 30%; margin: 3mm 0.8% 1mm; box-sizing: border-box; vertical-align: top; }
p:has(> img) { text-align: center; break-inside: avoid; break-after: avoid; }
p > em:only-child { display: block; color: #57606a; font-size: 8.8pt; text-align: center; margin: 0 6mm 4mm; }
hr { display: none; }
blockquote { border-left: 3px solid #d5dbe3; margin: 2mm 0; padding-left: 3mm; color: #444; }
.cover-note { color: #57606a; font-size: 11pt; }
"""

FOOTER = ('<div style="font-size:8px;width:100%;text-align:center;color:#888;font-family:Helvetica">'
          'Research Intelligence Studio · user manual · page <span class="pageNumber"></span> of '
          '<span class="totalPages"></span></div>')


def quarto() -> str:
    for cand in (os.environ.get("RIS_QUARTO"), shutil.which("quarto"), str(Path.home() / ".local/bin/quarto"),
                 "/Applications/quarto/bin/quarto"):
        if cand and Path(cand).is_file():
            return cand
    raise SystemExit("Quarto (for its pandoc) not found; set RIS_QUARTO")


def build(src: Path, out: Path) -> dict:
    docs = src.parent
    with tempfile.TemporaryDirectory() as tmp:
        css, html = Path(tmp) / "manual.css", Path(tmp) / "manual.html"
        css.write_text(CSS)
        subprocess.run([quarto(), "pandoc", str(src), "--from", "gfm", "--to", "html5", "--standalone",
                        "--embed-resources", "--resource-path", str(docs), "--css", str(css),
                        "--metadata", "pagetitle=RIS user manual", "-o", str(html)], check=True, cwd=docs)
        b = PipeCDP(chrome(), 1240, 1754)
        try:
            b.open(html.as_uri())
            for _ in range(100):  # every image decoded before printing
                if b.eval("document.readyState==='complete' && [...document.images].every(i=>i.complete)"):
                    break
                __import__("time").sleep(0.1)
            images = b.eval("document.images.length")
            pdf = b.send("Page.printToPDF", {
                "printBackground": True, "preferCSSPageSize": True, "displayHeaderFooter": True,
                "headerTemplate": "<div></div>", "footerTemplate": FOOTER, "generateDocumentOutline": True,
            })["data"]
        finally:
            b.close()
    out.write_bytes(base64.b64decode(pdf))
    return {"pdf": str(out), "bytes": out.stat().st_size, "images": images}


def main() -> None:
    docs = repo_root() / "docs"
    print(build(docs / "USER_MANUAL.md", docs / "USER_MANUAL.pdf"))


if __name__ == "__main__":
    main()
