"""Selection-conditioned output parity for detectors that keep the top-k proposals (DINO, two-stage DETRs).

Plain parity compares the exported graph's outputs with PyTorch's at an absolute tolerance. A top-k selection is
discontinuous: when two proposal scores differ by less than the numeric difference between two runtimes (DINO's
lowest selected scores are ~4e-6 apart), the runtimes may keep a different proposal or order, and every output
after the selection moves. Plain parity then fails even for a correct graph, and it cannot tell such a graph from a
wrong one.

This check splits the graph at each TopK node and needs both halves to match:

1. **Before the selection**: the TopK input (the proposal scores) equals PyTorch's within the tolerance.
2. **After the selection**: with PyTorch's own TopK values and indices fed into the graph in place of ONNX Runtime's,
   the final outputs equal PyTorch's within the tolerance.

It also reports how the two runtimes' selections differ and the smallest score gap involved, so a reader can see
the disagreement is a near-tie and not a modelling error. Only ONNX Runtime runs here; the graph is parsed as data.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ris.modelarch.adapters import PARITY_ATOL


def parity_ok(result: dict) -> bool:
    """An export's outputs match PyTorch: plainly, or with the top-k selection held fixed (see module docstring)."""
    par = result.get("parity") or {}
    return bool(par.get("passed") or (par.get("selection_conditioned") or {}).get("passed"))


def topk_references(folder: Path) -> list[dict]:
    refs, i = [], 0
    while (folder / f"reference_topk{i}_input.npy").is_file():
        refs.append({k: np.load(folder / f"reference_topk{i}_{k}.npy", allow_pickle=False)
                     for k in ("input", "values", "indices")})
        i += 1
    return refs


def selection_conditioned(onnx_path: Path, feed: dict, reference: dict[str, np.ndarray], refs: list[dict],
                          *, atol: float = PARITY_ATOL) -> dict:
    import onnx
    import onnxruntime as ort

    base = onnx.load(onnx_path)
    tks = [n for n in base.graph.node if n.op_type == "TopK"]
    out_names = [o.name for o in base.graph.output]
    if not refs or len(tks) != len(refs):
        return {"available": False, "reason": f"{len(tks)} TopK nodes in the graph, {len(refs)} recorded torch.topk calls"}

    # 1. before the selection, and the selection ONNX Runtime makes on its own
    probe = onnx.ModelProto()
    probe.CopyFrom(base)
    extra = [x for n in tks for x in (n.input[0], n.output[0], n.output[1])]
    for name in extra:
        probe.graph.output.append(onnx.helper.make_empty_tensor_value_info(name))
    sess = ort.InferenceSession(probe.SerializeToString(), providers=["CPUExecutionProvider"])
    got = dict(zip(out_names + extra, sess.run(out_names + extra, feed)))
    stages = []
    for n, ref in zip(tks, refs):
        scores = got[n.input[0]]
        pre = float(np.abs(scores - ref["input"]).max()) if scores.shape == ref["input"].shape else None
        mine, theirs = got[n.output[1]].reshape(-1), ref["indices"].reshape(-1)
        swapped = np.where(mine != theirs)[0]
        flat = ref["input"].reshape(ref["input"].shape[0], -1)[0] if ref["input"].ndim > 1 else ref["input"]
        gap = (float(np.abs(flat[mine[swapped]] - flat[theirs[swapped]]).max()) if len(swapped) and
               mine.max() < flat.size and theirs.max() < flat.size else 0.0)
        stages.append({"node": n.name, "k": int(theirs.size), "pre_selection_max_abs_diff": pre,
                       "same_members": len(set(mine.tolist()) & set(theirs.tolist())),
                       "same_positions": int((mine == theirs).sum()),
                       "max_score_gap_where_selection_differs": gap})

    # 2. after the selection: PyTorch's choice replaces ONNX Runtime's
    forced = onnx.ModelProto()
    forced.CopyFrom(base)
    forced_feed = dict(feed)
    for i, (n, ref) in enumerate(zip(tks, refs)):
        for j, (arr, label) in enumerate(((ref["values"], "values"), (ref["indices"], "indices"))):
            old, new = n.output[j], f"ris_reference_topk{i}_{label}"
            for other in forced.graph.node:
                for k, name in enumerate(other.input):
                    if name == old:
                        other.input[k] = new
            elem = onnx.helper.np_dtype_to_tensor_dtype(arr.dtype)
            forced.graph.input.append(onnx.helper.make_tensor_value_info(new, elem, list(arr.shape)))
            forced_feed[new] = arr
    sess = ort.InferenceSession(forced.SerializeToString(), providers=["CPUExecutionProvider"])
    post = {name: float(np.abs(v - reference[name]).max()) for name, v in zip(out_names, sess.run(out_names, forced_feed))
            if name in reference}
    pre_ok = all(s["pre_selection_max_abs_diff"] is not None and s["pre_selection_max_abs_diff"] <= atol for s in stages)
    post_ok = bool(post) and all(v <= atol for v in post.values())
    return {"available": True, "mode": "selection_conditioned", "atol": atol, "stages": stages,
            "post_selection_max_abs_diff": post, "passed": pre_ok and post_ok,
            "note": "outputs equal PyTorch's when both runtimes keep the same top-k proposals; the proposal scores "
                    "themselves equal PyTorch's before the selection"}
