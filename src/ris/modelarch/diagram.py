"""N07 static vector diagrams from the Architecture IR (no Graphviz, no browser).

* ``stage_diagram``: the detector's main modules ("stages") left to right. An edge A -> B exists only when an
  operator in B consumes a tensor produced in A, directly or through glue operators that belong to no stage (e.g. a
  flatten in the parent's forward). Edge labels are tensor shapes, runtime-verified where the IR says so.
* ``module_diagram``: one module's operators as a layered graph, top to bottom, labelled with output shapes.

Every element carries ``data-ir-*`` attributes (module path, node id, tensor name), so a figure traces to the IR.
"""
from __future__ import annotations

from collections import defaultdict
from html import escape

FONT = "system-ui, -apple-system, 'Segoe UI', sans-serif"
INK, INK2, LINE, FILL, ACCENT = "#191919", "#666666", "#9a9a9a", "#ffffff", "#2370cd"


def _shape(t: dict | None) -> str:
    if not t:
        return ""
    s = t.get("runtime_shape") or t.get("shape") or []
    return "×".join(str(d) for d in s)


def _numfmt(n: int) -> str:
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.1f}K" if n >= 1e3 else str(n)


def stages(ir: dict, *, expand_share: float = 0.6) -> list[dict]:
    """Root's children, expanding any child that holds most operators (``model`` in DETR) one level."""
    mods = {m["path"]: m for m in ir["graph"]["modules"]}
    total = max(1, mods.get("", {}).get("ops", 1))
    children = lambda p: [m for m in ir["graph"]["modules"] if m.get("parent") == p]  # noqa: E731
    out = []
    for c in children(""):
        kids = [k for k in children(c["path"]) if k["ops"] or k["parameters"]]
        if c["ops"] / total >= expand_share and len(kids) >= 2:
            out += kids
        elif c["ops"] or c["parameters"]:
            out.append(c)
    return out


def stage_edges(ir: dict, st: list[dict]) -> tuple[list[tuple], dict]:
    paths = [s["path"] for s in st]

    def owner(mp: str | None) -> str | None:
        if mp is None:
            return None
        for p in paths:
            if mp == p or mp.startswith(p + "."):
                return p
        return None

    nodes = ir["graph"]["nodes"]
    tensors = {t["name"]: t for t in ir["graph"]["tensors"]}
    producer, consumers = {}, defaultdict(list)
    for n in nodes:
        for o in n["outputs"]:
            producer[o] = n
        for i in n["inputs"]:
            consumers[i].append(n)
    edges: dict[tuple, list[str]] = defaultdict(list)
    for n in nodes:
        a = owner(n.get("module_path"))
        if a is None:
            continue
        for out_t in n["outputs"]:
            # walk forward through glue operators (owned by no stage) until another stage is reached
            frontier, seen = [(out_t, out_t)], set()
            while frontier:
                t, first = frontier.pop()
                if t in seen:
                    continue
                seen.add(t)
                for c in consumers.get(t, []):
                    b = owner(c.get("module_path"))
                    if b == a:
                        continue
                    if b is not None:
                        if first not in edges[(a, b)]:
                            edges[(a, b)].append(first)
                    else:
                        frontier += [(o, first) for o in c["outputs"]]
    outputs = {}
    for o in ir["graph"]["outputs"]:
        n = producer.get(o)
        while n is not None and owner(n.get("module_path")) is None:  # back through glue to the producing stage
            ins = [i for i in n["inputs"] if i in producer]
            n = producer[ins[0]] if ins else None
        if n is not None:
            outputs[o] = owner(n["module_path"])
    inputs = {}
    for i in ir["graph"]["inputs"]:
        frontier, seen = [i], set()
        while frontier:
            t = frontier.pop()
            if t in seen:
                continue
            seen.add(t)
            for c in consumers.get(t, []):
                b = owner(c.get("module_path"))
                if b is not None:
                    inputs.setdefault(i, set()).add(b)
                else:
                    frontier += c["outputs"]
    # weights of a parameter-only stage (e.g. DETR's object queries) consumed directly by another stage
    params = {p["name"]: p for p in ir["graph"]["parameters"]}
    for name, prm in params.items():
        a = owner(prm.get("module_path"))
        if a is None:
            continue
        frontier, seen = list(consumers.get(name, [])), set()
        while frontier:  # through glue operators (DETR reshapes its query embeddings in the parent's forward)
            c = frontier.pop()
            if c["id"] in seen:
                continue
            seen.add(c["id"])
            b = owner(c.get("module_path"))
            if b is None:
                frontier += [d for o in c["outputs"] for d in consumers.get(o, [])]
            elif b != a and name not in edges[(a, b)]:
                edges[(a, b)].append(name)
    shaped = {**tensors, **{k: {"shape": v["shape"]} for k, v in params.items()}}

    def numel(t: str) -> int:
        n = 1
        for d in (shaped.get(t) or {}).get("runtime_shape") or (shaped.get(t) or {}).get("shape") or [0]:
            n *= int(d) if isinstance(d, int) else 1
        return n

    out = []
    for (a, b), ts in edges.items():
        main = max(ts, key=numel)  # the largest crossing tensor is the main data path
        out.append((a, b, _shape(shaped.get(main)), main))
    return out, {"outputs": outputs, "inputs": inputs, "tensors": tensors}


def _layers(names: list[str], edges: list[tuple[str, str]]) -> dict[str, int]:
    layer = {n: 0 for n in names}
    for _ in range(len(names)):
        changed = False
        for a, b in edges:
            if a in layer and b in layer and layer[b] < layer[a] + 1:
                layer[b] = layer[a] + 1
                changed = True
        if not changed:
            break
    return layer


def stage_diagram(ir: dict, *, title: str = "", vertical: bool = False) -> str:
    st = stages(ir)
    edges, io = stage_edges(ir, st)
    connected = {a for a, *_ in edges} | {b for _, b, *_ in edges} | set(io["outputs"].values()) | \
        {b for bs in io["inputs"].values() for b in bs}
    st = [s for s in st if s["path"] in connected]  # tied or unused modules have no data flow to draw
    names = ["__in__"] + [s["path"] for s in st] + ["__out__"]
    e2 = [(a, b) for a, b, _, _ in edges] + [("__in__", b) for bs in io["inputs"].values() for b in bs] + \
         [(a, "__out__") for a in io["outputs"].values()]
    layer = _layers(names, [e for e in e2 if e[0] != e[1]])
    cols: dict[int, list[str]] = defaultdict(list)
    for n in names:
        cols[layer[n]].append(n)
    bw, bh, gx, gy, top = 190, 74, 92, 30, 46 if title else 16
    pos = {}
    if vertical:  # layers top to bottom: fits a book column
        gx, gy = 26, 56
        width = max(len(v) for v in cols.values()) * (bw + gx) - gx + 40
        height = top + (max(cols) + 1) * (bh + gy) - gy + 20
        for row, ns in sorted(cols.items()):
            x0 = (width - (len(ns) * (bw + gx) - gx)) / 2
            for k, n in enumerate(ns):
                pos[n] = (x0 + k * (bw + gx), top + row * (bh + gy))
    else:
        height = max(len(v) for v in cols.values()) * (bh + gy) + top + 20
        for col, ns in sorted(cols.items()):
            y0 = top + (height - top - len(ns) * (bh + gy)) / 2
            for k, n in enumerate(ns):
                pos[n] = (20 + col * (bw + gx), y0 + k * (bh + gy))
        width = 20 + (max(cols) + 1) * (bw + gx) - gx + 20
    smap = {s["path"]: s for s in st}
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" width="{width:.0f}" '
           f'height="{height:.0f}" font-family="{FONT}" data-ir-id="{escape(ir.get("ir_id", ""))}">',
           '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
           f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{LINE}"/></marker></defs>']
    if title:
        out.append(f'<text x="20" y="26" font-size="15" font-weight="600" fill="{INK}">{escape(title)}</text>')

    def edge(a, b, label, tensor=""):
        (x1, y1), (x2, y2) = pos[a], pos[b]
        if vertical:
            sx, sy, ex, ey = x1 + bw / 2, y1 + bh, x2 + bw / 2, y2
            my = (sy + ey) / 2
            d = f"M{sx:.0f},{sy:.0f} C{sx:.0f},{my:.0f} {ex:.0f},{my:.0f} {ex:.0f},{ey - 2:.0f}"
            lx, ly, anchor = (sx + ex) / 2 + 6, my + 4, "start"
        else:
            sx, sy, ex, ey = x1 + bw, y1 + bh / 2, x2, y2 + bh / 2
            mx = (sx + ex) / 2
            d = f"M{sx:.0f},{sy:.0f} C{mx:.0f},{sy:.0f} {mx:.0f},{ey:.0f} {ex - 2:.0f},{ey:.0f}"
            lx, ly, anchor = mx, (sy + ey) / 2 - 6, "middle"
        out.append(f'<path d="{d}" fill="none" stroke="{LINE}" stroke-width="1.4" marker-end="url(#arr)" '
                   f'data-ir-tensor="{escape(tensor)}"/>')
        if label:
            out.append(f'<text x="{lx:.0f}" y="{ly:.0f}" font-size="10.5" fill="{INK2}" '
                       f'text-anchor="{anchor}">{escape(label)}</text>')

    for a, b, label, tensor in edges:
        edge(a, b, label, tensor)
    for i, bs in io["inputs"].items():
        for b in bs:
            edge("__in__", b, _shape(io["tensors"].get(i)), i)
    for o, a in io["outputs"].items():
        edge(a, "__out__", _shape(io["tensors"].get(o)), o)
    for n, (x, y) in pos.items():
        if n in ("__in__", "__out__"):
            head, names_ = ("input", list(io["inputs"])) if n == "__in__" else ("outputs", list(io["outputs"]))
            out.append(f'<rect x="{x}" y="{y + 10}" width="{bw}" height="{bh - 20}" rx="18" fill="#f3f3f3" '
                       f'stroke="{LINE}"/><text x="{x + bw / 2}" y="{y + bh / 2 - 3}" font-size="11" fill="{INK2}" '
                       f'text-anchor="middle">{head}</text><text x="{x + bw / 2}" y="{y + bh / 2 + 13}" font-size="12" '
                       f'fill="{INK}" text-anchor="middle">{escape(", ".join(names_))}</text>')
            continue
        s = smap[n]
        cls = (s.get("class") or "").split(".")[-1]
        out.append(f'<g data-ir-module="{escape(n)}"><rect x="{x}" y="{y}" width="{bw}" height="{bh}" rx="8" '
                   f'fill="{FILL}" stroke="{ACCENT}" stroke-width="1.3"/>'
                   f'<text x="{x + 10}" y="{y + 21}" font-size="13" font-weight="600" fill="{INK}">'
                   f'{escape(n.split(".")[-1])}</text>'
                   f'<text x="{x + 10}" y="{y + 39}" font-size="11" fill="{INK2}">{escape(cls[:28])}</text>'
                   f'<text x="{x + 10}" y="{y + 60}" font-size="11" fill="{INK}">{_numfmt(s["parameters"])} params · '
                   f'{s["ops"]} ops</text></g>')
    out.append("</svg>")
    return "\n".join(out)


def module_diagram(ir: dict, module_path: str, *, max_nodes: int = 60) -> str:
    nodes = [n for n in ir["graph"]["nodes"] if (n.get("module_path") or "") == module_path
             or (n.get("module_path") or "").startswith(module_path + ".")][:max_nodes]
    tensors = {t["name"]: t for t in ir["graph"]["tensors"]}
    ids = {n["id"] for n in nodes}
    producer = {o: n["id"] for n in nodes for o in n["outputs"]}
    edges = [(producer[i], n["id"], i) for n in nodes for i in n["inputs"] if i in producer]
    layer = _layers([n["id"] for n in nodes], [(a, b) for a, b, _ in edges])
    rows: dict[int, list[dict]] = defaultdict(list)
    for n in nodes:
        rows[layer[n["id"]]].append(n)
    bw, bh, gx, gy = 150, 40, 18, 34
    width = max(len(r) for r in rows.values()) * (bw + gx) + 40
    height = (max(rows) + 1) * (bh + gy) + 40
    pos = {}
    for r, ns in sorted(rows.items()):
        x0 = (width - len(ns) * (bw + gx) + gx) / 2
        for k, n in enumerate(ns):
            pos[n["id"]] = (x0 + k * (bw + gx), 20 + r * (bh + gy))
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.0f} {height:.0f}" width="{width:.0f}" '
           f'height="{height:.0f}" font-family="{FONT}" data-ir-module="{escape(module_path)}">',
           '<defs><marker id="arr2" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" '
           f'orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{LINE}"/></marker></defs>']
    for a, b, t in edges:
        (x1, y1), (x2, y2) = pos[a], pos[b]
        out.append(f'<line x1="{x1 + bw / 2:.0f}" y1="{y1 + bh:.0f}" x2="{x2 + bw / 2:.0f}" y2="{y2 - 2:.0f}" '
                   f'stroke="{LINE}" stroke-width="1.1" marker-end="url(#arr2)" data-ir-tensor="{escape(t)}"/>')
    for n in nodes:
        x, y = pos[n["id"]]
        shape = _shape(tensors.get(n["outputs"][0])) if n["outputs"] else ""
        stroke = ACCENT if n["op_type"] in ("MatMul", "Gemm", "Conv", "Softmax", "GridSample") else LINE
        out.append(f'<g data-ir-node="{escape(n["id"])}"><rect x="{x:.0f}" y="{y:.0f}" width="{bw}" height="{bh}" '
                   f'rx="6" fill="{FILL}" stroke="{stroke}" stroke-width="1.2"/>'
                   f'<text x="{x + bw / 2:.0f}" y="{y + 16:.0f}" font-size="12" font-weight="600" fill="{INK}" '
                   f'text-anchor="middle">{escape(n["op_type"])}</text>'
                   f'<text x="{x + bw / 2:.0f}" y="{y + 31:.0f}" font-size="10" fill="{INK2}" text-anchor="middle">'
                   f'{escape(shape)}</text></g>')
    out.append("</svg>")
    return "\n".join(out)
