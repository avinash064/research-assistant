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


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _method_names(title: str) -> set[str]:
    """Short names a model of this paper would carry: the part of the title before a colon (e.g. "SAM 2",
    "Deformable DETR"), its words, and acronyms in capitals."""
    head = title.split(":")[0] if ":" in title else ""
    names = {_norm(head)} if 2 < len(_norm(head)) <= 24 else set()
    names |= {_norm(w) for w in re.findall(r"\b[A-Z][A-Za-z0-9]*[A-Z0-9][A-Za-z0-9-]*\b", title)}
    return {n for n in names if len(n) >= 3}


def is_the_papers_model(repo: str, model_type: str | None, title: str, code_owners: set[str]) -> str | None:
    """Why a tagged model may be taken as the paper's own (None: it only cites the paper). Hugging Face tags a
    model with every arXiv ID its card mentions, so a tag alone is not enough."""
    owner, name = repo.split("/", 1)
    if owner.lower() in code_owners:
        return f"published by {owner}, who also publishes the paper's code"
    hay = _norm(name) + " " + _norm(model_type or "")
    hit = next((n for n in _method_names(title) if n in hay), None)
    return f"its name matches the method ({hit})" if hit else None


def for_paper(arxiv_id: str, *, max_models: int = 3) -> dict:
    """Try the paper's most-downloaded tagged models until one graph is built; record every outcome."""
    from ris.modelarch.specs import SPECS

    idx = index()
    outcomes = []
    built = None
    if any(s.get("arxiv_id") == arxiv_id for s in SPECS.values()):
        idx["papers"][arxiv_id] = {"graph": None, "tried": [], "qualified": "a qualified detector graph exists",
                                   "checked_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        atomic_write_json(root() / "index.json", idx)
        return idx["papers"][arxiv_id]
    title, owners = "", set()
    try:
        from ris.scimem.db import connect

        row = connect().execute("SELECT title FROM papers WHERE paper_id=%s", (f"arxiv:{arxiv_id}",)).fetchone()
        title = row["title"] if row else ""
    except Exception:  # noqa: BLE001 - without the title only the owner rule applies
        pass
    disc = data_dir() / "online" / "repos" / f"{arxiv_id}.json"
    if disc.is_file():
        owners = {r["repository"].split("/")[0].lower() for r in json.loads(disc.read_text()).get("repositories", [])
                  if r.get("status") in ("official", "listed")}
    for m in tagged_models(arxiv_id):
        if len(outcomes) >= max_models:
            break
        why = is_the_papers_model(m["id"], None, title, owners)
        if why is None:
            outcomes.append({"repo": m["id"], "status": "skipped",
                             "reason": "tagged with the paper but not its model: the name does not match the method "
                                       "and the publisher is not the authors"})
            continue
        if m["library"] not in (None, "transformers"):
            outcomes.append({"repo": m["id"], "status": "skipped", "reason": f"{m['library']} model, not transformers"})
            continue
        try:
            rec = build(m["id"], arxiv_id)
        except Exception as exc:  # noqa: BLE001 - recorded, the next model is tried
            rec = {"repo": m["id"], "status": "failed", "reason": f"{type(exc).__name__}: {str(exc)[:200]}"}
        outcomes.append({k: rec.get(k) for k in ("repo", "revision", "status", "reason", "architecture")})
        if rec["status"] == "built":
            rec["why_this_model"] = why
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


def _load_trained(model, repo: str, revision: str, folder: Path) -> dict:
    """Download the trained weights to ``folder`` and load them into the model built from the configuration.
    safetensors is plain data; a pickled PyTorch file is read with weights_only=True (tensors only), never fully
    unpickled. Returns what matched."""
    import torch
    from huggingface_hub import HfApi, hf_hub_download

    names = {s.rfilename for s in HfApi().model_info(repo, revision=revision).siblings or []}
    if "model.safetensors" in names:
        from safetensors.torch import load_file

        f = Path(hf_hub_download(repo, "model.safetensors", revision=revision, local_dir=folder))
        state = load_file(str(f))
    elif "pytorch_model.bin" in names:
        f = Path(hf_hub_download(repo, "pytorch_model.bin", revision=revision, local_dir=folder))
        state = torch.load(str(f), map_location="cpu", weights_only=True)
    else:
        raise FileNotFoundError("no single-file weights (model.safetensors or pytorch_model.bin)")
    target = model.state_dict()
    usable = {k: v for k, v in state.items() if k in target and tuple(v.shape) == tuple(target[k].shape)}
    model.load_state_dict(usable, strict=False)
    return {"file": f.name, "bytes": f.stat().st_size, "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
            "loaded": len(usable), "model_weights": len(target),
            "missing": sorted(k for k in target if k not in usable)[:20],
            "missing_count": sum(1 for k in target if k not in usable),
            "unused_count": sum(1 for k in state if k not in usable)}


def render_trained(graph_id: str, base: str) -> dict:
    """For a built graph: download the trained weights, load them, export ONNX with them, open it in Netron (served
    by the Studio at ``base``), save Netron's drawing (SVG, plus a PNG of the first screen), then delete the weights
    and that ONNX. Only the drawings and this record remain."""
    import shutil

    import torch
    import transformers as tf
    from huggingface_hub import hf_hub_download

    from ris.modelarch.netron_render import chrome, netron_url, render_live

    idx = index()
    g = idx["graphs"][graph_id]
    folder = root() / f"{g['repo'].replace('/', '__')}@{g['revision'][:12]}"
    work = root() / "_trained" / graph_id
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    rec = {"started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "transformers": tf.__version__}
    tmp_id = None
    try:
        cfg = json.loads(Path(hf_hub_download(g["repo"], "config.json", revision=g["revision"])).read_text())
        torch.manual_seed(0)
        with torch.no_grad():
            model, wrapped, args, ins, outs, _ = builder_for(cfg)(cfg)
            rec["weights"] = _load_trained(model, g["repo"], g["revision"], work / "download")
            if rec["weights"]["missing_count"]:
                raise ValueError(f"{rec['weights']['missing_count']} model weights not in the checkpoint: "
                                 f"{rec['weights']['missing'][:5]}")
            onnx_path = work / g["name"]
            big = sum(p.numel() for p in model.parameters()) * 4 > 1.8e9
            torch.onnx.export(wrapped, args, str(onnx_path), opset_version=OPSET, dynamo=False, input_names=ins,
                              output_names=outs, external_data=big)
        import onnx

        onnx.checker.check_model(str(onnx_path), full_check=False)
        rec["onnx"] = {"bytes": sum(f.stat().st_size for f in work.glob(g["name"] + "*")) +
                       sum(f.stat().st_size for f in work.glob("*.data")),
                       "sha256": hashlib.sha256(onnx_path.read_bytes()).hexdigest(),
                       "nodes": len(onnx.load(str(onnx_path), load_external_data=False).graph.node),
                       "external_weights": big}
        tmp_id = "t" + rec["onnx"]["sha256"][:15]
        idx["graphs"][tmp_id] = {"id": tmp_id, "name": g["name"], "path": str(onnx_path.relative_to(data_dir())),
                                 "repo": g["repo"], "temporary": True}
        atomic_write_json(root() / "index.json", idx)
        svg, png = folder / "graph-trained.svg", folder / "graph-trained-first-screen.png"
        state = render_live(chrome(), netron_url(base, {"id": tmp_id, "name": g["name"]}), png=png, svg=svg,
                            timeout_s=1800)
        if not state.get("svg"):
            raise RuntimeError(f"Netron did not finish drawing the graph: {state}")
        rec["netron"] = {"nodes_drawn": state.get("nodes"), "seconds": state.get("seconds")}
        rec["svg"] = {"name": svg.name, "path": str(svg.relative_to(data_dir())), "bytes": svg.stat().st_size,
                      "sha256": hashlib.sha256(svg.read_bytes()).hexdigest(), "id": "s" + graph_id[:15]}
        rec["png"] = {"name": png.name, "path": str(png.relative_to(data_dir())), "bytes": png.stat().st_size,
                      "sha256": hashlib.sha256(png.read_bytes()).hexdigest(), "id": "p" + graph_id[:15],
                      "note": "the first screen of the drawing only; the SVG holds the whole graph"}
        rec["status"] = "rendered"
    except Exception as exc:  # noqa: BLE001 - recorded; the clean-up below still runs
        rec["status"], rec["error"] = "failed", f"{type(exc).__name__}: {str(exc)[:300]}"
    finally:
        shutil.rmtree(work, ignore_errors=True)   # the trained weights and the ONNX that holds them
        rec["deleted"] = {"weights_and_onnx": not work.exists()}
        idx = index()
        if tmp_id:
            idx["graphs"].pop(tmp_id, None)
        idx["graphs"][graph_id]["trained_render"] = rec | {
            "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        atomic_write_json(root() / "index.json", idx)
    return rec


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
    elif sys.argv[1:2] == ["--render-trained"]:  # --render-trained BASE [graph ids]
        ids = sys.argv[3:] or list(index()["graphs"])
        for gid in ids:
            print(gid, json.dumps(render_trained(gid, sys.argv[2]), indent=1))
    else:
        for a in sys.argv[1:]:
            print(a, json.dumps(for_paper(a), indent=1))
