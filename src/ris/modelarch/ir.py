"""N05 Architecture Intermediate Representation (P3.14).

One versioned JSON document per model. Every node, tensor and module carries a provenance level:

* ``conceptual``: stated in the paper only (Plan C); no artifact backs it.
* ``static_inferred``: derived without running anything (ONNX shape inference, weight headers, configs).
* ``exported``: present in an exported or published artifact (an operator in the ONNX graph, an initializer).
* ``runtime_verified``: observed while the artifact ran (a tensor's actual shape equalled the static shape).

Operator-to-module-to-source links come from the exporter's own node metadata (``pkg.torch.onnx.name_scopes``,
``class_hierarchy``, ``stack_trace``), never from name matching. Source paths are package-relative
(``transformers@4.57.1:models/detr/modeling_detr.py``), and the repository and revision are recorded for each.
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from pathlib import Path

from ris.common.io import utc_now
from ris.modelarch.adapters import parse_frames, sha256_file

SCHEMA_VERSION = "ris.architecture-ir/1"
LEVELS = ("conceptual", "static_inferred", "exported", "runtime_verified")
LIBRARY_REPOS = {"transformers": "huggingface/transformers", "timm": "huggingface/pytorch-image-models",
                 "torch": "pytorch/pytorch", "torchvision": "pytorch/vision"}
# Paper repositories run in the sandbox: the revision in a frame is the pinned commit, not a package version.
VENDOR_REPOS = {"dino": "IDEA-Research/DINO", "rfdetr": "roboflow/rf-detr"}
_ATEN = re.compile(r"target=(torch\.ops\.[\w.]+)")
_OP_LEVEL = ("aten.", "prims.", "_operator.", "builtins.", "<built-in")


def _list(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        out = ast.literal_eval(value)
        return [str(x) for x in out] if isinstance(out, (list, tuple)) else []
    except (ValueError, SyntaxError):
        return []


def _module_path(scope: str) -> str:
    """Drop the RIS wrapper level: ``model.model.backbone`` -> ``model.backbone``; ``model`` -> ``""`` (root)."""
    parts = scope.split(".") if scope else []
    return ".".join(parts[1:])


# Code that defines model architectures (torch is the runtime). torchvision defines the ResNet backbones that paper
# repositories build on; the paper repositories define everything else.
MODEL_LIBRARIES = ("transformers", "timm", "torchvision", *VENDOR_REPOS)


def _source(frames: list[dict], prefer: tuple[str, ...] = MODEL_LIBRARIES) -> dict | None:
    """Innermost frame in a model-defining library, else innermost library frame; with repository and revision."""
    parsed = []
    for f in frames:
        m = re.match(r"([\w.-]+)@([^:]+):(.+)", f["file"])
        if m and m.group(1) in LIBRARY_REPOS:
            parsed.append({"file": m.group(3), "line": f["line"], "symbol": f["symbol"], "package": m.group(1),
                           "repository": LIBRARY_REPOS[m.group(1)], "revision": f"v{m.group(2)}"})
        elif m and m.group(1) in VENDOR_REPOS:
            parsed.append({"file": m.group(3), "line": f["line"], "symbol": f["symbol"], "package": m.group(1),
                           "repository": VENDOR_REPOS[m.group(1)], "revision": m.group(2)})
    preferred = [x for x in parsed if x["package"] in prefer]
    return (preferred or parsed or [None])[-1]


def _attr(a) -> object:
    import onnx

    v = onnx.helper.get_attribute_value(a)
    if isinstance(v, bytes):
        return v.decode(errors="replace")[:200]
    if isinstance(v, onnx.TensorProto):
        return {"tensor": list(v.dims), "dtype": onnx.TensorProto.DataType.Name(v.data_type)}
    if isinstance(v, onnx.GraphProto):
        return {"subgraph": v.name, "nodes": len(v.node)}
    if isinstance(v, (list, tuple)):
        return [x.decode(errors="replace") if isinstance(x, bytes) else x for x in v][:64]
    return v


def _tinfo(v) -> tuple[list, str | None]:
    import onnx

    tt = v.type.tensor_type
    shape = [d.dim_value if d.HasField("dim_value") else (d.dim_param or None) for d in tt.shape.dim] \
        if tt.HasField("shape") else None
    dtype = onnx.TensorProto.DataType.Name(tt.elem_type) if tt.elem_type else None
    return shape, dtype


def build_ir_from_onnx(onnx_path: Path, *, model_id: str, manifest: dict, data: Path) -> dict:
    import onnx

    model = onnx.load(onnx_path)
    inferred = onnx.shape_inference.infer_shapes(model, strict_mode=False, data_prop=True)
    g = inferred.graph
    graph_inputs = {v.name for v in g.input}
    graph_outputs = {v.name for v in g.output}
    inits = {i.name: i for i in g.initializer}
    nodes, module_class = [], {}
    for n in model.graph.node:
        meta = {p.key: p.value for p in n.metadata_props}
        scopes = _list(meta.get("pkg.torch.onnx.name_scopes"))
        classes = _list(meta.get("pkg.torch.onnx.class_hierarchy"))
        # The exporter appends the operator itself (scope 'linear_3', class 'aten.linear.default'): keep modules only.
        pairs = [(sc, c) for sc, c in zip(scopes, classes) if not c.startswith(_OP_LEVEL)]
        for sc, c in pairs:
            if sc:  # '' is the RIS wrapper
                module_class.setdefault(_module_path(sc), c)
        frames = parse_frames(meta.get("pkg.torch.onnx.stack_trace", ""))
        aten = _ATEN.search(meta.get("pkg.torch.onnx.fx_node", ""))
        nodes.append({
            "id": n.name, "op_type": n.op_type, "domain": n.domain or "ai.onnx",
            "inputs": list(n.input), "outputs": list(n.output),
            "attributes": {a.name: _attr(a) for a in n.attribute},
            "module_path": _module_path(pairs[-1][0]) if pairs and pairs[-1][0] else ("" if pairs else None),
            "module_class": pairs[-1][1] if pairs else None,
            "aten_op": aten.group(1) if aten else None,
            "source": _source(frames), "op_source": _source(frames, prefer=()), "provenance": "exported",
        })
    tensors = {}
    for v in list(g.input) + list(g.value_info) + list(g.output):
        if v.name in inits:
            continue
        shape, dtype = _tinfo(v)
        known = shape is not None and all(isinstance(d, int) and d > 0 for d in shape)
        tensors[v.name] = {"name": v.name, "shape": shape, "dtype": dtype,
                           "kind": "input" if v.name in graph_inputs else "output" if v.name in graph_outputs
                           else "intermediate", "provenance": "static_inferred" if known else "exported"}
    consumers: dict[str, set] = {}
    for nd in nodes:
        for i in nd["inputs"]:
            if i in inits and nd["module_path"] is not None:
                consumers.setdefault(i, set()).add(nd["module_path"])
    params = {}
    for name, t in inits.items():
        dtype = onnx.TensorProto.DataType.Name(t.data_type)
        rec = {"name": name, "shape": list(t.dims), "dtype": dtype,
               # floating initialisers are weights (possibly folded); integer/bool ones are shape constants
               "kind": "parameter" if dtype in ("FLOAT", "FLOAT16", "BFLOAT16", "DOUBLE") else "constant",
               "provenance": "exported"}
        if name.startswith("model."):  # state-dict name: the owning module is the name prefix
            path = name.split(".", 1)[1]
            rec.update(module_path=path.rsplit(".", 1)[0] if "." in path else "", module_from="parameter_name")
        else:  # a constant the exporter's optimiser folded (e.g. a transposed weight): use its consumer's module
            mods = consumers.get(name, set())
            rec.update(module_path=next(iter(mods)) if len(mods) == 1 else "",
                       module_from="consumer_node" if len(mods) == 1 else
                       ("shared_by_modules" if mods else "unconsumed"))
        params[name] = rec
    modules = _modules(nodes, params, module_class)
    src = manifest.get("source") or {}
    onnx_result = next((r for r in manifest.get("results", []) if r["adapter"] == "onnx"), {})
    ir = {
        "schema_version": SCHEMA_VERSION, "ir_id": f"{model_id}:{sha256_file(onnx_path)[:16]}",
        "generated_utc": utc_now(),
        "model": {"id": model_id, "label": manifest.get("label"), "arxiv_id": manifest.get("arxiv_id"),
                  "weights": manifest.get("init"), "hf_repo": src.get("hf_repo"), "revision": src.get("revision"),
                  "classification": src.get("classification"), "ported_by": src.get("ported_by"),
                  "official_repository": manifest.get("official_repository")},
        "artifact": {"format": "onnx", "path": str(onnx_path.resolve().relative_to(data.resolve())),
                     "sha256": sha256_file(onnx_path), "export_config": onnx_result.get("config"),
                     "parity": onnx_result.get("parity"), "versions": manifest.get("versions")},
        "graph": {"inputs": sorted(graph_inputs), "outputs": [v.name for v in g.output], "nodes": nodes,
                  "tensors": list(tensors.values()), "parameters": list(params.values()), "modules": modules},
        "equations": [], "evidence": [], "verification": {"runtime_shapes": None},
    }
    ir["summary"] = summarize(ir)
    return ir


def _modules(nodes: list[dict], params: dict, module_class: dict) -> list[dict]:
    ops: dict[str, Counter] = {}
    for n in nodes:
        path = n["module_path"]
        if path is None:
            continue
        parts = path.split(".") if path else []
        for i in range(len(parts) + 1):
            ops.setdefault(".".join(parts[:i]), Counter())[n["op_type"]] += 1
    nparams: Counter = Counter()
    for p in params.values():
        if p["kind"] != "parameter":
            continue
        parts = p["module_path"].split(".") if p["module_path"] else []
        size = 1
        for d in p["shape"]:
            size *= d
        for i in range(len(parts) + 1):
            nparams[".".join(parts[:i])] += size
    out = []
    for path in sorted(set(ops) | set(nparams)):
        out.append({"path": path, "class": module_class.get(path), "parent": path.rsplit(".", 1)[0] if "." in path
                    else ("" if path else None), "ops": sum(ops.get(path, Counter()).values()),
                    "op_types": dict(ops.get(path, Counter()).most_common(8)), "parameters": nparams.get(path, 0),
                    "provenance": "exported"})
    return out


def summarize(ir: dict) -> dict:
    g = ir["graph"]
    prov = Counter(x["provenance"] for x in g["nodes"] + g["tensors"] + g["parameters"])
    with_src = sum(1 for n in g["nodes"] if n["source"])
    return {"nodes": len(g["nodes"]), "tensors": len(g["tensors"]), "parameters": len(g["parameters"]),
            "parameter_count": sum(_numel(p["shape"]) for p in g["parameters"] if p["kind"] == "parameter"),
            "parameter_count_note": "floating-point initialisers in the exported graph, folded constants included; "
                                    "the weight inventory is the reference for trained parameters",
            "modules": len(g["modules"]),
            "op_types": dict(Counter(n["op_type"] for n in g["nodes"]).most_common(15)),
            "provenance": dict(prov), "nodes_with_source": with_src,
            "source_coverage": round(with_src / max(1, len(g["nodes"])), 4),
            "runtime_shapes": (ir.get("verification") or {}).get("runtime_shapes")}


def _numel(shape: list[int]) -> int:
    n = 1
    for d in shape:
        n *= int(d)
    return n


def verify_runtime_shapes(onnx_path: Path, ir: dict, feed: dict, *, chunk: int = 60) -> dict:
    """Run the ONNX model exposing intermediate tensors in chunks; compare observed shapes with static ones."""
    import onnx
    import onnxruntime as ort

    base = onnx.load(onnx_path)
    by_name = {t["name"]: t for t in ir["graph"]["tensors"]}
    names = [t["name"] for t in ir["graph"]["tensors"] if t["kind"] == "intermediate"]
    outputs = [o.name for o in base.graph.output]
    observed: dict[str, list[int]] = {}
    for i in range(0, len(names), chunk):
        part = names[i:i + chunk]
        m = onnx.ModelProto()
        m.CopyFrom(base)
        for nm in part:
            m.graph.output.append(onnx.helper.make_empty_tensor_value_info(nm))
        sess = ort.InferenceSession(m.SerializeToString(), providers=["CPUExecutionProvider"])
        got = sess.run(part, feed)
        observed.update({nm: list(v.shape) for nm, v in zip(part, got)})
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    observed.update({nm: list(v.shape) for nm, v in zip(outputs, sess.run(outputs, feed))})
    observed.update({k: list(v.shape) for k, v in feed.items()})
    verified = mismatched = 0
    mismatches = []
    for nm, shape in observed.items():
        t = by_name.get(nm)
        if t is None:
            continue
        t["runtime_shape"] = shape
        if t["shape"] == shape:
            t["provenance"] = "runtime_verified"
            verified += 1
        else:
            t["provenance"] = "exported"  # static shape unknown or different: keep the observed one alongside
            mismatched += 1
            if len(mismatches) < 20:
                mismatches.append({"tensor": nm, "static": t["shape"], "runtime": shape})
    res = {"checked": len(observed), "verified": verified, "differs_or_unknown_statically": mismatched,
           "examples": mismatches, "input_shapes": {k: list(v.shape) for k, v in feed.items()}}
    ir["verification"]["runtime_shapes"] = res
    ir["summary"] = summarize(ir)
    return res


def rebuild(model_id: str) -> dict:
    """Rebuild a model's IR from its stored ONNX export and manifest (no re-export), with runtime shape checks."""
    import json

    import torch

    from ris.common.io import atomic_write_json
    from ris.common.paths import data_dir
    from ris.modelarch.specs import SPECS

    data = data_dir()
    reg_path = data / "models" / "registry.json"
    reg = json.loads(reg_path.read_text())
    entry = reg["models"][model_id]
    manifest = json.loads((data / entry["manifest"]).read_text())
    onnx_path = data / "models" / "exports" / model_id / f"{model_id}.onnx"
    ir = build_ir_from_onnx(onnx_path, model_id=model_id, manifest=manifest, data=data)
    example = torch.randn(*SPECS[model_id]["input_shape"], generator=torch.Generator().manual_seed(0))
    verify_runtime_shapes(onnx_path, ir, {"pixel_values": example.numpy()})
    atomic_write_json(data / entry["ir"], ir)
    entry["ir_summary"] = ir["summary"]
    atomic_write_json(reg_path, reg)
    return ir["summary"]


if __name__ == "__main__":
    import sys

    for mid in sys.argv[1:]:
        s = rebuild(mid)
        print(mid, {k: s[k] for k in ("nodes", "parameter_count", "source_coverage", "runtime_shapes")
                    if k != "runtime_shapes"}, "runtime", s["runtime_shapes"]["verified"], "/", s["runtime_shapes"]["checked"])
