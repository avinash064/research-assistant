"""N07 diagrams and macros, N08 qualification checks (synthetic IR, no rendering)."""
from ris.modelarch import book as BK
from ris.modelarch import diagram as DG
from ris.modelarch import qualify as Q


def _ir():
    N = lambda i, op, mp, ins, outs: {"id": i, "op_type": op, "module_path": mp, "inputs": ins, "outputs": outs}  # noqa: E731
    nodes = [N("c1", "Conv", "model.backbone", ["px"], ["f"]), N("fl", "Reshape", "model", ["f"], ["tok"]),
             N("e1", "MatMul", "model.encoder", ["tok"], ["mem"]), N("q", "Unsqueeze", "model", ["model.model.query.weight"], ["qe"]),
             N("d1", "MatMul", "model.decoder", ["mem", "qe"], ["h"]), N("b1", "MatMul", "bbox_predictor", ["h"], ["bb"]),
             N("sg", "Sigmoid", "", ["bb"], ["boxes"])]
    mods = [{"path": "", "class": "x.Det", "parent": None, "ops": 7, "parameters": 10},
            {"path": "model", "class": "x.Model", "parent": "", "ops": 5, "parameters": 9},
            {"path": "model.backbone", "class": "x.Backbone", "parent": "model", "ops": 1, "parameters": 3},
            {"path": "model.encoder", "class": "x.Encoder", "parent": "model", "ops": 1, "parameters": 2},
            {"path": "model.decoder", "class": "x.Decoder", "parent": "model", "ops": 1, "parameters": 2},
            {"path": "model.query", "class": None, "parent": "model", "ops": 0, "parameters": 2},
            {"path": "bbox_predictor", "class": "x.Head", "parent": "", "ops": 1, "parameters": 1}]
    t = lambda n, s: {"name": n, "shape": s, "runtime_shape": s}  # noqa: E731
    tensors = [t("px", [1, 3, 8, 8]), t("f", [1, 4, 2, 2]), t("tok", [1, 4, 4]), t("mem", [1, 4, 4]), t("qe", [1, 5, 4]),
               t("h", [1, 5, 4]), t("bb", [1, 5, 4]), t("boxes", [1, 5, 4])]
    params = [{"name": "model.model.query.weight", "shape": [5, 4], "module_path": "model.query", "kind": "parameter"}]
    return {"ir_id": "toy:1", "graph": {"nodes": nodes, "modules": mods, "tensors": tensors, "parameters": params,
                                        "inputs": ["px"], "outputs": ["boxes"]}}


def test_stage_edges_follow_data_flow_through_glue_and_parameters():
    ir = _ir()
    st = DG.stages(ir)
    assert [s["path"] for s in st] == ["model.backbone", "model.encoder", "model.decoder", "model.query", "bbox_predictor"]
    edges, io = DG.stage_edges(ir, st)
    got = {(a, b): label for a, b, label, _ in edges}
    assert got[("model.backbone", "model.encoder")] == "1×4×2×2"  # reached through the parent's reshape;
    # the label is the tensor leaving the source module
    assert got[("model.query", "model.decoder")] == "5×4"  # the weight itself, reshaped in the parent, then consumed
    assert io["outputs"] == {"boxes": "bbox_predictor"} and io["inputs"] == {"px": {"model.backbone"}}
    svg = DG.stage_diagram(ir, vertical=True)
    assert 'data-ir-module="model.encoder"' in svg and 'data-ir-id="toy:1"' in svg and "<script" not in svg
    assert 'data-ir-node="e1"' in DG.module_diagram(ir, "model.encoder")


def test_macro_expansion_renders_or_falls_back_to_verbatim():
    defs, with_args = BK.macros({"m.tex": r"\newcommand{\mQ}{\bm{Q}} \newcommand{\lmatch}[2]{L(#1,#2)} "
                                           r"\DeclareMathOperator*{\argmin}{arg\,min}"})
    assert BK.expand(r"\text{softmax}(\mQ)", defs, with_args) == r"\text{softmax}({\boldsymbol{Q}})"
    assert BK.expand(r"\argmin_\sigma x", defs, with_args) == r"\operatorname*{arg\,min}_\sigma x"   # limits stay below
    assert BK.expand(r"\lmatch{y}{\hat y}", defs, with_args) == r"{L(y,\hat y)}"     # macros with arguments expand
    assert BK.expand(r"\lmatch{\lmatch{a}{b}}{c}", defs, with_args) == r"{L({L(a,b)},c)}"
    assert BK.expand(r"\lmatch y", defs, with_args) is None                       # an unbraced argument stays source
    defs2, with_args2 = BK.macros({"m.tex": r"\newcommand{\opt}[2][x]{#1+#2} \newcommand{\indic}[1]{\mathds{1}_{#1}}"})
    assert with_args2["opt"] is None and BK.expand(r"\opt{a}", defs2, with_args2) is None  # optional argument
    assert BK.expand(r"\indic{c}", defs2, with_args2) == r"{\mathbb{1}_{c}}"
    eq = {"latex": r"\opt{a}", "environment": "equation", "label": None,
          "locator": {"file": "m.tex", "line_start": 3}}
    assert "```latex" in BK.math_block(eq, defs2, with_args2)


def test_qualification_counts_only_inspected_artifacts():
    entry = {"label": "X", "arxiv_id": "1", "plan": "A", "status": "weights_only", "artifacts": [{"name": "w.safetensors"}]}
    renders = [{"model": "x", "artifact": "w.safetensors", "ok": True, "graph_nodes": 3, "expected_nodes": None}]
    r = Q.check_model("x", entry, {"results": []}, None, renders)
    assert r["counted"] and not r["graph_inspected"] and not r["problems"]
    none = Q.check_model("y", {"label": "Y", "arxiv_id": "2", "plan": "C", "artifacts": []}, None, None, [])
    assert not none["counted"] and not none["problems"]
    bad = Q.check_model("x", entry, {"results": []}, None, [{**renders[0], "ok": False}])
    assert bad["problems"] == ["an artifact did not open in Netron"]


def test_paper_equations_are_vetted_before_typesetting():
    from ris.living import pdf

    assert pdf.vetted(r"{\operatorname*{arg\,min}}_{\sigma} \sum_i {{\cal L}_{\rm match}(y_i, {\hat{y}}_{\sigma(i)})}")
    assert pdf.vetted(r"\begin{aligned} a &= b \\ c &= d \end{aligned}")
    for bad in (r"\input{/etc/passwd}", r"\def\x{1} \x", r"\catcode`\@=11", r"x^^41", r"a % comment", r"#1",
                r"\begin{verbatim} x \end{verbatim}", r"\unknownmacro{x}", r"{a", r"a}", r"$x$", r"a & b",
                "∈", r"\immediate\write18{ls}", r"\openout1=x"):
        assert not pdf.vetted(bad), bad
    widths, lw = {"a + b": 50.0, "wide": 600.0, "huge": 2000.0}, 477.0
    assert pdf.typeset_block("a +\n b", widths, lw) == "\n\n$$\na + b\n$$\n"
    assert "resizebox" in pdf.typeset_block("wide", widths, lw)
    assert "too wide" in pdf.typeset_block("huge", widths, lw) and "```latex" in pdf.typeset_block("huge", widths, lw)
    assert "does not typeset" in pdf.typeset_block(r"\x", widths, lw)


def test_trailing_punctuation_never_breaks_a_control_symbol():
    assert BK.trim(r"\left[x\right]\,,") == r"\left[x\right]"      # DETR's Hungarian loss ends this way
    assert BK.trim(r"\bigg(a\bigg)\,.") == r"\bigg(a\bigg)"        # and its IoU loss this way
    assert BK.trim("x = y.\n") == "x = y" and BK.trim(r"f(x) \quad ,") == "f(x)"
    assert BK.trim(r"a \\") == r"a \\" and BK.trim(r"\dot x") == r"\dot x"
    assert BK.trim("\\begin{split}\n\n\n\na = b\n\\end{split}") == "\\begin{split}\na = b\n\\end{split}"  # RT-DETR


def test_old_font_switches_become_math_commands():
    defs, with_args = BK.macros({"m.tex": r"\newcommand{\lmatch}[1]{{\cal L}_{\rm match}(#1)}"})
    assert BK.expand(r"\lmatch{y}", defs, with_args) == r"{{\mathcal{L}}_{\mathrm{match}}(y)}"
    assert BK.expand(r"{\cal {A}_{1}} + {\cal B}", {}, {}) == r"{\mathcal{{A}_{1}}} + {\mathcal{B}}"
    assert BK.expand(r"X_{\rm q} {\bf W}", {}, {}) == r"X_{\mathrm{q}} {\mathbf{W}}"
    assert BK.expand(r"{\text{\rm mh-attn}}", {}, {}) == r"{\text{mh-attn}}"            # text is upright already
    assert BK.expand(r"\text{\bf x}", {}, {}) == r"\text{\bf x}"                        # left alone in text
