"""Selection-conditioned parity: a correct graph whose top-k order differs on a near-tie passes; a wrong graph fails."""
from __future__ import annotations

import numpy as np
import onnx
from onnx import TensorProto, helper

from ris.modelarch.parity import parity_ok, selection_conditioned


def _graph(path, scale: float) -> None:
    """scores X[1,6] -> TopK(k=3) -> Gather(X, indices) * scale -> Y[1,3]."""
    nodes = [
        helper.make_node("Constant", [], ["k"], value=helper.make_tensor("kv", TensorProto.INT64, [1], [3])),
        helper.make_node("TopK", ["X", "k"], ["vals", "idx"], name="node_topk", axis=1),
        helper.make_node("GatherElements", ["X", "idx"], ["picked"], axis=1),
        helper.make_node("Constant", [], ["s"], value=helper.make_tensor("sv", TensorProto.FLOAT, [], [scale])),
        helper.make_node("Mul", ["picked", "s"], ["Y"]),
    ]
    g = helper.make_graph(nodes, "toy", [helper.make_tensor_value_info("X", TensorProto.FLOAT, [1, 6])],
                          [helper.make_tensor_value_info("Y", TensorProto.FLOAT, [1, 3])])
    onnx.save(helper.make_model(g, opset_imports=[helper.make_opsetid("", 17)]), path)


def _case():
    x = np.array([[0.9, 0.5, 0.5000001, 0.1, 0.2, 0.3]], dtype=np.float32)  # a near-tie at ranks 2 and 3
    ref_idx = np.array([[0, 1, 2]], dtype=np.int64)  # the other runtime broke the tie the other way
    ref_vals = np.take_along_axis(x, ref_idx, 1)
    refs = [{"input": x, "values": ref_vals, "indices": ref_idx}]
    return x, refs, {"Y": 2 * ref_vals}


def test_near_tie_fails_plain_parity_but_passes_when_selection_is_fixed(tmp_path):
    x, refs, reference = _case()
    _graph(tmp_path / "ok.onnx", 2.0)
    res = selection_conditioned(tmp_path / "ok.onnx", {"X": x}, reference, refs)
    assert res["available"] and res["passed"], res
    assert res["stages"][0]["pre_selection_max_abs_diff"] == 0.0
    assert res["stages"][0]["same_members"] == 3
    assert parity_ok({"parity": {"passed": False, "selection_conditioned": res}})


def test_wrong_graph_fails_even_with_the_selection_fixed(tmp_path):
    x, refs, reference = _case()
    _graph(tmp_path / "bad.onnx", 3.0)
    res = selection_conditioned(tmp_path / "bad.onnx", {"X": x}, reference, refs)
    assert res["available"] and not res["passed"]
    assert res["post_selection_max_abs_diff"]["Y"] > 0.1
    assert not parity_ok({"parity": {"passed": False, "selection_conditioned": res}})


def test_unmatched_topk_count_is_reported_not_guessed(tmp_path):
    x, refs, reference = _case()
    _graph(tmp_path / "ok.onnx", 2.0)
    res = selection_conditioned(tmp_path / "ok.onnx", {"X": x}, reference, refs * 2)
    assert res == {"available": False, "reason": "1 TopK nodes in the graph, 2 recorded torch.topk calls"}
