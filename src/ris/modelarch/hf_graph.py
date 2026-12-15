"""Model graphs from Hugging Face model repositories, for papers outside the qualified detector set.

For a paper, the models Hugging Face tags with its arXiv ID are considered in order of downloads. A graph is built
only when all of these hold, and the reason is recorded when one does not:

* the repository's ``config.json`` names an architecture built into the installed transformers package (vetted,
  pinned library code). A repository that needs its own code (``auto_map`` or the ``custom_code`` tag, i.e.
  ``trust_remote_code``) is never run;
* RIS knows how to give the architecture inputs (``BUILDERS``: SAM 2 image model, causal language models, image
  classifiers);
* the parameter count fits this Mac (``MAX_PARAMS``).

Only ``config.json`` is downloaded, at the repository's pinned commit. The model is built from that configuration
with random weights, traced once on example inputs and exported to ONNX without the weights' values (each weight
keeps its name, type and shape), so the graph shows the trained model's operators and tensor
shapes but none of its learned values. Every record says so. The graph is checked with onnx's structural checker
before the weights are dropped, and in the self-hosted Netron afterwards.

Run: python -m ris.modelarch.hf_graph 2408.00714 [more arXiv IDs]
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

import httpx

from ris.common.io import atomic_write_json
from ris.common.paths import data_dir

MAX_PARAMS = 2_000_000_000
OPSET = 17
HUB = "https://huggingface.co/api/models"


def root() -> Path:
    return data_dir() / "models" / "hf-graphs"


def index() -> dict:
    p = root() / "index.json"
    return json.loads(p.read_text()) if p.is_file() else {"graphs": {}, "papers": {}}


def tagged_models(arxiv_id: str, limit: int = 8, client: httpx.Client | None = None) -> list[dict]:
    http = client or httpx.Client(timeout=30.0)
    r = http.get(HUB, params={"filter": f"arxiv:{arxiv_id}", "sort": "downloads", "direction": "-1", "limit": limit})
    r.raise_for_status()
    return [{"id": m["id"], "library": m.get("library_name"), "pipeline": m.get("pipeline_tag"),
             "tags": m.get("tags", []), "downloads": m.get("downloads")} for m in r.json()]


# ----------------------------------------------------------------------------------------------- builders
def _sam2(cfg: dict):
    import torch
    import transformers as tf

    sub = {k: cfg[k] for k in ("vision_config", "prompt_encoder_config", "mask_decoder_config") if k in cfg}
    model = tf.Sam2Model(tf.Sam2Config(**sub)).eval()

    class Wrap(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, pixel_values, input_points, input_labels):
            o = self.m(pixel_values=pixel_values, input_points=input_points, input_labels=input_labels)
            return o.pred_masks, o.iou_scores

    side = 1024
    args = (torch.randn(1, 3, side, side), torch.tensor([[[[side / 2, side / 2]]]]), torch.tensor([[[1]]]))
    note = ("SAM 2 image model built from this repository's vision, prompt-encoder and mask-decoder configuration; "
            "the video model's memory attention and memory encoder are not part of this graph.")
    return model, Wrap(model), args, ["pixel_values", "input_points", "input_labels"], ["pred_masks", "iou_scores"], note


def _causal_lm(cfg: dict):
    import torch
    import transformers as tf

    conf = tf.AutoConfig.for_model(**{k: v for k, v in cfg.items() if k != "transformers_version"})
    conf.use_cache = False
    conf._attn_implementation = "eager"
    model = getattr(tf, cfg["architectures"][0])(conf).eval()

    class Wrap(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, input_ids):
            # The causal mask the model builds itself for one unpadded sequence, passed ready-made: transformers'
            # mask builder cannot be traced by the ONNX exporter. The attention it produces is the same.
            n = input_ids.shape[1]
            mask = torch.full((n, n), float("-inf")).triu(1)[None, None]
            return self.m(input_ids=input_ids, attention_mask=mask).logits

    return model, Wrap(model), (torch.ones(1, 16, dtype=torch.long),), ["input_ids"], ["logits"], \
        ("Causal language model: the full decoder for a 16-token example input, standard attention with a causal "
         "mask (no generation loop or KV cache).")


def _image_classifier(cfg: dict):
    import torch
    import transformers as tf

    conf = tf.AutoConfig.for_model(**{k: v for k, v in cfg.items() if k != "transformers_version"})
    model = getattr(tf, cfg["architectures"][0])(conf).eval()
    side = conf.image_size if isinstance(getattr(conf, "image_size", None), int) else 224

    class Wrap(torch.nn.Module):
        def __init__(self, m):
            super().__init__()
            self.m = m

        def forward(self, pixel_values):
            return self.m(pixel_values=pixel_values).logits

    return model, Wrap(model), (torch.randn(1, getattr(conf, "num_channels", 3), side, side),), ["pixel_values"], \
        ["logits"], f"Image classifier for one {side}x{side} image."


def builder_for(cfg: dict):
    arch = (cfg.get("architectures") or [""])[0]
    if cfg.get("model_type") in ("sam2", "sam2_video"):
        return _sam2
    if arch.endswith("ForCausalLM"):
        return _causal_lm
    if arch.endswith("ForImageClassification"):
        return _image_classifier
    return None


# ----------------------------------------------------------------------------------------------- one model
def _weights_as_shapes(path: Path, inputs: list[str]) -> tuple[int, int]:
    """The export left the weights out (export_params=False), so they appear as extra graph inputs. Turn each into a
    weight with its name, type and shape but no values (what Netron shows), and drop any values that remain."""
    import onnx

    g = onnx.load(str(path), load_external_data=False)
    keep, weights = [], []
    for vi in g.graph.input:
        if vi.name in inputs:
            keep.append(vi)
            continue
        tt = vi.type.tensor_type
        w = onnx.TensorProto(name=vi.name, data_type=tt.elem_type)
        w.dims.extend(d.dim_value for d in tt.shape.dim)
        weights.append(w)
    del g.graph.input[:]
    g.graph.input.extend(keep)
    for t in g.graph.initializer:
        for f in ("raw_data", "float_data", "int32_data", "int64_data", "double_data"):
            t.ClearField(f)
    g.graph.initializer.extend(weights)
    onnx.save(g, str(path))
    return len(g.graph.node), len(weights)


def build(repo: str, arxiv_id: str, *, client: httpx.Client | None = None) -> dict:
    """Build one repository's graph, or return why not. Never runs the repository's own code."""
    import torch
    import transformers as tf
    from huggingface_hub import HfApi, hf_hub_download

    info = HfApi().model_info(repo)
    rec = {"repo": repo, "revision": info.sha, "arxiv_id": arxiv_id, "license": (info.card_data or {}).get("license")
           if info.card_data else None, "transformers": tf.__version__, "torch": torch.__version__}
    if "custom_code" in (info.tags or []):
        return {**rec, "status": "skipped", "reason": "needs the repository's own code (trust_remote_code); not run"}
    try:
        cfg = json.loads(Path(hf_hub_download(repo, "config.json", revision=info.sha)).read_text())
    except Exception:  # noqa: BLE001 - no config: adapters, other libraries
        names = {s.rfilename for s in (info.siblings or [])}
        why = "adapter weights only (no config.json)" if "adapter_config.json" in names else "no config.json"
        return {**rec, "status": "skipped", "reason": why}
    rec |= {"model_type": cfg.get("model_type"), "architecture": (cfg.get("architectures") or [None])[0]}
    if "auto_map" in cfg:
        return {**rec, "status": "skipped", "reason": "needs the repository's own code (auto_map); not run"}
    if cfg.get("model_type") not in tf.CONFIG_MAPPING:
        return {**rec, "status": "skipped", "reason": f"architecture not built into transformers {tf.__version__}"}
    make = builder_for(cfg)
    if make is None:
        return {**rec, "status": "skipped", "reason": f"no input recipe for {rec['architecture']} yet"}
    torch.manual_seed(0)
    t0 = time.monotonic()
    with torch.no_grad():
        model, wrapped, args, ins, outs, note = make(cfg)
        params = sum(p.numel() for p in model.parameters())
        if params > MAX_PARAMS:
            return {**rec, "status": "skipped", "reason": f"{params / 1e9:.1f}B parameters: too large to trace here"}
        folder = root() / f"{repo.replace('/', '__')}@{info.sha[:12]}"
        folder.mkdir(parents=True, exist_ok=True)
        name = re.sub(r"[^\w.-]", "_", repo.split("/")[1]) + ".onnx"
        tmp = folder / (name + ".tmp")
        torch.onnx.export(wrapped, args, str(tmp), opset_version=OPSET, dynamo=False, input_names=ins,
                          output_names=outs, export_params=False, keep_initializers_as_inputs=True)
    import onnx

    onnx.checker.check_model(str(tmp), full_check=False)
    nodes, dropped = _weights_as_shapes(tmp, ins)
    for extra in folder.glob("*.data"):
        extra.unlink()
    tmp.replace(folder / name)
    data = (folder / name).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    return {**rec, "status": "built", "id": sha[:16], "name": name, "path": str((folder / name).relative_to(data_dir())),
            "sha256": sha, "size_bytes": len(data), "nodes": nodes, "parameters": params,
            "weights_without_values": dropped, "inputs": ins, "outputs": outs, "note": note,
            "label": f"{repo}@{info.sha[:8]}: graph built from config.json with random weights by transformers "
                     f"{tf.__version__} (library code, not the repository's code); the trained weights are not "
                     "included", "seconds": round(time.monotonic() - t0, 1),
            "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def netron_check(graph: dict, base: str) -> dict:
    """Open the graph in the self-hosted Netron (Studio) with headless Chrome and count the drawn nodes."""
    from ris.modelarch.netron_render import chrome, inspect, netron_url

    browser = chrome()
    if not browser:
        return {"ok": None, "reason": "no Chrome for the check"}
    r = inspect(browser, netron_url(base, graph))
    return {"ok": r["graph_nodes"] > 0 and not r["error"], **r,
            "checked_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def for_paper(arxiv_id: str, *, max_models: int = 3) -> dict:
    """Try the paper's most-downloaded tagged models until one graph is built; record every outcome."""
    idx = index()
    outcomes = []
    built = None
    for m in tagged_models(arxiv_id):
        if len(outcomes) >= max_models:
            break
        if m["library"] not in (None, "transformers"):
            outcomes.append({"repo": m["id"], "status": "skipped", "reason": f"{m['library']} model, not transformers"})
            continue
        try:
            rec = build(m["id"], arxiv_id)
        except Exception as exc:  # noqa: BLE001 - recorded, the next model is tried
            rec = {"repo": m["id"], "status": "failed", "reason": f"{type(exc).__name__}: {str(exc)[:200]}"}
        outcomes.append({k: rec.get(k) for k in ("repo", "revision", "status", "reason", "architecture")})
        if rec["status"] == "built":
            idx["graphs"][rec["id"]] = rec
            built = rec
            break
    idx["papers"][arxiv_id] = {"graph": built and built["id"], "tried": outcomes,
                               "checked_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    root().mkdir(parents=True, exist_ok=True)
    atomic_write_json(root() / "index.json", idx)
    return idx["papers"][arxiv_id]


def for_arxiv(arxiv_id: str) -> dict | None:
    """The built graph for a paper, if any (no network)."""
    idx = index()
    gid = (idx["papers"].get(arxiv_id) or {}).get("graph")
    return idx["graphs"].get(gid) if gid else None


def check_all(base: str) -> dict:
    """Open every built graph in Netron (served by the Studio at ``base``) and record the outcome in the index."""
    idx = index()
    for g in idx["graphs"].values():
        g["netron"] = netron_check(g, base)
    atomic_write_json(root() / "index.json", idx)
    return {g["repo"]: g["netron"] for g in idx["graphs"].values()}


if __name__ == "__main__":
    import sys

    if sys.argv[1:2] == ["--check"]:
        print(json.dumps(check_all(sys.argv[2]), indent=1))
    else:
        for a in sys.argv[1:]:
            print(a, json.dumps(for_paper(a), indent=1))
