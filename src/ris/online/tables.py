"""PB07: result tables from a paper's LaTeX, and author-reported benchmark observations from them (Plan C).

A table is read from its ``tabular`` body: header rows (before the first rule after the top), data rows, the caption
and the label. Each numeric cell becomes one observation: the row label (usually the model or variant), the column
header (usually the metric, sometimes with a dataset from a spanning header above it), the value as printed, and the
caption as the stated conditions. Nothing is inferred: a dataset, metric, training schedule, hardware or precision the
table does not name stays ``None`` and is listed in ``missing``. Observations are ``author_reported``; RIS has not
reproduced them. They feed P5.13 and P5.14 (meta-analysis); no research alpha score is computed here.
"""
from __future__ import annotations

import re

FIELDS = ("model_variant", "dataset", "metric", "value", "training", "hardware", "precision", "input_resolution")
RULE = re.compile(r"\\(toprule|midrule|bottomrule|hline|cline\{[^}]*\}|cmidrule(\([^)]*\))?\{[^}]*\}|specialrule\{[^}]*\}"
                  r"\{[^}]*\}\{[^}]*\})")
NUMBER = re.compile(r"^[<>~≈]?\s*[-+−]?\d+(?:[.,]\d+)?(?:\s*(?:±|\\pm)\s*\d+(?:\.\d+)?)?\s*(%|x|×|k|K|M|B|G|ms|s)?\*?$")
DATASET_HINT = re.compile(r"\b(COCO|ImageNet|CIFAR-?\d*|VTAB[-\w]*|GLUE|SuperGLUE|MMLU|SQuAD|WMT\w*|ADE20K|Cityscapes|"
                          r"VOC|LVIS|Kinetics\w*|Alpaca\w*|AlpacaFarm|TL;DR|HH-RLHF|QM9|ZINC|OGB\w*|MoleculeNet|"
                          r"BBH|GSM8K|HumanEval|FGVC|CUB|Flowers|Cars|Pets)\b", re.I)


def _strip(cell: str) -> str:
    c = re.sub(r"\\(multicolumn|multirow)\s*\{[^}]*\}\s*\{[^}]*\}\s*", "", cell)
    c = re.sub(r"\\(rotatebox|resizebox|scalebox|makebox|parbox|raisebox)\s*(\[[^\]]*\])*\s*(\{[^}]*\}\s*){1,2}(?=\{)", "", c)
    c = re.sub(r"\\(rotatebox|resizebox|scalebox)\s*(\[[^\]]*\])*\s*\{[^}]*\}", "", c)
    c = re.sub(r"\\(makecell|shortstack|thead)\s*(\[[^\]]*\])?", "", c)
    c = c.replace("\\#", "#").replace("\\&", "&").replace("\\_", "_")
    c = c.replace("\\\\", " ")  # a line break inside a cell
    c = re.sub(r"\\(cite[pt]?|ref|label)\*?\s*(\[[^\]]*\])?\{[^}]*\}", "", c)
    c = re.sub(r"\\(textbf|textit|emph|underline|mathbf|mathrm|text|bf|it|textsc|texttt|uline|textcolor\{[^}]*\})\b", "", c)
    c = c.replace("\\pm", "±").replace("\\%", "%").replace("\\times", "×").replace("~", " ").replace("$", "")
    c = re.sub(r"\\[a-zA-Z]+\*?", " ", c)
    return re.sub(r"\s+", " ", c.replace("{", "").replace("}", "")).strip()


def _span(cell: str) -> int:
    m = re.search(r"\\multicolumn\s*\{(\d+)\}", cell)
    return int(m.group(1)) if m else 1


def _rows(body: str) -> tuple[list[list[str]], list[list[str]]]:
    """Header rows and data rows; a header ends at the first rule after any content."""
    body = re.sub(r"%[^\n]*", "", body)
    header, data, seen_content, in_header = [], [], False, True
    for chunk in re.split(r"\\\\(?:\s*\[[^\]]*\])?", body):
        if RULE.search(chunk) and seen_content and in_header:
            in_header = False
        chunk = RULE.sub(" ", chunk).strip()
        if not chunk:
            continue
        cells = [c for c in re.split(r"(?<!\\)&", chunk)]
        expanded = []
        for c in cells:
            expanded += [_strip(c)] + [""] * (_span(c) - 1)
        if not any(expanded):
            continue
        seen_content = True
        (header if in_header else data).append(expanded)
    if not data and len(header) > 1:  # no rule after the header: first row is the header
        header, data = header[:1], header[1:]
    return header, data


def extract(doc: str, plain, sections: list[tuple[int, int, str]] | None = None) -> list[dict]:
    """Tables of an expanded LaTeX document. ``plain`` converts LaTeX to text; ``sections`` are (start, end, title)
    spans used to say where a table sits."""
    from ris.figures.latex import balanced

    out = []
    for n, m in enumerate(re.finditer(r"\\begin\{table\*?\}(.*?)\\end\{table\*?\}", doc, re.S), start=1):
        env = m.group(1)
        cap = re.search(r"\\caption\s*(?:\[[^\]]*\])?\s*\{", env)
        caption = plain(balanced(env, cap.end() - 1)[0]) if cap else ""
        label = re.search(r"\\label\{([^}]*)\}", env)
        tab = re.search(r"\\begin\{(tabular[x*]?|tabulary|longtable)\}", env)
        if not tab:
            continue
        rest = env[tab.end():]
        if rest.lstrip().startswith("{") and tab.group(1) in ("tabularx", "tabulary"):
            rest = rest[rest.index("}") + 1:]
        if rest.lstrip().startswith("{"):
            _, after = balanced(rest, rest.index("{"))
            rest = rest[after:]
        end = re.search(r"\\end\{" + re.escape(tab.group(1)) + r"\}", rest)
        header, data = _rows(rest[:end.start()] if end else rest)
        where = next((t for s, e, t in (sections or []) if s <= m.start() < e), None)
        out.append({"number": n, "label": label.group(1) if label else None, "caption": caption[:600],
                    "section": where, "header": header[:3], "rows": data[:80], "locator": {"span": [m.start(), m.end()]}})
    return out


def observations(tables: list[dict], *, paper_id: str, revision: str) -> list[dict]:
    obs = []
    for t in tables:
        cols = len(max(t["rows"] or [[]], key=len))
        heads = [[(h[i] if i < len(h) else "") for i in range(cols)] for h in t["header"]]
        # carry a spanning header (e.g. a dataset over several metric columns) to the right
        for h in heads:
            for i in range(1, len(h)):
                if not h[i] and h[i - 1] and len(heads) > 1 and h is heads[0]:
                    h[i] = h[i - 1]
        ablation = bool(re.search(r"ablat", (t["caption"] or "") + " " + (t["label"] or ""), re.I))
        last_label = None
        for r_i, row in enumerate(t["rows"]):
            label = row[0] if row and row[0] and not NUMBER.match(row[0]) else last_label
            last_label = label or last_label
            for c_i, cell in enumerate(row):
                if c_i == 0 and label == row[0] or not cell or not NUMBER.match(cell):
                    continue
                col = " / ".join(x for x in (h[c_i] if c_i < len(h) else "" for h in heads) if x) or None
                text = " ".join(filter(None, [col, t["caption"]]))
                ds = DATASET_HINT.search(text)
                o = {"paper_id": paper_id, "revision": revision, "table": t["number"], "table_label": t["label"],
                     "model_variant": label, "metric": heads[-1][c_i] if heads and c_i < len(heads[-1]) and heads[-1][c_i]
                     else col, "column": col, "dataset": ds.group(0) if ds else None, "value": cell,
                     "conditions": t["caption"] or None, "ablation": ablation, "training": None, "hardware": None,
                     "precision": None, "input_resolution": None, "status": "author_reported", "reproduced": False,
                     "locator": {**t["locator"], "row": r_i, "column": c_i}}
                o["missing"] = [f for f in FIELDS if not o.get(f)]
                obs.append(o)
    return obs
