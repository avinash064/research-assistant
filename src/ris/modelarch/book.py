"""N07: a Quarto book of the qualification architectures, generated from IR, discovery and alignment records.

Run: python -m ris.modelarch.book [--render]
Writes books/architectures/ (sources and SVG figures) and, with --render, builds HTML and EPUB.

Every figure and number traces to a record: stage figures and module tables come from the IR (data-flow edges and
runtime-verified shapes); equations come from the paper's LaTeX with file:line locators; links between them are the
alignment records and say whether they are proposed or unaligned. The Netron link appears only in the HTML edition
and works when the book is served by RIS Studio (same origin, local only).
PDF needs a TeX installation (not present); the figures are SVG, which a PDF build would convert.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote

from ris.artifacts.store import ArtifactStore
from ris.common.io import atomic_write_text
from ris.common.paths import data_dir, repo_root
from ris.modelarch.align import tex_files
from ris.modelarch.diagram import module_diagram, stage_diagram, stage_edges, stages
from ris.modelarch.specs import SPECS

ORDER = ["detr-r50", "deformable-detr", "dino-4scale", "rt-detr-r50vd", "rf-detr-base"]
BOOK = Path("books/architectures")


# ------------------------------------------------------------------------------------------- LaTeX macros
def _braced(text: str, i: int) -> tuple[str, int]:
    """Content of the balanced {...} starting at text[i] == '{'; returns (content, index after '}')."""
    depth, j = 0, i
    while j < len(text):
        if text[j] == "{" and text[j - 1:j] != "\\":
            depth += 1
        elif text[j] == "}" and text[j - 1:j] != "\\":
            depth -= 1
            if depth == 0:
                return text[i + 1:j], j + 1
        j += 1
    return "", len(text)


def macros(files: dict[str, str]) -> tuple[dict[str, str], dict[str, tuple[int, str] | None]]:
    """The paper's own macros: zero-argument ones (newcommand, def, DeclareMathOperator) as name -> body, and those
    with arguments as name -> (number of arguments, body), or None when the first argument is optional (such a
    macro is never expanded; equations using it are shown verbatim)."""
    defs: dict[str, str] = {}
    with_args: dict[str, tuple[int, str] | None] = {}
    for text in files.values():
        for m in re.finditer(r"\\(?:re)?newcommand\*?\s*\{?\\([A-Za-z]+)\}?\s*(?:\[(\d)\])?\s*(\[[^\]]*\])?\s*(?=\{)",
                             text):
            body, _ = _braced(text, m.end())
            if m.group(2):
                with_args.setdefault(m.group(1), None if m.group(3) else (int(m.group(2)), body))
            else:
                defs.setdefault(m.group(1), body)
        for m in re.finditer(r"\\def\\([A-Za-z]+)\s*(?=\{)", text):
            defs.setdefault(m.group(1), _braced(text, m.end())[0])
        for m in re.finditer(r"\\DeclareMathOperator(\*?)\s*\{\\([A-Za-z]+)\}\s*(?=\{)", text):
            body, _ = _braced(text, m.end())
            defs.setdefault(m.group(2), f"\\operatorname{m.group(1)}{{{body}}}")
    return defs, with_args


def _expand_once(tex: str, defs: dict[str, str], with_args: dict[str, tuple[int, str] | None]) -> str:
    out, i = [], 0
    for m in re.finditer(r"\\([A-Za-z]+)(?![A-Za-z])", tex):
        if m.start() < i:  # inside arguments already consumed
            continue
        name = m.group(1)
        if name in defs:
            body = defs[name]
            # an operator (\DeclareMathOperator) keeps its limits only when it is not wrapped in a group
            out += [tex[i:m.start()], body if re.fullmatch(r"\\operatorname\*?\{[^{}]*\}", body) else "{" + body + "}"]
            i = m.end()
        elif with_args.get(name):
            n, body = with_args[name]
            args, j = [], m.end()
            for _ in range(n):  # required arguments must be braced groups; anything else stays unexpanded
                while j < len(tex) and tex[j] in " \t\n":
                    j += 1
                if j >= len(tex) or tex[j] != "{":
                    break
                arg, j = _braced(tex, j)
                args.append(arg)
            if len(args) == n:
                out += [tex[i:m.start()], "{" + re.sub(r"#([1-9])", lambda a: args[int(a.group(1)) - 1]
                                                       if int(a.group(1)) <= n else a.group(0), body) + "}"]
                i = j
    return "".join(out) + tex[i:]


def expand(latex: str, defs: dict[str, str], with_args: dict[str, tuple[int, str] | None]) -> str | None:
    """Expand the paper's own macros, with or without arguments; None when one remains that cannot be expanded
    faithfully (an optional argument, an unbraced argument, or recursion past eight levels): shown verbatim."""
    out = latex
    for _ in range(8):
        new = _expand_once(out, defs, with_args)
        if new == out:
            break
        out = new
    left = set(re.findall(r"\\([A-Za-z]+)(?![A-Za-z])", out))
    if left & (set(with_args) | set(defs)):
        return None
    out = re.sub(r"\\bm(?![A-Za-z])", r"\\boldsymbol", out)  # \bm (bm package) is \boldsymbol in MathJax
    out = re.sub(r"\\mathds(?![A-Za-z])", r"\\mathbb", out)  # dsfont's indicator 1 is the double-struck 1
    return _font_switches(out)


_SWITCHES = {"cal": "mathcal", "rm": "mathrm", "bf": "mathbf", "it": "mathit", "sf": "mathsf", "tt": "mathtt"}
_TEXT_ARG = re.compile(r"\\(?:text|textrm|textnormal|mbox)\s*$")


def _font_switches(tex: str) -> str:
    """Old font switches in a group become their maths commands: ``{\\cal L}`` -> ``{\\mathcal{L}}``,
    ``{\\rm q}`` -> ``{\\mathrm{q}}``. Under unicode-math (the PDF) ``\\cal`` has no effect, and pandoc's MathML
    converter (HTML, EPUB) rejects any equation that uses a switch. Inside a text argument (``\\text{\\rm x}``) the
    text is already upright roman, so ``\\rm`` is dropped there and other switches are left alone."""
    out, i = [], 0
    for m in re.finditer(r"\{\s*\\(cal|rm|bf|it|sf|tt)(?![A-Za-z])\s*", tex):
        if m.start() < i:
            continue
        content, end = _braced(tex, m.start())
        inner = _font_switches(re.sub(r"^\s*\\[a-z]+\s*", "", content, count=1))
        if _TEXT_ARG.search(tex[:m.start()]):
            if m.group(1) != "rm":
                continue
            out += [tex[i:m.start()], "{" + inner + "}"]
        else:
            out += [tex[i:m.start()], "{\\" + _SWITCHES[m.group(1)] + "{" + inner + "}}"]
        i = end
    return "".join(out) + tex[i:]


def trim(body: str) -> str:
    """Drop the sentence punctuation that ends a displayed equation in running text, and any spacing before it, but
    never the comma or period of a control symbol: ``\\right]\\,,`` becomes ``\\right]``, not ``\\right]\\``.
    Blank lines inside the equation (left where comments were stripped) would end the maths in TeX; they go."""
    body = re.sub(r"(?:[ \t]*\n){2,}", "\n", body)  # lines emptied when the authors' % comments were removed
    return re.sub(r"(?:(?<!\\)[,.;]|\\[,;:! ]|\\q?quad(?![A-Za-z])|\s)+$", "", body.strip())


def math_block(eq: dict, defs, with_args) -> str:
    loc = eq["locator"]
    where = f"`{loc['file']}:{loc['line_start']}`" + (f" ({eq['label']})" if eq.get("label") else "")
    body = expand(eq["latex"], defs, with_args)
    if body is None:
        return (f"From the paper's LaTeX, {where}, verbatim (it uses a macro of the paper that cannot be expanded "
                f"faithfully):\n\n```latex\n{eq['latex']}\n```\n")
    if eq["environment"].startswith(("align", "eqnarray", "multline", "gather")):
        body = "\\begin{aligned}" + body.replace("&=", "&=") + "\\end{aligned}"
    return f"From the paper's LaTeX, {where}:\n\n$$\n{trim(body)}\n$$\n"


# ------------------------------------------------------------------------------------------- chapters
def _fmt(n) -> str:
    return f"{n / 1e6:.1f} M" if n >= 1e6 else f"{n / 1e3:.1f} K" if n >= 1e3 else str(n)


def _shape(t: dict | None) -> str:
    return "×".join(str(d) for d in ((t or {}).get("runtime_shape") or (t or {}).get("shape") or []))


def provenance_callout(entry: dict, ir: dict | None, paper: dict) -> str:
    off, src = entry.get("official_repository") or {}, entry.get("source") or {}
    lines = [f"- **Paper:** *{paper['title']}*, {paper.get('first_author') or ''} et al., arXiv:{paper['arxiv_id']}"
             f"v{paper['pdf']['version']}.",
             f"- **Official code:** {off.get('canonical')} at commit `{(off.get('commit') or '')[:12]}` "
             f"({off.get('license_spdx')})."]
    if src:
        lines.append(f"- **Weights:** {src.get('hf_repo')} at revision `{(src.get('revision') or '')[:12]}`, "
                     f"{(src.get('classification') or '').replace('_', ' ')}"
                     + (f"; ported by {src['ported_by'].split(' (')[0]}" if src.get("ported_by") else "") + ".")
    if ir:
        a = ir["artifact"]
        par = (a.get("parity") or {}).get("max_abs_diff", {})
        rs = ir["summary"].get("runtime_shapes") or {}
        result = a.get("parity") or {}
        if result.get("selection_conditioned", {}).get("passed"):
            mode = "Conditional parity with frozen PyTorch top-k proposals. Direct comparison failed"
            par = result["selection_conditioned"]["post_selection_max_abs_diff"]
        else:
            mode = "Unconditional output parity" if result.get("passed") else "Parity unconfirmed"
        lines.append(f"- **Graph:** ONNX exported by RIS ({(a.get('export_config') or {}).get('exporter')}, opset "
                     f"{(a.get('export_config') or {}).get('opset')}) with transformers "
                     f"{(a.get('versions') or {}).get('transformers')}; {mode}. Maximum absolute differences against PyTorch "
                     + ", ".join(f"{k} {v:.1e}" for k, v in par.items())
                     + f"; {rs.get('verified')}/{rs.get('checked')} tensor shapes verified at runtime. "
                       f"IR `{ir['ir_id']}`.")
    lines.append(f"- **Plan:** {entry.get('plan')} ({(entry.get('status') or '').replace('_', ' ')})."
                 + (f" {entry['status_reason']}" if entry.get("status_reason") else ""))
    return "::: {.callout-note}\n## Provenance\n" + "\n".join(lines) + "\n:::\n"


def graph_chapter(mid: str, entry: dict, ir: dict, paper: dict, figs: Path, defs, with_args) -> str:
    st = stages(ir)
    edges, io = stage_edges(ir, st)
    (figs / f"{mid}-stages.svg").write_text(stage_diagram(ir, vertical=True))
    mods = {m["path"]: m for m in ir["graph"]["modules"]}
    attn = ("MultiscaleDeformableAttention", "DetrAttention", "MultiheadAttention")
    # the first attention module in graph order (encoder before decoder), outermost if nested
    first = next((n["module_path"] for n in ir["graph"]["nodes"] if n.get("module_path")
                  and any(((mods.get(".".join(n["module_path"].split(".")[:k])) or {}).get("class") or "").endswith(attn)
                          for k in range(1, len(n["module_path"].split(".")) + 1))), None)
    focus = None
    if first:
        parts = first.split(".")
        focus = next(".".join(parts[:k]) for k in range(1, len(parts) + 1)
                     if ((mods.get(".".join(parts[:k])) or {}).get("class") or "").endswith(attn))
    onnx = next((a for a in entry["artifacts"] if a["name"].endswith(".onnx")), None)
    netron = (f"/netron/index.html?url={quote(f'/models/{onnx['id']}/{onnx['name']}', safe='')}"
              f"&identifier={quote(onnx['name'], safe='')}") if onnx else None
    out = [f"# {entry['label']} {{#sec-{mid}}}\n", provenance_callout(entry, ir, paper), "## Architecture at a glance\n",
           f"![{entry['label']}: main modules. An edge means operators in the target consume a tensor produced in the "
           f"source in the exported graph; each label is the shape of the tensor leaving the source module, verified "
           f"at runtime. IR `{ir['ir_id']}`.]"
           f"(figures/{mid}-stages.svg){{#fig-{mid}-stages}}\n"]
    if netron:
        # "html:js" = HTML formats that run JavaScript; plain "html" would also match EPUB, where the link is dead
        out.append("::: {.content-visible when-format=\"html:js\"}\n"
                   f"[Open the exported graph in Netron]({netron}){{target=\"_blank\"}}: every operator, attribute and "
                   "tensor shape, served locally by RIS Studio.\n:::\n")
    out += ["## Modules\n", "| Module | Class | Parameters | Operators |", "|---|---|---:|---:|"]
    for s in st:
        cls = (s.get("class") or "").split(".")[-1]
        out.append(f"| `{s['path']}` | {f'`{cls}`' if cls else '–'} | {_fmt(s['parameters'])} | {s['ops']} |")
    out.append(f"\nWhole graph: {ir['summary']['nodes']} operators, {_fmt(ir['summary']['parameter_count'])} "
               f"floating-point initialisers, {ir['summary']['modules']} modules.\n")
    out += ["## Tensor shapes\n", "| From | To | Shape | Tensor |", "|---|---|---|---|"]
    tensors = io["tensors"]
    for i, bs in io["inputs"].items():
        for b in sorted(bs):
            out.append(f"| input | `{b}` | {_shape(tensors.get(i))} | `{i}` |")
    for a, b, label, t in edges:
        out.append(f"| `{a}` | `{b}` | {label} | `{t}` |")
    for o, a in io["outputs"].items():
        out.append(f"| `{a}` | output | {_shape(tensors.get(o))} | `{o}` |")
    out.append("\nShapes for a single image at the export resolution "
               f"({'×'.join(map(str, SPECS[mid]['input_shape']))}); each one was observed while the graph ran.\n")
    if focus:
        (figs / f"{mid}-focus.svg").write_text(module_diagram(ir, focus))
        out += [f"## Operator-level view: `{focus}`\n",
                f"![Operators of `{focus}` ({(mods[focus].get('class') or '').split('.')[-1]}), with output shapes. "
                f"Blue outlines mark matrix products, convolutions, softmax and sampling.](figures/{mid}-focus.svg)"
                f"{{#fig-{mid}-focus}}\n"]
    eqs = {e["id"]: e for e in ir.get("equations", [])}
    out.append("## From the paper to the graph\n")
    out.append("Each concept below links the paper (equations from its LaTeX source, passages from the PDF) to "
               "modules, operators and source lines of the exported graph. Links are **proposed** until a named "
               "reviewer accepts them; concepts that cannot be linked say why.\n")
    for r in ir.get("alignments", []):
        status = "proposed, awaiting review" if r["status"] == "proposed" else f"not linked: {r['reason'].replace('_', ' ')}"
        out.append(f"### {r['name']}\n\n*{status}.* {r.get('note') or ''}\n")
        for eid in r["paper"]["equations"][:2]:
            out.append(math_block(eqs[eid], defs, with_args))
        for p in r["paper"]["passages"][:1]:
            out.append(f"> {p['quote']} (p. {p['page']})\n")
        if r["modules"]:
            ms = ", ".join(f"`{m['path']}`" for m in r["modules"][:4]) + (f" and {len(r['modules']) - 4} more"
                                                                          if len(r["modules"]) > 4 else "")
            out.append(f"Implemented by {ms}: {r['operator_count']} operators ("
                       + ", ".join(f"{k} {v}" for k, v in list(r["op_types"].items())[:5]) + ").\n")
        if r["source"]:
            out.append("Source: " + "; ".join(f"`{s['package']}@{str(s['revision'])[:12]} {s['file']}:{s['line']}` ({s['symbol']})"
                                              for s in r["source"][:3]) + ".\n")
    return "\n".join(out)


def concept_chapter(mid: str, entry: dict, doc: dict, paper: dict, defs, with_args, inventory: dict | None) -> str:
    out = [f"# {entry['label']} {{#sec-{mid}}}\n", provenance_callout(entry, None, paper),
           "::: {.callout-warning}\n## Conceptual architecture (Plan C)\nNo computational graph of this model could "
           "be opened, so this chapter states the architecture as the paper describes it. Every item cites the paper; "
           "nothing here comes from running or exporting the model.\n:::\n"]
    if inventory:
        out += ["## Published weights (Plan A)\n",
                f"The official weights open in Netron as a list of {inventory['tensors']} tensors with "
                f"{_fmt(inventory['parameters'])} parameters. Largest top-level groups:\n",
                "| Group | Parameters |", "|---|---:|"]
        out += [f"| `{k}` | {_fmt(v)} |" for k, v in list(inventory["top_modules"].items())[:8]]
        out.append("")
    eqs = {e["id"]: e for e in doc.get("equations", [])}
    out.append("## Components named in the paper\n")
    for c in doc["concepts"]:
        out.append(f"### {c['name']}\n" + ("\n*Training only.*\n" if c["training_only"] else ""))
        for eid in c["equations"][:1]:
            out.append(math_block(eqs[eid], defs, with_args))
        for p in c["passages"][:1]:
            out.append(f"> {p['quote']} (p. {p['page']})\n")
    return "\n".join(out)


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def comparison(entries: dict, irs: dict, discovery: dict) -> str:
    out = ["# Comparing the architectures {#sec-comparison}\n",
           "Numbers come from the exported graphs (IR) and the published configurations (discovery record). Tokens "
           "into the decoder is the longest token sequence the decoder receives (memory), as observed at runtime for "
           "one image at the export resolution. Queries is the second dimension of the graph's box output.\n",
           "| Model | Plan | Input | Operators | Initialisers | Tokens into decoder | Queries | Softmax | GridSample |",
           "|---|---|---|---:|---:|---:|---:|---:|---:|"]
    sampled: list[str] = []
    dense: list[str] = []
    for mid in ORDER:
        e, ir = entries[mid], irs.get(mid)
        cfg = next((m.get("config") or {} for p in discovery["papers"] for m in p["huggingface"]
                    if m["id"] == SPECS[mid].get("hf_repo")), {})
        if ir:
            ops: dict[str, int] = {}
            for n in ir["graph"]["nodes"]:
                ops[n["op_type"]] = ops.get(n["op_type"], 0) + 1
            edges, _ = stage_edges(ir, stages(ir))
            toks = [int(label.split("×")[1]) for a, b, label, _ in edges
                    if b.endswith("decoder") and len(label.split("×")) == 3]
            tok = max(toks) if toks else "–"
            # queries: the box output's second dimension in the graph (the config value only without a graph)
            queries = next((t["shape"][1] for t in ir["graph"]["tensors"]
                            if t["name"] == "pred_boxes" and t.get("shape") and len(t["shape"]) == 3),
                           cfg.get("num_queries", "–"))
            sampled.extend([e["label"]] if ops.get("GridSample") else [])
            dense.extend([e["label"]] if not ops.get("GridSample") else [])
            out.append(f"| {e['label']} | {e['plan']} | {'×'.join(map(str, SPECS[mid]['input_shape'][2:]))} | "
                       f"{ir['summary']['nodes']} | {_fmt(ir['summary']['parameter_count'])} | {tok} | "
                       f"{queries} | {ops.get('Softmax', 0)} | {ops.get('GridSample', 0)} |")
        else:
            out.append(f"| {e['label']} | {e['plan']} | – | – | – | – | {cfg.get('num_queries', '–')} | – | – |")
    out.append("\nGridSample counts describe the export. Absence of this operator alone cannot establish "
               "dense attention. Export checks do not reproduce paper-reported detection accuracy.\n")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    root, data = repo_root(), data_dir()
    store = ArtifactStore(data / "artifacts")
    reg = json.loads((data / "models" / "registry.json").read_text())["models"]
    corpus = {p["arxiv_id"]: p for p in json.loads((root / "docs/qualification/corpus-v1.json").read_text())["development"]}
    discovery = json.loads((root / "docs/qualification/model-artifacts-v1.json").read_text())
    book, figs = root / BOOK, root / BOOK / "figures"
    if "--illustrated" in argv:
        book = data / "editions" / argv[argv.index("--illustrated") + 1]
        if not book.resolve().is_relative_to((data / "editions").resolve()) or book.exists():
            raise ValueError("Choose a fresh local edition name")
        figs = book / "figures"
    figs.mkdir(parents=True, exist_ok=True)
    irs, chapters = {}, []
    for mid in ORDER:
        entry, paper = reg[mid], corpus[SPECS[mid]["arxiv_id"]]
        if entry.get("ir"):
            ir = json.loads((data / entry["ir"]).read_text())
            irs[mid] = ir
            defs, with_args = macros(tex_files(store.get(ir["paper_source"]["eprint_sha256"])))
            text = graph_chapter(mid, entry, ir, paper, figs, defs, with_args)
        else:
            doc = json.loads((data / entry["concepts"]).read_text())
            defs, with_args = macros(tex_files(store.get(doc["paper_source"]["eprint_sha256"])))
            man = json.loads((data / entry["manifest"]).read_text())
            inv = next((r["details"] for r in man.get("results", []) if r["adapter"] == "safetensors"
                        and r["outcome"] == "ok"), None)
            text = concept_chapter(mid, entry, doc, paper, defs, with_args, inv)
        if "--illustrated" in argv:
            from ris.living.illustrate import originals
            text += "\n\n" + originals(data, store, paper, figs)
        atomic_write_text(book / f"{mid}.qmd", text)
        chapters.append(f"{mid}.qmd")
    atomic_write_text(book / "comparison.qmd", comparison(reg, irs, discovery))
    atomic_write_text(book / "index.qmd", (
        "# Preface {.unnumbered}\n\nThis book is generated by Research Intelligence Studio from evidence records: "
        "the paper-to-model discovery record, exported and runtime-checked computational graphs (Architecture IR), "
        "and paper-to-graph alignments. It is a qualification build and has not been reviewed for publication.\n\n"
        "Provenance levels used throughout: **exported** (present in an exported artifact), **runtime-verified** "
        "(observed while the artifact ran), **conceptual** (stated in the paper only). Links between the paper and "
        "the graph are **proposed** until a named reviewer accepts them.\n"))
    atomic_write_text(book / "_quarto.yml", (
        "project:\n  type: book\n\nbook:\n  title: \"Transformer detectors, from paper to graph\"\n"
        "  subtitle: \"RIS qualification build: DETR, Deformable DETR, DINO, RT-DETR, RF-DETR\"\n"
        "  author: \"Research Intelligence Studio (generated; not reviewed)\"\n"
        "  chapters:\n    - index.qmd\n" + "".join(f"    - {c}\n" for c in chapters) + "    - comparison.qmd\n\n"
        "format:\n  html:\n    theme: cosmo\n    toc: true\n    html-math-method: mathml\n  epub:\n    toc: true\n\nexecute:\n  enabled: false\n"))
    print(f"wrote {len(chapters) + 2} chapters and {len(list(figs.glob('*.svg')))} figures to {book}")
    if "--render" in argv:
        from ris.qualify.quarto_probe import quarto_path

        q = quarto_path()
        if not q:
            print("quarto not found")
            raise SystemExit(3)
        for fmt, extra in (("html", []), ("epub", ["--output-dir", "_build/epub"])):
            r = subprocess.run([q, "render", str(book), "--to", fmt, *extra], capture_output=True, text=True)
            print(f"render {fmt}: exit {r.returncode}" + (f"\n{r.stderr[-1500:]}" if r.returncode else ""))
            if r.returncode:
                raise SystemExit(1)
        if "--illustrated" in argv:
            from ris.living.illustrate import verify
            verify(book, list(figs.glob("fig-paper-*")))


if __name__ == "__main__":
    main()
