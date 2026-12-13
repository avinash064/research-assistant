"""N03 model export and graph-extraction adapters (P3.12).

One interface, interchangeable back-ends. An adapter either produces an artifact (with sha256, export
configuration and, where it runs the model, output parity against PyTorch), or reports UNAVAILABLE or FAILED with
the reason. It never fabricates output.

| adapter              | produces                          | graph | runs model code |
|----------------------|-----------------------------------|-------|-----------------|
| safetensors          | weight inventory (header only)    | no    | no              |
| pytorch-checkpoint   | weight inventory (weights_only)   | no    | no              |
| onnx                 | single-file ONNX (dynamo, legacy) | yes   | library code    |
| torch.export         | ExportedProgram ``.pt2``          | yes   | library code    |
| torchscript          | traced TorchScript ``.pt``        | yes   | library code    |
| torch.fx             | FX graph (text)                   | yes   | library code    |
| tensorflow, openvino | availability check only           | n/a   | no              |

"Library code" means classes of the installed, version-pinned transformers package. Paper repositories' code and
``trust_remote_code`` are never run here.

Absolute paths in export metadata (stack traces) are rewritten as ``package@version:relative/path`` before an
artifact is written, so artifacts carry no local user paths.
"""
from __future__ import annotations

import hashlib
import importlib.metadata as md
import importlib.util
import json
import re
import struct
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path

PARITY_ATOL = 1e-3


class Outcome(str, Enum):
    OK = "ok"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


@dataclass
class Result:
    adapter: str
    outcome: Outcome
    format: str | None = None
    graph: bool = False
    files: list[dict] = field(default_factory=list)
    config: dict = field(default_factory=dict)
    reason: str = ""
    seconds: float = 0.0
    parity: dict | None = None
    details: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["outcome"] = self.outcome.value
        return d


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def file_record(path: Path, data_dir: Path) -> dict:
    return {"path": str(path.resolve().relative_to(data_dir.resolve())), "name": path.name,
            "sha256": sha256_file(path), "size_bytes": path.stat().st_size}


def versions() -> dict:
    out = {}
    for pkg in ("torch", "transformers", "timm", "onnx", "onnxruntime", "onnxscript", "safetensors"):
        try:
            out[pkg] = md.version(pkg)
        except md.PackageNotFoundError:
            pass
    return out


# ------------------------------------------------------------------------------------------- path sanitising
_FRAME = re.compile(r'File "([^"]+)", line (\d+), in (\S+)')

# Pinned clones of paper repositories (set by the sandbox worker): absolute root -> (label, commit).
# Frames inside them become ``label@commit:relative/path``, e.g. ``dino@d84a491d…:models/dino/dino.py``.
VENDOR_ROOTS: dict[str, tuple[str, str]] = {}


def portable_path(path: str, ris_root: Path | None = None) -> str:
    """``/…/site-packages/transformers/models/x.py`` -> ``transformers@4.57.1:models/x.py``; RIS -> ``ris:…``."""
    for root, (label, commit) in VENDOR_ROOTS.items():
        if path.startswith(root.rstrip("/") + "/"):
            return f"{label}@{commit}:{path[len(root.rstrip('/')) + 1:]}"
    m = re.search(r"/(?:site-packages|sandbox/site)/([^/]+)/(.*)$", path)
    if m:
        pkg = m.group(1)
        try:
            ver = md.version(pkg)
        except md.PackageNotFoundError:
            ver = "?"
        return f"{pkg}@{ver}:{m.group(2)}"
    if ris_root and path.startswith(str(ris_root.resolve())):
        return "ris:" + str(Path(path).resolve().relative_to(ris_root.resolve()))
    return "external:" + Path(path).name


def sanitize_trace(text: str, ris_root: Path | None = None) -> str:
    return _FRAME.sub(lambda m: f'File "{portable_path(m.group(1), ris_root)}", line {m.group(2)}, in {m.group(3)}',
                      text)


def parse_frames(trace: str) -> list[dict]:
    return [{"file": f, "line": int(line), "symbol": sym} for f, line, sym in _FRAME.findall(trace or "")]


# ------------------------------------------------------------------------------------------- weight inventories
def safetensors_header(path: Path) -> dict:
    """Read the safetensors JSON header without loading tensors or running code."""
    with open(path, "rb") as f:
        (n,) = struct.unpack("<Q", f.read(8))
        if n > 100 * 2**20:
            raise ValueError("safetensors header too large")
        header = json.loads(f.read(n))
    header.pop("__metadata__", None)
    return {k: {"dtype": v["dtype"], "shape": v["shape"]} for k, v in header.items()}


def summarize_inventory(tensors: dict[str, dict]) -> dict:
    count = 0
    dtypes: dict[str, int] = {}
    prefixes: dict[str, int] = {}
    for name, t in tensors.items():
        n = 1
        for d in t["shape"]:
            n *= int(d)
        count += n
        dtypes[t["dtype"]] = dtypes.get(t["dtype"], 0) + 1
        top = ".".join(name.split(".")[:2])
        prefixes[top] = prefixes.get(top, 0) + n
    return {"tensors": len(tensors), "parameters": count, "dtypes": dtypes,
            "top_modules": dict(sorted(prefixes.items(), key=lambda kv: -kv[1])[:20])}


class SafetensorsAdapter:
    name, produces, graph = "safetensors", "safetensors", False

    def available(self) -> tuple[bool, str]:
        return True, ""

    def run(self, ctx) -> Result:
        t0 = time.monotonic()
        path = ctx.weights_file("model.safetensors")
        if path is None:
            return Result(self.name, Outcome.UNAVAILABLE, reason="no model.safetensors in the pinned repository")
        inv = safetensors_header(path)
        ctx.inventory = inv
        return Result(self.name, Outcome.OK, format="safetensors", files=[file_record(path, ctx.data_dir)],
                      details=summarize_inventory(inv), seconds=round(time.monotonic() - t0, 2),
                      config={"read": "header only"})


class CheckpointAdapter:
    name, produces, graph = "pytorch-checkpoint", "pytorch-checkpoint", False

    def available(self) -> tuple[bool, str]:
        return True, ""

    def run(self, ctx) -> Result:
        import torch

        t0 = time.monotonic()
        path = ctx.official_checkpoint
        if path is None:
            return Result(self.name, Outcome.UNAVAILABLE, reason="no official checkpoint fetched for this model")
        import argparse

        # weights_only=True: the restricted unpickler never builds arbitrary objects. The one extra class allowed
        # is argparse.Namespace (training args stored beside the weights), which only holds attributes.
        loaded_with = {"torch.load": "weights_only=True", "allowlisted_globals": ["argparse.Namespace"]}
        with torch.serialization.safe_globals([argparse.Namespace]):
            try:
                obj = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
                loaded_with["mmap"] = True
            except RuntimeError as exc:
                if "mmap" not in str(exc):
                    raise
                obj = torch.load(path, map_location="cpu", weights_only=True)
                loaded_with["mmap"] = False
                loaded_with["note"] = "legacy (non-zip) serialization; loaded without mmap"
        state = obj.get("model", obj) if isinstance(obj, dict) else obj
        inv = {k: {"dtype": str(v.dtype).replace("torch.", ""), "shape": list(v.shape)}
               for k, v in state.items() if hasattr(v, "shape")}
        return Result(self.name, Outcome.OK, format="pytorch-checkpoint", files=[file_record(path, ctx.data_dir)],
                      details={**summarize_inventory(inv), "top_level_keys": sorted(obj)[:10] if isinstance(obj, dict) else []},
                      config=loaded_with, seconds=round(time.monotonic() - t0, 2))


# ------------------------------------------------------------------------------------------- graph exports
def _parity(reference, outputs, names) -> dict:
    import numpy as np

    diffs = {n: float(np.abs(np.asarray(o) - r.detach().numpy()).max()) for n, o, r in zip(names, outputs, reference)}
    return {"max_abs_diff": diffs, "atol": PARITY_ATOL, "passed": all(v <= PARITY_ATOL for v in diffs.values())}


class OnnxAdapter:
    name, produces, graph = "onnx", "onnx", True

    def available(self) -> tuple[bool, str]:
        missing = [p for p in ("onnx", "onnxruntime", "onnxscript") if importlib.util.find_spec(p) is None]
        return (not missing, f"missing packages: {', '.join(missing)}" if missing else "")

    def run(self, ctx) -> Result:
        import onnx
        import onnxruntime as ort
        import torch

        t0 = time.monotonic()
        out = ctx.out_dir / f"{ctx.model_id}.onnx"
        attempts = []
        cfg = {}
        for exporter in ("dynamo", "legacy"):
            try:
                if exporter == "dynamo":
                    torch.onnx.export(ctx.wrapper, (ctx.example,), out, dynamo=True, external_data=False,
                                      input_names=["pixel_values"], output_names=ctx.spec["outputs"])
                    cfg = {"exporter": "torch.onnx dynamo", "external_data": False}
                else:
                    torch.onnx.export(ctx.wrapper, (ctx.example,), out, dynamo=False, opset_version=17,
                                      input_names=["pixel_values"], output_names=ctx.spec["outputs"])
                    cfg = {"exporter": "torch.onnx legacy (TorchScript)", "opset": 17}
                break
            except Exception as exc:  # noqa: BLE001 - recorded, then the next exporter is tried
                attempts.append(f"{exporter}: {type(exc).__name__}: {str(exc)[:300]}")
        else:
            return Result(self.name, Outcome.FAILED, reason="; ".join(attempts), seconds=round(time.monotonic() - t0, 2))
        model = onnx.load(out)
        n_sanitized = 0
        for node in model.graph.node:
            for p in node.metadata_props:
                if p.key == "pkg.torch.onnx.stack_trace":
                    p.value = sanitize_trace(p.value, ctx.ris_root)
                    n_sanitized += 1
        onnx.save(model, out)
        onnx.checker.check_model(str(out), full_check=True)
        sess = ort.InferenceSession(str(out), providers=["CPUExecutionProvider"])
        got = sess.run(None, {sess.get_inputs()[0].name: ctx.example.numpy()})
        cfg.update({"opset": [o.version for o in model.opset_import if o.domain == ""][0],
                    "input_shape": ctx.spec["input_shape"], "stack_traces_relativized": n_sanitized,
                    "failed_attempts": attempts})
        ctx.onnx_path = out
        return Result(self.name, Outcome.OK, format="onnx", graph=True, files=[file_record(out, ctx.data_dir)],
                      config=cfg, parity=_parity(ctx.reference, got, ctx.spec["outputs"]),
                      details={"nodes": len(model.graph.node), "initializers": len(model.graph.initializer),
                               "checker": "onnx.checker full_check passed"},
                      seconds=round(time.monotonic() - t0, 2))


class TorchExportAdapter:
    name, produces, graph = "torch.export", "pt2", True

    def available(self) -> tuple[bool, str]:
        return True, ""

    def run(self, ctx) -> Result:
        import torch

        t0 = time.monotonic()
        try:
            ep = torch.export.export(ctx.wrapper, (ctx.example,))
        except Exception as exc:  # noqa: BLE001
            return Result(self.name, Outcome.FAILED, reason=f"{type(exc).__name__}: {str(exc)[:400]}",
                          seconds=round(time.monotonic() - t0, 2))
        out = ctx.out_dir / f"{ctx.model_id}.pt2"
        torch.export.save(ep, out)
        with torch.no_grad():
            got = [o.numpy() for o in ep.module()(ctx.example)]
        nodes = [n for n in ep.graph.nodes if n.op == "call_function"]
        return Result(self.name, Outcome.OK, format="pt2", graph=True, files=[file_record(out, ctx.data_dir)],
                      config={"exporter": "torch.export.export", "strict": False, "input_shape": ctx.spec["input_shape"]},
                      parity=_parity(ctx.reference, got, ctx.spec["outputs"]),
                      details={"call_function_nodes": len(nodes)}, seconds=round(time.monotonic() - t0, 2))


class TorchScriptAdapter:
    name, produces, graph = "torchscript", "torchscript", True

    def available(self) -> tuple[bool, str]:
        return True, ""

    def run(self, ctx) -> Result:
        import torch

        t0 = time.monotonic()
        try:
            traced = torch.jit.trace(ctx.wrapper, (ctx.example,), check_trace=False)
        except Exception as exc:  # noqa: BLE001
            return Result(self.name, Outcome.FAILED, reason=f"{type(exc).__name__}: {str(exc)[:400]}",
                          seconds=round(time.monotonic() - t0, 2))
        out = ctx.out_dir / f"{ctx.model_id}.torchscript.pt"
        traced.save(str(out))
        with torch.no_grad():
            got = [o.numpy() for o in torch.jit.load(str(out))(ctx.example)]
        return Result(self.name, Outcome.OK, format="torchscript", graph=True, files=[file_record(out, ctx.data_dir)],
                      config={"exporter": "torch.jit.trace", "check_trace": False,
                              "input_shape": ctx.spec["input_shape"]},
                      parity=_parity(ctx.reference, got, ctx.spec["outputs"]), seconds=round(time.monotonic() - t0, 2))


class TorchFxAdapter:
    name, produces, graph = "torch.fx", "fx-text", True

    def available(self) -> tuple[bool, str]:
        return True, ""

    def run(self, ctx) -> Result:
        import torch

        t0 = time.monotonic()
        errors = []
        try:
            from transformers.utils.fx import symbolic_trace as hf_trace

            gm = hf_trace(ctx.model, input_names=["pixel_values"])
            how = "transformers.utils.fx.symbolic_trace"
        except Exception as exc:  # noqa: BLE001
            errors.append(f"transformers fx: {type(exc).__name__}: {str(exc)[:200]}")
            try:
                gm = torch.fx.symbolic_trace(ctx.wrapper)
                how = "torch.fx.symbolic_trace"
            except Exception as exc2:  # noqa: BLE001
                errors.append(f"torch.fx: {type(exc2).__name__}: {str(exc2)[:200]}")
                return Result(self.name, Outcome.FAILED, reason="; ".join(errors),
                              seconds=round(time.monotonic() - t0, 2))
        out = ctx.out_dir / f"{ctx.model_id}.fx.txt"
        out.write_text(str(gm.graph))
        return Result(self.name, Outcome.OK, format="fx-text", graph=True, files=[file_record(out, ctx.data_dir)],
                      config={"tracer": how}, details={"nodes": len(list(gm.graph.nodes)), "earlier_failures": errors},
                      seconds=round(time.monotonic() - t0, 2))


class TensorFlowAdapter:
    name, produces, graph = "tensorflow", "savedmodel", True

    def available(self) -> tuple[bool, str]:
        if importlib.util.find_spec("tensorflow") is None:
            return False, ("tensorflow is not installed in the shared venv, and there is no maintained "
                           "PyTorch-to-TensorFlow converter; installing it needs a dry-run check against the "
                           "Grounding DINO packages first")
        return False, "tensorflow is installed but no conversion path is implemented"

    def run(self, ctx) -> Result:
        ok, why = self.available()
        return Result(self.name, Outcome.UNAVAILABLE, reason=why)


class OpenVinoAdapter:
    name, produces, graph = "openvino", "openvino-ir", True

    def available(self) -> tuple[bool, str]:
        if importlib.util.find_spec("openvino") is None:
            return False, ("openvino is not installed; when installed it can convert the exported ONNX "
                           "(ov.convert_model) to IR .xml/.bin, which Netron opens")
        return True, ""

    def run(self, ctx) -> Result:
        ok, why = self.available()
        if not ok:
            return Result(self.name, Outcome.UNAVAILABLE, reason=why)
        if ctx.onnx_path is None:
            return Result(self.name, Outcome.UNAVAILABLE, reason="needs the ONNX export first")
        import openvino as ov

        t0 = time.monotonic()
        model = ov.convert_model(str(ctx.onnx_path))
        out = ctx.out_dir / f"{ctx.model_id}.xml"
        ov.save_model(model, str(out))
        files = [file_record(out, ctx.data_dir), file_record(out.with_suffix(".bin"), ctx.data_dir)]
        return Result(self.name, Outcome.OK, format="openvino-ir", graph=True, files=files,
                      config={"converter": "openvino.convert_model(onnx)"}, seconds=round(time.monotonic() - t0, 2))


ADAPTERS = [SafetensorsAdapter(), CheckpointAdapter(), OnnxAdapter(), TorchExportAdapter(), TorchScriptAdapter(),
            TorchFxAdapter(), TensorFlowAdapter(), OpenVinoAdapter()]
