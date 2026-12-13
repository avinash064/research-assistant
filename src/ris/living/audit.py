"""Diagnostic only. Never change reference predictions, membership or acceptance tolerances."""

import json

import numpy as np

from ris.common.paths import data_dir
from ris.modelarch.specs import SPECS


def compare(reference_ids, actual_ids, scores, tie_atol=1e-5):
    ref, got = map(lambda a: np.asarray(a).ravel(), (reference_ids, actual_ids))
    scores = np.asarray(scores).ravel()
    if ref.size != got.size or any(
        len(set(a)) != len(a) or min(a) < 0 or max(a) >= len(scores) for a in (ref, got)
    ):
        raise ValueError("Expected unique candidate IDs for one image")
    lookup = {int(v): i for i, v in enumerate(got)}
    pairs = [(i, lookup[int(v)]) for i, v in enumerate(ref) if int(v) in lookup]
    gap = np.abs(scores[ref] - scores[got])
    return pairs, dict(
        k=len(ref),
        same_position=int(sum(ref == got)),
        matched=len(pairs),
        permutation_only=len(pairs) == len(ref),
        within_tie_band=bool(np.all(gap <= tie_atol)),
        max_gap=float(gap.max()),
        tie_atol=tie_atol,
    )


def run(mid):
    import onnx
    import onnxruntime as ort
    import torch

    path = data_dir() / "models/exports" / mid
    model = onnx.load(path / (mid + ".onnx"))
    (top,) = [n for n in model.graph.node if n.op_type == "TopK"]
    model.graph.output.append(onnx.helper.make_empty_tensor_value_info(top.output[1]))
    sess = ort.InferenceSession(
        model.SerializeToString(), providers=["CPUExecutionProvider"]
    )
    x = torch.randn(
        *SPECS[mid]["input_shape"], generator=torch.Generator().manual_seed(0)
    ).numpy()
    names = ["logits", "pred_boxes", top.output[1]]
    logits, boxes, selected = sess.run(names, {sess.get_inputs()[0].name: x})
    load = lambda key: np.load(path / f"reference_{key}.npy", allow_pickle=False)
    pairs, stats = compare(load("topk0_indices"), selected, load("topk0_input"))
    a, b = zip(*pairs)
    for name, output in zip(names, [logits, boxes]):
        ref = load(name)
        stats[name] = {
            "direct_max_abs": float(np.max(abs(ref - output))),
            "common_id_max_abs": float(np.max(abs(ref[:, a] - output[:, b]))),
        }
    return stats


if __name__ == "__main__":
    print(json.dumps({m: run(m) for m in ("dino-4scale", "rf-detr-base")}, indent=2))
