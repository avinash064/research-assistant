"""Plan L adapter (L03, L04): loopback only, health first, streamed telemetry, JSON validity. No real engine."""
from __future__ import annotations

import json

import httpx
import pytest

from ris.blog import post as P
from ris.llm.local import LocalOpenAI, LocalUnavailable

SCHEMA = P._obj({"answer": {"type": "STRING"}, "sources": P._arr({"type": "STRING"})}, ["answer", "sources"])


def fake(reply: str, *, healthy: bool = True):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "m"}]}) if healthy else httpx.Response(503)
        seen.append(json.loads(req.content))
        chunks = [{"choices": [{"delta": {"content": reply[i:i + 7]}}]} for i in range(0, len(reply), 7)]
        chunks.append({"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 40, "completion_tokens": 12}})
        body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        return httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_engines_stay_on_loopback():
    with pytest.raises(ValueError):
        LocalOpenAI("m", base_url="http://192.168.1.5:8090")


def test_streamed_generation_reports_telemetry_and_valid_json():
    client, seen = fake('{"answer": "a shortcut", "sources": ["2"]}')
    p = LocalOpenAI("m", client=client, extra_body={"chat_template_kwargs": {"enable_thinking": False}})
    g = p.generate("sys", "user", schema=SCHEMA, max_output_tokens=50)
    assert g.json_valid and g.finish_reason == "STOP" and json.loads(g.text)["answer"] == "a shortcut"
    assert (g.input_tokens, g.output_tokens) == (40, 12) and g.ttft_s is not None and g.seconds >= g.ttft_s
    body = seen[0]
    assert body["stream"] and body["stream_options"] == {"include_usage": True}
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and "answer, sources" in body["messages"][0]["content"]
    assert p.paid is False                                  # no budget reservation for local inference


def test_invalid_json_is_flagged_not_accepted():
    client, _ = fake("Sure! Here is the answer: a shortcut.")
    g = LocalOpenAI("m", client=client).generate("sys", "user", schema=SCHEMA, max_output_tokens=50)
    assert g.json_valid is False and g.finish_reason == "INVALID_JSON"


def test_unhealthy_engine_is_refused_before_any_request():
    client, seen = fake("{}", healthy=False)
    with pytest.raises(LocalUnavailable):
        LocalOpenAI("m", client=client).generate("sys", "user", max_output_tokens=10)
    assert seen == []


def test_catalog_groups_unsloth_variants_and_judges_fit():
    from ris.llm import catalog

    files = [{"path": "M-27B-UD-IQ3_XXS.gguf", "size": 10}, {"path": "M-27B-Q8_0.gguf", "size": 30},
             {"path": "BF16/M-27B-BF16-00001-of-00002.gguf", "size": 25}, {"path": "BF16/M-27B-BF16-00002-of-00002.gguf", "size": 25},
             {"path": "mmproj-F16.gguf", "size": 1}, {"path": "dspark-M-Q8_0.gguf", "size": 1},
             {"path": "Old_Support/x.gguf", "size": 3}, {"path": "imatrix_unsloth.gguf_file", "size": 1}]
    v = catalog.gguf_variants(files)
    assert set(v) == {"UD-IQ3_XXS", "Q8_0", "BF16"} and v["BF16"]["bytes"] == 50 and len(v["BF16"]["files"]) == 2
    mach = {"memory_bytes": 32 * 2 ** 30, "disk_free_bytes": 40e9}
    known = [(16e9, 36), (11e9, 24)]  # Splash: the 16 GB variant for 36 GB Macs, the 11 GB one for 24 GB Macs
    assert catalog._fit(12e9, 10e9, mach, splash_min_gb=None, moe=False, known=known)["ok"]          # smaller than a 24 GB one
    big = catalog._fit(20e9, 18e9, mach, splash_min_gb=None, moe=False, known=known)
    assert not big["memory_ok"] and "36 GB" in big["memory_basis"]                                   # larger than a 36 GB one
    assert not catalog._fit(37e9, 10e9, mach, splash_min_gb=24, moe=False)["disk_ok"]                 # keeps 5 GB spare


def test_start_never_downloads_without_approval(monkeypatch):
    from ris.llm import catalog, engine

    entry = {"key": "splash:m", "name": "M", "repo": "unsloth/M-GGUF", "runtime": "splash", "revision": "abc",
             "draft": {"repo": None, "revision": None, "installed": True, "files": []},
             "variants": [{"id": "UD-IQ3_XXS", "kind": "quantized", "bytes": 10, "download_bytes": 10,
                           "installed": False, "suggested": True, "files": ["m.gguf"],
                           "fit": {"ok": True, "disk_ok": True, "memory_ok": True, "reasons": []}}]}
    monkeypatch.setattr(catalog, "find", lambda key, variant=None, refresh=False: (entry, entry["variants"][0]))
    monkeypatch.setattr(engine, "running", lambda: None)
    called = []
    monkeypatch.setattr(catalog, "download", lambda *a, **k: called.append(a))
    with pytest.raises(engine.NeedsDownload) as e:
        engine.start("splash:m")
    assert called == [] and e.value.options[0]["id"] == "UD-IQ3_XXS"


def test_download_is_refused_without_approval():
    from ris.llm import catalog

    with pytest.raises(PermissionError):
        catalog.download("splash:anything", "UD-IQ3_XXS", approved=False)


def test_plan_l_starts_an_installed_model_on_demand_and_never_downloads(monkeypatch, tmp_path):
    from ris.llm import engine

    monkeypatch.setattr(engine, "state_path", lambda: tmp_path / "engine.json")
    (tmp_path / "engine.json").write_text('{"model_key": "splash:big"}')   # last model: not downloaded
    running = {"on": False}
    monkeypatch.setattr(engine, "provider", lambda model_key=None: object() if running["on"] else None)
    calls = []

    def fake_start(key, variant=None, *, download=False, wait_s=0):
        calls.append((key, download))
        if key == "splash:big":
            raise engine.NeedsDownload.__new__(engine.NeedsDownload)
        running["on"] = True
        return {}
    monkeypatch.setattr(engine, "start", fake_start)
    monkeypatch.delenv("RIS_PLAN_L_MODEL", raising=False)
    assert engine.ensure_running() is True
    assert calls == [("splash:big", False), (engine.DEFAULT_MODEL, False)]     # skipped, then the installed default
    assert engine.ensure_running() is True and len(calls) == 2                 # already running: nothing started


def test_hf_config_graph_exports_structure_without_weight_values(tmp_path):
    import onnx
    import torch

    from ris.modelarch import hf_graph

    cfg = {"model_type": "gpt_neox", "architectures": ["GPTNeoXForCausalLM"], "vocab_size": 128, "hidden_size": 32,
           "num_hidden_layers": 2, "num_attention_heads": 4, "intermediate_size": 64}
    assert hf_graph.builder_for(cfg) is hf_graph._causal_lm
    assert hf_graph.builder_for({"model_type": "sam2_video", "architectures": ["Sam2VideoModel"]}) is hf_graph._sam2
    assert hf_graph.builder_for({"model_type": "x", "architectures": ["XForTokenClassification"]}) is None
    model, wrapped, args, ins, outs, _ = hf_graph._causal_lm(cfg)
    path = tmp_path / "g.onnx"
    with torch.no_grad():
        torch.onnx.export(wrapped, args, str(path), opset_version=hf_graph.OPSET, dynamo=False, input_names=ins,
                          output_names=outs, export_params=False, keep_initializers_as_inputs=True)
    nodes, weights = hf_graph._weights_as_shapes(path, ins)
    g = onnx.load(str(path))
    assert nodes > 50 and weights == len(list(model.parameters()))
    assert [i.name for i in g.graph.input] == ["input_ids"]                      # weights are not inputs
    assert all(not t.raw_data and list(t.dims) for t in g.graph.initializer)     # shapes kept, values dropped
    assert path.stat().st_size < 200_000


def test_blog_links_a_hugging_face_graph_with_its_limits():
    from ris.online.blog_v3 import _hf_graph_facts, _hf_graph_links

    rep = {"hf_graph": {"id": "ab" * 8, "name": "m.onnx", "repo": "org/m", "revision": "c" * 40,
                        "label": "built from config.json with random weights", "note": "image model only",
                        "nodes": 10, "parameters": 2e6, "inputs": ["pixel_values"]}}
    link = _hf_graph_links(rep)[0]
    assert "random weights" in link["label"] and link["path"].startswith("/arch/netron/index.html?url=")
    assert "%2Farch%2Fmodels%2Fabababababababab%2Fm.onnx" in link["path"]
    assert "weights shown as shapes only" in _hf_graph_facts(rep)["Size"] and _hf_graph_links({}) == []


def test_a_tagged_model_must_be_the_papers_own():
    from ris.modelarch.hf_graph import is_the_papers_model as own

    assert own("facebook/sam2.1-hiera-large", None, "SAM 2: Segment Anything in Images and Videos", set())
    assert own("tlc4418/pythia_1.4b_sft_policy", None, "Reward Model Ensembles Help Mitigate Overoptimization",
               {"tlc4418"})
    # Hugging Face tags every model whose card cites the paper: these only cite it
    assert own("OpenGVLab/pvt_v2_b0", None, "Deformable DETR: Deformable Transformers for End-to-End Object "
               "Detection", {"fundamentalvision"}) is None
    assert own("TahaDouaji/detr-doc-table-detection", None, "End-to-End Object Detection with Transformers",
               {"facebookresearch"}) is None


def test_removable_mlx_integrity(tmp_path, monkeypatch):
    from ris.llm import weights

    monkeypatch.setenv("RIS_DATA_DIR", str(tmp_path / "var"))
    monkeypatch.setattr(weights, "root", lambda: tmp_path / "external")
    repo, rev, names = "org/model", "c"*40, ["model.safetensors"]
    path = weights.target(repo, rev, names)
    path.mkdir(parents=True)
    file = path / names[0]
    file.write_bytes(b"good")
    assert weights.installed(repo, rev, names) is None
    weights.record(repo, rev, names, path)
    assert weights.installed(repo, rev, names, verify=True) == path
    file.write_bytes(b"oops")
    with pytest.raises(RuntimeError):
        weights.installed(repo, rev, names, verify=True)
    with pytest.raises(ValueError):
        weights.target(repo, rev, ["../model"])
    monkeypatch.setattr(weights, "root", lambda: None)
    assert weights.installed(repo, rev, names) is None
