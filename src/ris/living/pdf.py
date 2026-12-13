"""Render trusted draft sources with local XeTeX and vector diagrams, without shell escape."""

import base64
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
    for src in book.glob("*.qmd"):
        text = src.read_text().replace(".svg)", ".pdf)")
        # Only typeset our own equations. Third-party TeX stays verbatim in the print edition.
        if src.stem not in ("foundations", "synthesis"):
            text = re.sub(
                r"\$\$\n(.*?)\n\$\$",
                lambda m: "\n\n```latex\n" + m[1] + "\n```\n",
                text,
                flags=re.S,
            )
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
    config = (book / "_quarto.yml").read_text().split("format:\n")[0]
    (work / "_quarto.yml").write_text(
        config
        + """format:
  pdf:
    pdf-engine: xelatex
    pdf-engine-opts: ["-no-shell-escape"]
    latex-auto-install: false
    keep-tex: true
    mainfont: "Times New Roman"
    monofont: "Menlo"
    geometry: margin=24mm
    fontsize: 10pt
execute:
  enabled: false
"""
    )
    env = dict(
        os.environ,
        PATH=str(tool) + ":" + os.environ["PATH"],
        TEXMFVAR=str(data_dir() / "tex/cache"),
        TEXMFCONFIG=str(data_dir() / "tex/config"),
        openout_any="p",
        openin_any="p",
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
