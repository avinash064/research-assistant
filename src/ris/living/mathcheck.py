"""Check that a built edition prints equations as mathematics, not as LaTeX source (PDF and HTML).

Run: python -m ris.living.mathcheck <edition-id>      e.g. J-f05238c279324e47 or reference-08

PDF: the build's own count of the papers' equations (typeset, scaled to the text width, printed as source), and the
LaTeX commands found in the printed text. Commands may appear only on a page that says an equation is printed as the
paper's source. HTML: every display equation must be MathML. Exit 0 when both hold.
"""
from __future__ import annotations

import json
import re
import sys

from ris.common.paths import data_dir

SOURCE_NOTE = "Printed as the paper’s LaTeX source"
RAW = re.compile(r"\\(?:frac|math(?:rm|bf|cal|bb|sf|it)|sum|prod|int|begin|end|left|right|cdot|times|sigma|lambda|"
                 r"alpha|theta|hat|tilde|underbrace|overline|rm|cal|bf|boldsymbol|operatorname|text)\b|[_^]\{")


def check(edition: str) -> dict:
    import pypdfium2 as pdfium

    if not re.fullmatch(r"J-[0-9a-f]{16}|candidate-[a-f0-9]{64}|reference-\d\d", edition):
        raise SystemExit("edition id expected, e.g. J-f05238c279324e47 or reference-08")
    folder = data_dir() / "editions" / edition
    src = folder if (folder / "_quarto.yml").is_file() else folder / "source"  # reference editions: no source/
    counts = json.loads((src / "_build/pdf/equations.json").read_text()) if (src / "_build/pdf/equations.json").is_file() else None
    with pdfium.PdfDocument(src / "_build/pdf/book.pdf") as doc:
        texts = [doc[i].get_textpage().get_text_range() for i in range(len(doc))]
    stray = {i + 1: len(RAW.findall(t)) for i, t in enumerate(texts)
             if RAW.search(t) and SOURCE_NOTE not in t.replace("'", "’")}
    html_maths = html_raw = 0
    for f in sorted((src / "_book").glob("*.html")):
        h = f.read_text()
        html_maths += len(re.findall(r"<math\b", h))
        html_raw += sum(1 for m in re.finditer(r'<span class="math (?:display|inline)">(.*?)</span>', h, flags=re.S)
                        if "<math" not in m[1])
    out = {"edition": edition, "pdf_pages": len(texts), "pdf_equations": counts,
           "pdf_latex_outside_source_notes": stray, "html_mathml": html_maths, "html_equations_as_source": html_raw}
    out["ok"] = bool(counts is not None and not stray and html_raw == 0)
    return out


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        raise SystemExit(__doc__)
    r = check(argv[0])
    print(json.dumps(r, indent=1))
    raise SystemExit(0 if r["ok"] else 1)


if __name__ == "__main__":
    main()
