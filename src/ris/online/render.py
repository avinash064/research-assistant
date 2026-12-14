"""PB05: equations as MathML, a dimension check, and standalone HTML pages for summaries and blogs.

MathML comes from pandoc's TeX-maths parser (``quarto pandoc --mathml``): it parses, it never runs TeX, so no
third-party TeX is executed. The same vetting as the reference-08 PDF (``ris.living.pdf.vetted``) is recorded for
each equation, because only vetted equations may later be typeset by XeLaTeX.

The dimension check is deliberately narrow: it reads the shapes the authors state next to an equation
("W_1 \\in R^{d x D}") and tests the products of adjacent matrix symbols on its right-hand side. It reports
``consistent``, ``inconsistent`` (with the pair) or ``not_checkable``; it never claims more.
"""
from __future__ import annotations

import html
import re
import subprocess

from ris.living.pdf import one_line, vetted


def mathml(equations: list[str]) -> list[str | None]:
    """MathML for each LaTeX equation, ``None`` where pandoc cannot parse it. One pandoc run for the batch."""
    from ris.qualify.quarto_probe import quarto_path

    if not equations:
        return []
    md = "\n\n".join(f"RISMARK{i}\n\n$$\n{one_line(e)}\n$$" for i, e in enumerate(equations))
    try:
        out = subprocess.run([quarto_path(), "pandoc", "-f", "markdown", "-t", "html", "--mathml"], input=md,
                             capture_output=True, text=True, timeout=120).stdout
    except (OSError, subprocess.TimeoutExpired):
        return [None] * len(equations)
    parts = re.split(r"<p>RISMARK(\d+)</p>", out)
    found: dict[int, str | None] = {}
    for i in range(1, len(parts) - 1, 2):
        m = re.search(r"<math\b.*?</math>", parts[i + 1], re.S)
        found[int(parts[i])] = m.group(0) if m else None
    return [found.get(i) for i in range(len(equations))]


def _sym(s: str) -> str:
    s = re.sub(r"\\(boldsymbol|mathbf|mathrm|bm|mathit|textit|text)\s*\{([^{}]*)\}", r"\2", s)
    return re.sub(r"[\s{}\\]", "", s)


def _shape(s: str) -> tuple[str, ...]:
    return tuple(p.strip(" {}\\") for p in re.split(r"\\times|×|\*|,", s) if p.strip(" {}\\"))


def check_dimensions(eq: dict) -> dict:
    dims = {_sym(d["symbol"]): _shape(d["shape"]) for d in eq.get("dimensions", [])}
    latex = eq.get("latex_expanded") or eq.get("latex") or ""
    rhs = latex.split("=", 1)[1] if "=" in latex else latex
    rhs = re.sub(r"\\(textit|text|mathrm|operatorname)\s*\{[A-Za-z-]+\}\s*\(", "(", rhs)  # elementwise f(x) wrappers
    tokens = re.findall(r"\\(?:boldsymbol|mathbf|bm)\s*\{[^{}]*\}(?:_\{[^{}]*\}|_\w)?|[()]", rhs)
    seq = [t for t in tokens if t not in "()"]
    pairs, checked = [], 0
    for a, b in zip(seq, seq[1:]):
        sa, sb = dims.get(_sym(a)), dims.get(_sym(b))
        if sa and sb and len(sa) == 2 and len(sb) == 2:
            checked += 1
            if sa[1] != sb[0]:
                pairs.append({"left": _sym(a), "right": _sym(b), "shapes": [list(sa), list(sb)]})
    if not checked:
        return {"status": "not_checkable", "reason": "no adjacent product of symbols with stated 2-D shapes"}
    return {"status": "inconsistent" if pairs else "consistent", "products_checked": checked, "mismatches": pairs,
            "scope": "adjacent matrix products with shapes stated by the authors"}


def prepare_math(rep: dict) -> list[dict]:
    """Equations of a representation with MathML, vetting and the dimension check."""
    eqs = rep.get("math", [])
    sources = [e.get("latex_expanded") or e["latex"] for e in eqs]
    rendered = mathml(sources)
    out = []
    for e, src, mm in zip(eqs, sources, rendered):
        out.append({**e, "display_latex": one_line(src), "mathml": mm, "rendered": mm is not None,
                    "vetted_for_print": vetted(one_line(src)), "dimension_check": check_dimensions(e)})
    return out


# ------------------------------------------------------------------------------------------- standalone pages
CSS = ("body{font:16px/1.6 Georgia,serif;max-width:860px;margin:32px auto;padding:0 20px;color:#1d2433}"
       "h1{font-size:28px}h2{font-size:21px;margin-top:30px;border-bottom:1px solid #e4e7ec}"
       ".meta,.src{color:#667085;font-size:13px}.author{border-left:3px solid #1f5fd6;padding-left:12px}"
       ".ris{border-left:3px solid #18794e;padding-left:12px;background:#f4faf6}.na{color:#8a6d00}"
       "figure img{max-width:100%}table{border-collapse:collapse;font-size:13px}td,th{border:1px solid #ddd;"
       "padding:3px 6px}.eq{overflow-x:auto;margin:10px 0}")


def _e(x) -> str:
    return html.escape(str(x or ""))


def _loc(q: dict) -> str:
    loc = q.get("locator") or {}
    sec = q.get("section") or loc.get("section")
    return f'<span class="src">({_e(sec)})</span>' if sec else ""


def page(doc: dict, *, title: str, figure_url=lambda sha: f"figures/{sha}") -> str:
    """A self-contained HTML page for a summary or a blog: author quotations, RIS explanations and not-applicable
    sections are visibly different. MathML is pandoc's own output; every other value is escaped."""
    out = [f"<!doctype html><html><head><meta charset='utf-8'><title>{_e(title)}</title><style>{CSS}</style></head><body>",
           f"<h1>{_e(title)}</h1>", f"<p class='meta'>{_e(doc.get('notice'))}</p>"]
    for b in doc.get("blocks", []):
        out.append(f"<h2>{_e(b.get('n', ''))}. {_e(b['heading'])}</h2>" if b.get("n") else f"<h2>{_e(b['heading'])}</h2>")
        if b.get("status") != "available":
            out.append(f"<p class='na'>{_e(b.get('reason'))}</p>")
        for q in b.get("author", []):
            out.append(f"<p class='author'>“{_e(q['text'])}” {_loc(q)}</p>")
        for r in b.get("ris", []):
            out.append(f"<p class='ris'><b>RIS explanation ({_e(r.get('generator'))}):</b> {_e(r['text'])} "
                       f"<span class='src'>sources: {_e(', '.join(map(str, r.get('sources', []))))}</span></p>")
        for e in b.get("equations", []):
            out.append(f"<div class='eq'>{e['mathml'] if e.get('mathml') else '<code>' + _e(e['display_latex']) + '</code>'}</div>")
            for v in e.get("variables", []):
                out.append(f"<p class='author'><code>{_e(v['symbol'])}</code>: {_e(v['meaning'])}</p>")
            if e.get("dimensions"):
                out.append("<p class='author'>Shapes stated by the authors: " + ", ".join(
                    f"<code>{_e(d['symbol'])}</code> ∈ ℝ<sup>{_e(d['shape'])}</sup>" for d in e["dimensions"]) + "</p>")
            dc = e.get("dimension_check") or {}
            if dc.get("status") in ("consistent", "inconsistent"):
                out.append(f"<p class='src'>Dimension check: {_e(dc['status'])} ({_e(dc.get('products_checked'))} "
                           f"products, {_e(dc.get('scope'))})</p>")
        for f in b.get("figures", []):
            img = f"<img src='{_e(figure_url(f['image']))}' alt='{_e(f.get('caption'))}'>" if f.get("image") else ""
            out.append(f"<figure>{img}<figcaption>{_e(f.get('caption'))} <span class='src'>{_e(f.get('attribution'))}"
                       f"</span></figcaption></figure>")
            for m in f.get("mentions", []):
                out.append(f"<p class='author'>“{_e(m)}”</p>")
        if b.get("observations"):
            out.append("<table><tr><th>Model or variant</th><th>Column</th><th>Value</th><th>Dataset</th>"
                       "<th>Table</th></tr>" + "".join(
                           f"<tr><td>{_e(o['model_variant'])}</td><td>{_e(o['column'])}</td><td>{_e(o['value'])}</td>"
                           f"<td>{_e(o['dataset'] or 'not stated')}</td><td>{_e(o['table'])}</td></tr>"
                           for o in b["observations"]) + "</table>")
        for p in b.get("papers", []):
            out.append(f"<p>{_e(p.get('title'))} <span class='src'>{_e(p.get('paper_id'))}</span></p>")
        for link in b.get("links", []):
            if str(link.get("url", "")).startswith("https://"):
                out.append(f"<p><a href='{_e(link['url'])}'>{_e(link.get('label') or link['url'])}</a></p>")
        for k, v in (b.get("facts") or {}).items():
            out.append(f"<p>{_e(k)}: {_e(v)}</p>")
    out.append("</body></html>")
    return "\n".join(out)
