"""N03 adapters and N05 IR on a tiny toy detector (no downloads, a few seconds on CPU)."""
import argparse
import json
import types
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("onnx")
pytest.importorskip("onnxruntime")
pytest.importorskip("onnxscript")

from ris.modelarch import adapters as A  # noqa: E402
from ris.modelarch.ir import _module_path, build_ir_from_onnx, verify_runtime_shapes  # noqa: E402
from ris.modelarch.wrapper import RISExportWrapper  # noqa: E402


class ToyDetector(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.backbone = torch.nn.Sequential(torch.nn.Conv2d(3, 8, 3, stride=2, padding=1), torch.nn.ReLU())
        self.class_head = torch.nn.Linear(8, 5)
        self.box_head = torch.nn.Linear(8, 4)

    def forward(self, pixel_values):
        f = self.backbone(pixel_values).flatten(2).transpose(1, 2)  # (B, HW, 8) tokens
        return types.SimpleNamespace(logits=self.class_head(f), pred_boxes=self.box_head(f).sigmoid())


@pytest.fixture()
def ctx(tmp_path):
    torch.manual_seed(0)
    model = ToyDetector().eval()
    wrapper = RISExportWrapper(model).eval()
    example = torch.randn(1, 3, 16, 16)
    with torch.no_grad():
        ref = wrapper(example)
    out = tmp_path / "models" / "exports" / "toy"
    out.mkdir(parents=True)
    return types.SimpleNamespace(model_id="toy", spec={"outputs": ["logits", "pred_boxes"], "input_shape": [1, 3, 16, 16]},
                                 out_dir=out, data_dir=tmp_path, ris_root=Path.cwd(), model=model, wrapper=wrapper,
                                 example=example, reference=ref, onnx_path=None, official_checkpoint=None,
                                 weights_file=lambda name: None)


def test_graph_exporters_produce_artifacts_with_parity_and_no_local_paths(ctx):
    onnx_res = A.OnnxAdapter().run(ctx)
    assert onnx_res.outcome == A.Outcome.OK and onnx_res.parity["passed"], onnx_res.reason
    assert onnx_res.details["checker"].startswith("onnx.checker") and ctx.onnx_path.exists()
    assert b"/Users/" not in ctx.onnx_path.read_bytes() and b"/home/" not in ctx.onnx_path.read_bytes()
    for adapter in (A.TorchExportAdapter(), A.TorchScriptAdapter()):
        r = adapter.run(ctx)
        assert r.outcome == A.Outcome.OK and r.parity["passed"], (adapter.name, r.reason)
        assert len(r.files[0]["sha256"]) == 64 and r.files[0]["path"].startswith("models/exports/toy/")
    fx = A.TorchFxAdapter().run(ctx)  # transformers FX rejects the toy, plain torch.fx traces it
    assert fx.outcome == A.Outcome.OK and fx.config["tracer"] == "torch.fx.symbolic_trace"


def test_unavailable_backends_explain_themselves(monkeypatch):
    real = A.importlib.util.find_spec
    monkeypatch.setattr(A.importlib.util, "find_spec", lambda n: None if n in ("tensorflow", "openvino") else real(n))
    for adapter in (A.TensorFlowAdapter(), A.OpenVinoAdapter()):
        r = adapter.run(types.SimpleNamespace(onnx_path=None))
        assert r.outcome == A.Outcome.UNAVAILABLE and "not installed" in r.reason and not r.files


def test_safetensors_header_is_read_without_loading_tensors(tmp_path):
    from safetensors.torch import save_file

    p = tmp_path / "model.safetensors"
    save_file({"backbone.0.weight": torch.zeros(8, 3, 3, 3), "class_head.bias": torch.zeros(5)}, p)
    inv = A.safetensors_header(p)
    assert inv == {"backbone.0.weight": {"dtype": "F32", "shape": [8, 3, 3, 3]}, "class_head.bias": {"dtype": "F32", "shape": [5]}}
    assert A.summarize_inventory(inv)["parameters"] == 8 * 27 + 5


class Evil:
    def __reduce__(self):
        return (print, ("PWNED-by-pickle",))


def test_checkpoint_adapter_loads_weights_and_refuses_code(tmp_path, capsys):
    good = tmp_path / "good.pth"
    torch.save({"model": {"w": torch.ones(2, 2)}, "args": argparse.Namespace(lr=1e-4)}, good)
    ctx = types.SimpleNamespace(official_checkpoint=good, data_dir=tmp_path)
    r = A.CheckpointAdapter().run(ctx)
    assert r.outcome == A.Outcome.OK and r.details["tensors"] == 1 and r.config["torch.load"] == "weights_only=True"
    evil = tmp_path / "evil.pth"
    torch.save({"model": {"w": torch.ones(1)}, "x": Evil()}, evil)
    with pytest.raises(Exception):
        A.CheckpointAdapter().run(types.SimpleNamespace(official_checkpoint=evil, data_dir=tmp_path))
    assert "PWNED" not in capsys.readouterr().out


def test_trace_paths_become_package_relative(tmp_path):
    import transformers

    site = Path(transformers.__file__).parent
    trace = (f'File "{site}/models/detr/modeling_detr.py", line 515, in forward\n'
             f'File "{Path.cwd()}/src/ris/modelarch/wrapper.py", line 15, in forward\n'
             'File "/Users/someone/secret/project/run.py", line 3, in main')
    out = A.sanitize_trace(trace, Path.cwd())
    assert f"transformers@{transformers.__version__}:models/detr/modeling_detr.py" in out
    assert "ris:src/ris/modelarch/wrapper.py" in out and "external:run.py" in out
    assert "/Users/" not in out and str(Path.home()) not in out
    assert A.parse_frames(out)[0] == {"file": f"transformers@{transformers.__version__}:models/detr/modeling_detr.py",
                                      "line": 515, "symbol": "forward"}


def test_ir_attributes_operators_to_modules_and_verifies_shapes(ctx):
    assert A.OnnxAdapter().run(ctx).outcome == A.Outcome.OK
    manifest = {"label": "toy", "arxiv_id": "0000.00000", "init": "random_init", "results": [], "versions": A.versions()}
    ir = build_ir_from_onnx(ctx.onnx_path, model_id="toy", manifest=manifest, data=ctx.data_dir)
    mods = {m["path"]: m for m in ir["graph"]["modules"]}
    assert mods["backbone.0"]["class"] == "torch.nn.modules.conv.Conv2d" and mods["backbone.0"]["ops"] >= 1
    assert {"class_head", "box_head"} <= set(mods)
    conv = next(n for n in ir["graph"]["nodes"] if n["op_type"] == "Conv")
    assert conv["module_path"] == "backbone.0" and conv["aten_op"].startswith("torch.ops.aten.conv")
    assert sum(p["parameters"] for p in ir["graph"]["modules"] if p["path"] in ("backbone", "class_head", "box_head")) \
        == ir["summary"]["parameter_count"]
    assert "/Users/" not in json.dumps(ir)
    rs = verify_runtime_shapes(ctx.onnx_path, ir, {"pixel_values": ctx.example.numpy()})
    assert rs["checked"] > 0 and rs["verified"] == rs["checked"]
    assert ir["summary"]["provenance"].get("runtime_verified", 0) == rs["verified"]


def test_module_path_drops_the_wrapper_level():
    assert _module_path("model.model.backbone") == "model.backbone"
    assert _module_path("model") == "" and _module_path("") == ""
