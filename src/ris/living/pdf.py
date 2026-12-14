"""Render trusted draft sources with local XeTeX and vector diagrams, without shell escape."""

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
import xml.etree.ElementTree as ET
from pathlib import Path

from ris.common.paths import data_dir
from ris.modelarch.netron_render import PipeCDP, chrome
from ris.qualify.quarto_probe import quarto_path

# ------------------------------------------------------------------------------------------- the papers' equations
# Equations quoted from a paper's LaTeX are third-party TeX. They are typeset in the print edition only when (1) every
# command in them is on this list of standard mathematics commands, every environment is a maths environment, and
# they carry no category-code, comment, parameter or dollar characters; and (2) a trial XeLaTeX run in the book's
# own class and packages typesets them without an error. Anything else is printed as the paper's source, with a note.
SAFE_COMMANDS = frozenset("""
alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi varpi rho varrho sigma
varsigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega
mathrm mathbf mathcal mathbb mathsf mathit mathtt mathfrak mathscr mathsfit mathsfup mathup mathbfup mathbfit
mathbfcal mathbfscr mathbffrak mathbfsf mathbfsfup mathbfsfit mathbbit boldsymbol text textrm textbf textit textsf
texttt mbox operatorname rm bf it sf tt cal
frac dfrac tfrac sqrt sum prod coprod int iint oint bigcup bigcap bigoplus bigotimes lim limsup liminf max min sup
inf arg argmax argmin log ln exp sin cos tan sinh cosh tanh sigmoid softmax det dim ker deg gcd Pr
left right middle big Big bigg Bigg bigl bigr Bigl Bigr biggl biggr Biggl Biggr
hat widehat tilde widetilde bar overline underline vec dot ddot check breve acute grave mathring
underbrace overbrace underset overset stackrel substack
cdot cdots ldots dots dotsc dotsb vdots ddots times div pm mp ast star circ bullet odot otimes oplus ominus oslash
wedge vee setminus cup cap sqcup uplus top bot intercal dagger ddagger
partial nabla infty forall exists nexists in notin ni subset subseteq supset supseteq subsetneq emptyset varnothing
leq le geq ge neq ne approx sim simeq cong equiv propto ll gg prec succ preceq succeq mid nmid parallel perp
models vdash dashv not lnot land lor implies iff
to gets rightarrow leftarrow Rightarrow Leftarrow leftrightarrow Leftrightarrow longrightarrow longleftarrow
mapsto longmapsto uparrow downarrow hookrightarrow rightharpoonup leftharpoonup
langle rangle lfloor rfloor lceil rceil lvert rvert lVert rVert vert Vert backslash
quad qquad enspace displaystyle textstyle scriptstyle scriptscriptstyle limits nolimits phantom hphantom vphantom
mathop mathbin mathrel mathord mathopen mathclose mathpunct colon prime ell hbar imath jmath Re Im aleph wp
begin end hline tag notag nonumber
""".split())
SAFE_ENVIRONMENTS = frozenset({"aligned", "alignedat", "gathered", "split", "array", "cases", "matrix", "pmatrix",
                               "bmatrix", "Bmatrix", "vmatrix", "Vmatrix", "smallmatrix"})
# scrreprt does not define the old font switches the papers use inside maths ({\rm x}, {\cal L}); standard classes do.
OLD_FONT_SWITCHES = r"""\DeclareOldFontCommand{\rm}{\normalfont\rmfamily}{\mathrm}
\DeclareOldFontCommand{\sf}{\normalfont\sffamily}{\mathsf}
\DeclareOldFontCommand{\tt}{\normalfont\ttfamily}{\mathtt}
\DeclareOldFontCommand{\bf}{\normalfont\bfseries}{\mathbf}
\DeclareOldFontCommand{\it}{\normalfont\itshape}{\mathit}
\DeclareOldFontCommand{\cal}{\relax}{\mathcal}
"""
TRIAL_PREAMBLE = r"""\documentclass[10pt,letterpaper,DIV=11,numbers=noendperiod]{scrreprt}
\usepackage{xcolor}
\usepackage[margin=24mm]{geometry}
\usepackage{amsmath,amssymb}
\usepackage{unicode-math}
\setmainfont[]{Times New Roman}
\usepackage{graphicx}
""" + OLD_FONT_SWITCHES
MAX_SCALE = 1.6  # wider equations are scaled to the text width down to 1/1.6 of their size; wider still stay source


def vetted(tex: str) -> bool:
    """Only standard maths commands and environments, balanced braces, nothing that can change how TeX reads input.
    Line breaks do not matter: a typeset equation is always written on one line (``one_line``)."""
    if (not tex.strip() or len(tex) > 1500 or not tex.isascii() or any(c in tex for c in "#%$")
            or "^^" in tex):
        return False
    depth = 0
    for i, ch in enumerate(tex):
        if ch in "{}" and tex[i - 1:i] != "\\":
            depth += 1 if ch == "{" else -1
            if depth < 0:
                return False
    if depth:
        return False
    if any(env not in SAFE_ENVIRONMENTS for env in re.findall(r"\\(?:begin|end)\{([^}]*)\}", tex)):
        return False
    if "&" in tex and not re.search(r"\\begin\{", tex):  # alignment characters only inside an environment
        return False
    return set(re.findall(r"\\([A-Za-z]+)", tex)) <= SAFE_COMMANDS


def one_line(tex: str) -> str:
    """The form an equation is trialled and printed in: one line, and amsmath ``split`` as ``aligned``. ``split``
    only works directly inside a display, so the trial (which typesets each equation in a box to measure it) would
    reject it; ``aligned`` looks the same in a display and works in both."""
    return " ".join(re.sub(r"\\(begin|end)\{split\}", r"\\\1{aligned}", tex).split())


def trial(equations: list[str], tool: Path, work: Path, env: dict) -> tuple[dict[str, float], float]:
    """Typeset each vetted equation alone in the book's class and packages. Returns the natural width in points of
    every equation XeLaTeX typesets without an error, and the text width; the others are left out."""
    pending = list(dict.fromkeys(one_line(e) for e in equations if vetted(e)))
    widths: dict[str, float] = {}
    linewidth = 0.0
    for _ in range(4):  # an equation that errors is dropped and the rest are run again until a clean run
        if not pending:
            break
        lines = (TRIAL_PREAMBLE + "\\begin{document}\n\\typeout{RISLW:\\the\\linewidth}").split("\n")
        index = {}
        for k, e in enumerate(pending):
            index[len(lines) + 1] = k
            lines.append("\\setbox0=\\hbox{$\\displaystyle " + e + "$}\\typeout{RISW:" + str(k) + ":\\the\\wd0}")
        lines.append("\\end{document}")
        (work / "ris-equations.tex").write_text("\n".join(lines) + "\n")
        run = subprocess.run([str(tool / "xelatex"), "-no-pdf", "-no-shell-escape", "-interaction=nonstopmode",
                              "ris-equations.tex"], cwd=work, env=env, capture_output=True, timeout=180,
                             stdin=subprocess.DEVNULL)
        log = (work / "ris-equations.log").read_text(errors="replace") if (work / "ris-equations.log").exists() else ""
        bad = {index[int(n)] for n in re.findall(r"^l\.(\d+) ", log, re.M) if int(n) in index}
        if run.returncode and not bad:  # an error that cannot be attributed to one equation: typeset none
            return {}, 0.0
        if not bad:
            found = {int(k): float(w) for k, w in re.findall(r"^RISW:(\d+):([\d.]+)pt", log, re.M)}
            widths = {e: found[k] for k, e in enumerate(pending) if k in found}
            linewidth = float(re.search(r"^RISLW:([\d.]+)pt", log, re.M).group(1))
            break
        pending = [e for k, e in enumerate(pending) if k not in bad]
    for leftover in ("ris-equations.aux", "ris-equations.xdv"):
        (work / leftover).unlink(missing_ok=True)
    return widths, linewidth


def typeset_block(tex: str, widths: dict[str, float], linewidth: float) -> str:
    """Display maths when the equation passed the trial, scaled to the text width when it is wider; else source."""
    e = one_line(tex)
    w = widths.get(e)
    if w is not None and w <= linewidth:
        return "\n\n$$\n" + e + "\n$$\n"
    if w is not None and w <= linewidth * MAX_SCALE:
        return ("\n\n```{=latex}\n\\[\\resizebox{\\linewidth}{!}{$\\displaystyle " + e + "$}\\]\n```\n")
    note = ("too wide to print legibly" if w is not None else
            "it uses commands this edition does not typeset")
    return f"\n\n*Printed as the paper's LaTeX source ({note}).*\n\n```latex\n{tex}\n```\n"


def vector(source, target):
    root = ET.parse(source).getroot()
    w, h = int(root.get("width")), int(root.get("height"))
    if any(e.tag.endswith("script") for e in root.iter()):
        raise ValueError("Unexpected active diagram")
    browser = PipeCDP(chrome(), w, h)
    try:
        browser.open(source.resolve().as_uri())
        for _ in range(100):
            if browser.eval(
                "document.documentElement.tagName==='svg' && document.readyState==='complete'"
            ):
                break
            time.sleep(0.05)
        else:
            raise RuntimeError("SVG load failed")
        pdf = browser.send(
            "Page.printToPDF",
            dict(
                paperWidth=w / 96 + 0.01,
                paperHeight=h / 96 + 0.01,
                marginTop=0,
                marginBottom=0,
                marginLeft=0,
                marginRight=0,
                printBackground=True,
                pageRanges="1",
            ),
        )
        target.write_bytes(base64.b64decode(pdf["data"]))
    finally:
        browser.close()


def render(book):
    tool = data_dir() / "tex/TinyTeX/bin/universal-darwin"
    if not (tool / "xelatex").exists():
        raise RuntimeError("Isolated XeTeX not installed")
    dest = book / "_build/pdf"
    dest.mkdir(exist_ok=True, parents=True)
    work = book / "_build/tex-source"
    work.mkdir(exist_ok=True)
    shutil.copytree(book / "figures", work / "figures", dirs_exist_ok=True)
    for svg in (work / "figures").glob("*.svg"):
        vector(svg, svg.with_suffix(".pdf"))
    env = dict(
        os.environ,
        PATH=str(tool) + ":" + os.environ["PATH"],
        TEXMFVAR=str(data_dir() / "tex/cache"),
        TEXMFCONFIG=str(data_dir() / "tex/config"),
        openout_any="p",
        openin_any="p",
    )
    sources = {src: src.read_text().replace(".svg)", ".pdf)") for src in book.glob("*.qmd")}
    quoted = [m[1] for src, text in sources.items() if src.stem not in ("foundations", "synthesis")
              for m in re.finditer(r"\$\$\n(.*?)\n\$\$", text, flags=re.S)]
    widths, linewidth = trial(quoted, tool, work, env)
    counts = {"typeset": 0, "scaled": 0, "source": 0}
    for src, text in sources.items():
        # Our own chapters' equations are typeset as written; the papers' equations only after vetting and trial.
        if src.stem not in ("foundations", "synthesis"):
            def block(m):
                out = typeset_block(m[1], widths, linewidth)
                counts["scaled" if "resizebox" in out else "typeset" if out.lstrip().startswith("$$") else "source"] += 1
                return out

            text = re.sub(r"\$\$\n(.*?)\n\$\$", block, text, flags=re.S)
        text = (
            text.replace("\ufffe", "")
            .replace("∅", r"$\emptyset$")
            .replace("∗", r"$\ast$")
            .replace("∈", r"$\in$")
        )

        def wrap_code(m):
            lines = [
                chunk
                for line in m[1].splitlines()
                for chunk in textwrap.wrap(
                    line,
                    width=65,
                    break_on_hyphens=False,
                    replace_whitespace=False,
                    drop_whitespace=False,
                )
            ]
            return "```\n" + "\n".join(lines) + "\n```"

        text = re.sub(r"```latex\n(.*?)\n```", wrap_code, text, flags=re.S)
        (work / src.name).write_text(text)
    (work / "ris-math.tex").write_text(OLD_FONT_SWITCHES)
    (book / "_build/pdf").mkdir(parents=True, exist_ok=True)
    (book / "_build/pdf/equations.json").write_text(json.dumps({**counts, "linewidth_pt": linewidth}, indent=1))
    print("Paper equations", counts)
    config = (book / "_quarto.yml").read_text().split("format:\n")[0]
    (work / "_quarto.yml").write_text(
        config
        + """format:
  pdf:
    pdf-engine: xelatex
    pdf-engine-opts: ["-no-shell-escape"]
    latex-auto-install: false
    keep-tex: true
    include-in-header: ris-math.tex
    mainfont: "Times New Roman"
    monofont: "Menlo"
    geometry: margin=24mm
    fontsize: 10pt
execute:
  enabled: false
"""
    )
    proc = subprocess.run(
        [quarto_path(), "render", ".", "--to", "pdf"],
        cwd=work,
        env=env,
        text=True,
        capture_output=True,
        timeout=420,
    )
    (dest / "render.log").write_text(proc.stdout + proc.stderr)
    if proc.returncode:
        # XeTeX may invoke its driver via an unquoted distribution path on macOS.
        if (
            "running xelatex" not in proc.stdout + proc.stderr
            or not (work / "index.tex").exists()
        ):
            raise RuntimeError((proc.stdout + proc.stderr)[-1100:])
        tex = work / "index.tex"
        code = tex.read_text().replace(
            r"\includegraphics[keepaspectratio]",
            r"\includegraphics[width=\linewidth,height=.55\textheight,keepaspectratio]",
        )

        def identifier(m):
            chunks = re.findall(r"(?:\\[_ ]|[a-zA-Z0-9.:@/ -]){1,7}", m[1])
            return r"\texttt{" + r"\allowbreak{}".join(chunks) + "}"

        code = re.sub(
            r"\\texttt\{((?:\\[_ ]|[a-zA-Z0-9.:@/ -]){10,})\}", identifier, code
        )
        tex.write_text(code)
        for i in range(3):
            run = subprocess.run(
                [
                    str(tool / "xelatex"),
                    "-no-pdf",
                    "-no-shell-escape",
                    "-interaction=nonstopmode",
                    "-halt-on-error",
                    "index.tex",
                ],
                cwd=work,
                env=env,
                capture_output=True,
                timeout=120,
            )
            if run.returncode:
                raise RuntimeError(run.stdout[-600:])
        if b"undefined references" in run.stdout:
            raise ValueError("Unresolved references")
        subprocess.run(
            [str(tool / "xdvipdfmx"), "-q", "index.xdv"], cwd=work, env=env, check=True
        )
        pdf = work / "index.pdf"
    else:
        (pdf,) = (work / "_book").glob("*.pdf")
    import pypdfium2 as pdfium

    with pdfium.PdfDocument(pdf) as doc:
        print("XeTeX pages", len(doc))
        if len(doc) < 2:
            raise ValueError("Missing chapters")
    shutil.copyfile(pdf, dest / "book.pdf")


if __name__ == "__main__":
    render(Path(sys.argv[1]).resolve())
