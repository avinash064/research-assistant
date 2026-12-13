"""Runs INSIDE the qualified sandbox only (P3.19, P3.20): build an official model, load its weights, export graphs.

Started by ``ris.modelarch.sandboxed`` as ``python -s -B -m ris.modelarch.sandbox_worker job.json`` under the
Seatbelt profile of ``ris.modelarch.sandbox``. It has no network, can read only the granted inputs and code, and can
write only its run folder. It writes ``out/result.json`` plus the artifacts; the trusted side treats all of it as
untrusted data.

Builders change nothing in the official code except where the code cannot run on this machine. Each such change is
listed in ``result.json`` under ``substitutions`` and copied into the manifest.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
import types
from pathlib import Path


def _dino(job: dict):
    import torch

    root = Path(job["code_root"])
    sys.path.insert(0, str(root))
    subs = []
    # The repository's deformable attention imports a CUDA extension at module load. Its own pure-PyTorch reference
    # (ms_deform_attn_core_pytorch, same file; equality with the CUDA kernel is asserted in ops/test.py) is used.
    stub = types.ModuleType("MultiScaleDeformableAttention")

    def _no_cuda(*_a, **_k):
        raise RuntimeError("CUDA extension MultiScaleDeformableAttention is not available in the sandbox")

    stub.ms_deform_attn_forward = stub.ms_deform_attn_backward = _no_cuda
    sys.modules["MultiScaleDeformableAttention"] = stub
    import models.dino.ops.modules.ms_deform_attn as msmod
    from models.dino.ops.functions.ms_deform_attn_func import ms_deform_attn_core_pytorch

    class ReferenceMSDeformAttnFunction:
        @staticmethod
        def apply(value, spatial_shapes, level_start_index, sampling_locations, attention_weights, im2col_step):
            return ms_deform_attn_core_pytorch(value, spatial_shapes, sampling_locations, attention_weights)

    msmod.MSDeformAttnFunction = ReferenceMSDeformAttnFunction
    subs.append({"component": "MSDeformAttnFunction (CUDA extension MultiScaleDeformableAttention)",
                 "replaced_by": "ms_deform_attn_core_pytorch",
                 "source": "models/dino/ops/functions/ms_deform_attn_func.py",
                 "why": "CUDA-only kernel; the repository's own PyTorch reference, which ops/test.py checks against "
                        "the kernel (allclose), computes the same function on CPU"})

    from util.slconfig import SLConfig

    cfg = SLConfig.fromfile(str(root / job["config"]))
    # main.py: parser defaults first, then every config key the command line did not set.
    args = argparse.Namespace(dataset_file="coco", device="cpu", masks=False, seed=42, amp=False, debug=False,
                              frozen_weights=None, backbone_dir=None, rank=0, world_size=1, local_rank=None)
    for k, v in cfg._cfg_dict.to_dict().items():
        if not hasattr(args, k):
            setattr(args, k, v)
    from models.registry import MODULE_BUILD_FUNCS
    import models.dino  # noqa: F401 - registers build_dino

    model, _criterion, _post = MODULE_BUILD_FUNCS.get(args.modelname)(args)
    with torch.serialization.safe_globals([argparse.Namespace]):
        ckpt = torch.load(job["weights"], map_location="cpu", weights_only=True)
    state = ckpt["model"] if isinstance(ckpt, dict) and "model" in ckpt else ckpt
    res = model.load_state_dict(state, strict=False)
    load = {"checkpoint_keys": sorted(ckpt)[:12] if isinstance(ckpt, dict) else [],
            "tensors": len(state), "missing_keys": list(res.missing_keys)[:50],
            "unexpected_keys": list(res.unexpected_keys)[:50],
            "strict": not res.missing_keys and not res.unexpected_keys,
            "parameters": sum(p.numel() for p in model.parameters()),
            "torch.load": "weights_only=True, allowlisted_globals=[argparse.Namespace]",
            "config": job["config"], "modelname": args.modelname}
    from util.misc import NestedTensor

    class DinoExport(torch.nn.Module):
        """pixel_values -> (logits, boxes): an all-valid mask, as for a single unpadded image."""

        def __init__(self, m):
            super().__init__()
            self.model = m

        def forward(self, pixel_values):
            b, _, h, w = pixel_values.shape
            mask = torch.zeros((b, h, w), dtype=torch.bool, device=pixel_values.device)
            out = self.model(NestedTensor(pixel_values, mask))
            return out["pred_logits"], out["pred_boxes"]

    return model, DinoExport(model.eval()).eval(), load, subs


def _rfdetr(job: dict):
    import torch

    root = Path(job["code_root"])
    sys.path.insert(0, str(root / "src"))
    import rfdetr

    cls = getattr(rfdetr, job["variant"])
    det = cls(pretrain_weights=job["weights"], device="cpu")
    model = det.model.model
    model.eval()
    n_params = sum(p.numel() for p in model.parameters())
    model.export()  # the package's own export mode: forward_export(tensors) -> (boxes, logits)

    class RFDETRExport(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.model = m

        def forward(self, pixel_values):
            boxes, logits = self.model(pixel_values)[:2]
            return logits, boxes

    load = {"variant": job["variant"], "pretrain_weights": Path(job["weights"]).name, "parameters": n_params,
            "loader": "rfdetr load_pretrain_weights (safe torch.load; trust_checkpoint=False)",
            "export_mode": "LWDETR.export() -> forward_export", "rfdetr_version": getattr(rfdetr, "__version__", None)}
    return model, RFDETRExport(model).eval(), load, []


BUILDERS = {"dino": _dino, "rfdetr": _rfdetr}


def main() -> None:
    job = json.loads(Path(sys.argv[1]).read_text())
    out = Path(job["out_dir"])
    result: dict = {"model_id": job["model_id"], "started": time.time(), "results": [], "substitutions": []}
    try:
        import numpy as np
        import torch

        from ris.modelarch import adapters

        for root, (label, commit) in job["vendor_roots"].items():
            adapters.VENDOR_ROOTS[root] = (label, commit)
        torch.set_num_threads(int(job.get("threads", 4)))
        torch.manual_seed(0)
        t0 = time.monotonic()
        model, wrapper, load, subs = BUILDERS[job["builder"]](job)
        result.update(load=load, substitutions=subs, build_seconds=round(time.monotonic() - t0, 1))
        example = torch.randn(*job["input_shape"], generator=torch.Generator().manual_seed(0))
        np.save(out / "example.npy", example.numpy(), allow_pickle=False)
        # Record every torch.topk call of the reference run (inputs and chosen indices): detectors that keep the top-k
        # proposals change discontinuously when near-equal scores swap, so parity is also checked with the selection
        # held fixed (ris.modelarch.parity). The real function is restored before any export.
        calls, real_topk = [], torch.topk

        def recording_topk(inp, k, *a, **kw):
            res = real_topk(inp, k, *a, **kw)
            calls.append((inp.detach().clone(), res.values.detach().clone(), res.indices.detach().clone()))
            return res

        torch.topk = recording_topk
        try:
            with torch.no_grad():
                reference = wrapper(example)
        finally:
            torch.topk = real_topk
        for i, (inp, vals, idx) in enumerate(calls):
            np.save(out / f"reference_topk{i}_input.npy", inp.numpy(), allow_pickle=False)
            np.save(out / f"reference_topk{i}_values.npy", vals.numpy(), allow_pickle=False)
            np.save(out / f"reference_topk{i}_indices.npy", idx.numpy(), allow_pickle=False)
        result["reference_topk_calls"] = len(calls)
        result["reference_shapes"] = {n: list(t.shape) for n, t in zip(job["outputs"], reference)}
        for n, t in zip(job["outputs"], reference):  # PyTorch outputs, for parity diagnostics outside
            np.save(out / f"reference_{n}.npy", t.detach().numpy(), allow_pickle=False)
        ctx = types.SimpleNamespace(model_id=job["model_id"], spec={"input_shape": job["input_shape"],
                                                                     "outputs": job["outputs"]},
                                    out_dir=out, data_dir=out, wrapper=wrapper, model=model, example=example,
                                    reference=reference, ris_root=Path(job["ris_root"]), onnx_path=None)
        for adapter in (adapters.OnnxAdapter(), adapters.TorchExportAdapter(), adapters.TorchScriptAdapter(),
                        adapters.TorchFxAdapter()):
            try:
                res = adapter.run(ctx)
            except Exception as exc:  # noqa: BLE001 - one adapter failing never stops the others
                res = adapters.Result(adapter.name, adapters.Outcome.FAILED,
                                      reason=f"{type(exc).__name__}: {str(exc)[:400]}")
            result["results"].append(res.as_dict())
            print(f"  {adapter.name:14} {res.outcome.value:8} {res.reason[:120]}", flush=True)
        result["versions"] = adapters.versions()
        result["ok"] = True
    except Exception as exc:  # noqa: BLE001 - reported to the trusted side
        result["ok"] = False
        result["error"] = f"{type(exc).__name__}: {str(exc)[:600]}"
        result["traceback"] = traceback.format_exc()[-4000:]
        print(result["traceback"], flush=True)
    result["seconds"] = round(time.time() - result.pop("started"), 1)
    (out / "result.json").write_text(json.dumps(result, indent=1, default=str))


if __name__ == "__main__":
    main()
