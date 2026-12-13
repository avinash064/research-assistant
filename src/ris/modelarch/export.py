"""N03 orchestration: fetch pinned artifacts, verify identity, run every adapter, write manifest and registry.

Run: python -m ris.modelarch.export [model_id ...] [--random-init]

* Identity: Hugging Face files are fetched at the discovery revision and their sha256 must equal the LFS hash
  recorded by discovery. An official checkpoint must match the sha256 prefix in its torch.hub file name.
* Existing official or author artifacts are opened first (weight inventories); graph exports come second.
* ``sandboxed`` specs (DINO, RF-DETR) run the paper repository's own code at the discovery commit inside the
  qualified sandbox; see ``ris.modelarch.sandboxed``.
* ``--random-init`` builds the graph from the configuration with seeded random weights when pretrained weights
  are unavailable. Every artifact and the registry entry are then labelled ``random_init``.
* Outputs live under ``$RIS_DATA_DIR/models`` (never committed). The registry is what RIS Studio serves.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from pathlib import Path

from ris.common.io import atomic_write_json, utc_now
from ris.common.paths import data_dir, repo_root
from ris.modelarch.adapters import ADAPTERS, Outcome, Result, file_record, sha256_file, versions
from ris.modelarch.parity import parity_ok
from ris.modelarch.specs import SPECS


class IdentityError(RuntimeError):
    pass


class LoadError(RuntimeError):
    pass


def discovery_record(root: Path) -> dict:
    return json.loads((root / "docs/qualification/model-artifacts-v1.json").read_text())


def find_paper(disc: dict, arxiv_id: str) -> dict:
    return next(p for p in disc["papers"] if p["arxiv_id"] == arxiv_id)


def find_hf(paper: dict, repo: str) -> dict | None:
    return next((m for m in paper["huggingface"] if m["id"] == repo), None)


class ExportContext:
    def __init__(self, model_id: str, spec: dict, paper: dict, data: Path, ris_root: Path, *, init: str = "pretrained"):
        self.model_id, self.spec, self.paper, self.data_dir, self.ris_root, self.init = (
            model_id, spec, paper, data, ris_root, init)
        self.out_dir = data / "models" / "exports" / model_id
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.hf = find_hf(paper, spec["hf_repo"]) if spec.get("hf_repo") else None
        self.weights_dir = (data / "models" / "hf" / f"{spec['hf_repo'].replace('/', '__')}@{self.hf['revision'][:12]}"
                            if self.hf else None)
        self.official_checkpoint: Path | None = None
        self.onnx_path: Path | None = None
        self.inventory: dict | None = None
        self._model = self._wrapper = self._example = self._reference = None
        self.load_error: str | None = None

    def weights_file(self, name: str) -> Path | None:
        p = self.weights_dir / name if self.weights_dir else None
        return p if p and p.exists() else None

    # -------------------------------------------------------------------------------------- lazy model
    def _load(self) -> None:
        if self._model is not None or self.load_error:
            return
        try:
            import torch
            import transformers

            cls = getattr(transformers, self.spec.get("library_class") or "", None)
            if cls is None:
                raise LoadError(f"transformers {transformers.__version__} has no class "
                                f"{self.spec.get('library_class')!r} (model_type "
                                f"{(self.hf or {}).get('config', {}).get('model_type')!r})")
            overrides = self.spec.get("config_overrides", {})
            if self.init == "pretrained":
                model = cls.from_pretrained(self.weights_dir, **overrides)
            else:
                config = transformers.AutoConfig.from_pretrained(self.weights_dir, **overrides)
                torch.manual_seed(0)
                model = cls(config)
            model.eval()
            from ris.modelarch.wrapper import RISExportWrapper

            wrapper = RISExportWrapper(model).eval()
            example = torch.randn(*self.spec["input_shape"], generator=torch.Generator().manual_seed(0))
            with torch.no_grad():
                reference = wrapper(example)
            self._model, self._wrapper, self._example, self._reference = model, wrapper, example, reference
        except Exception as exc:  # noqa: BLE001 - recorded on every graph adapter
            self.load_error = f"{type(exc).__name__}: {str(exc)[:400]}"

    @property
    def model(self):
        self._load()
        if self.load_error:
            raise LoadError(self.load_error)
        return self._model

    @property
    def wrapper(self):
        self.model  # noqa: B018
        return self._wrapper

    @property
    def example(self):
        self.model  # noqa: B018
        return self._example

    @property
    def reference(self):
        self.model  # noqa: B018
        return self._reference


# ------------------------------------------------------------------------------------------- fetch with identity
def fetch_hf(ctx: ExportContext) -> list[dict]:
    from huggingface_hub import hf_hub_download

    names = {f["name"] for f in ctx.hf["files"]["weights"]}
    want = {f["name"]: f["sha256"] for f in ctx.hf["files"]["weights"] if f.get("sha256")}
    targets = ["config.json", "preprocessor_config.json"] + (["model.safetensors"] if "model.safetensors" in names
                                                                else [])
    got = []
    for name in targets:
        try:
            p = Path(hf_hub_download(ctx.spec["hf_repo"], name, revision=ctx.hf["revision"], local_dir=ctx.weights_dir))
        except Exception:  # noqa: BLE001 - optional files may be absent
            if name == "preprocessor_config.json":
                continue
            raise
        rec = {"name": name, "sha256": sha256_file(p), "size_bytes": p.stat().st_size}
        if name in want:
            rec["expected_sha256"] = want[name]
            if rec["sha256"] != want[name]:
                raise IdentityError(f"{ctx.spec['hf_repo']}@{ctx.hf['revision']}/{name}: sha256 {rec['sha256']} "
                                    f"!= discovery {want[name]}")
            rec["identity"] = "verified against discovery LFS sha256"
        got.append(rec)
    return got


def fetch_official_checkpoint(ctx: ExportContext) -> dict | None:
    want = ctx.spec.get("official_checkpoint")
    if not want:
        return None
    urls = ctx.paper["official_repository"].get("readme", {}).get("weights", [])
    url = next((u for u in urls if u.split("?")[0].endswith(want["url_endswith"])), None)
    if url is None:
        raise IdentityError(f"official README lists no checkpoint ending {want['url_endswith']}")
    dest = ctx.data_dir / "models" / "official" / want["url_endswith"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        import httpx

        from ris.sources.http import USER_AGENT

        part = dest.with_suffix(dest.suffix + ".part")
        h = hashlib.sha256()
        with httpx.stream("GET", url, follow_redirects=True, timeout=600, headers={"User-Agent": USER_AGENT}) as r:
            r.raise_for_status()
            with open(part, "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
                    h.update(chunk)
        if not h.hexdigest().startswith(want["sha256_prefix"]):
            part.unlink()
            raise IdentityError(f"{url}: sha256 {h.hexdigest()} lacks the file-name prefix {want['sha256_prefix']}")
        part.rename(dest)
    digest = sha256_file(dest)
    if not digest.startswith(want["sha256_prefix"]):
        raise IdentityError(f"stored checkpoint {dest.name} sha256 does not start with {want['sha256_prefix']}")
    ctx.official_checkpoint = dest
    return {"url": url, "name": dest.name, "sha256": digest, "size_bytes": dest.stat().st_size,
            "identity": f"sha256 starts with the torch.hub file-name prefix {want['sha256_prefix']}"}


# ------------------------------------------------------------------------------------------- orchestration
def _artifact(rec: dict, *, role: str, provenance: str, classification: str, origin: str, graph: bool,
              label: str, init: str) -> dict:
    return {"id": rec["sha256"][:16], "name": rec["name"], "path": rec["path"], "sha256": rec["sha256"],
            "size_bytes": rec["size_bytes"], "role": role, "provenance": provenance, "classification": classification,
            "origin": origin, "graph": graph, "label": label, "weights": init}


def export_model(model_id: str, *, init: str = "pretrained") -> dict:
    root, data = repo_root(), data_dir()
    spec = SPECS[model_id]
    paper = find_paper(discovery_record(root), spec["arxiv_id"])
    manifest: dict = {"model_id": model_id, "label": spec["label"], "arxiv_id": spec["arxiv_id"],
                      "generated_utc": utc_now(), "init": init, "versions": versions(), "results": [],
                      "official_repository": {k: paper["official_repository"].get(k)
                                              for k in ("canonical", "commit", "license_spdx", "url")}}
    if spec.get("blocked"):
        manifest.update(status="blocked", status_reason=spec["blocked"])
        return _finish(model_id, spec, paper, manifest, [], data)
    if spec.get("sandboxed") and init == "pretrained":
        from ris.modelarch.sandboxed import export_sandboxed

        return export_sandboxed(model_id, spec, paper, manifest, data, root)
    ctx = ExportContext(model_id, spec, paper, data, root, init=init)
    artifacts = []
    if ctx.hf:
        manifest["source"] = {"hf_repo": spec["hf_repo"], "revision": ctx.hf["revision"],
                              "classification": ctx.hf["classification"], "reason": ctx.hf["reason"],
                              "ported_by": ctx.hf.get("ported_by"), "license": ctx.hf.get("license"),
                              "files": fetch_hf(ctx)}
    try:
        manifest["official_checkpoint"] = fetch_official_checkpoint(ctx)
    except IdentityError as exc:
        manifest["official_checkpoint"] = {"error": str(exc)}
    t0 = time.monotonic()
    for adapter in ADAPTERS:
        ok, why = adapter.available()
        if not ok:
            res = Result(adapter.name, Outcome.UNAVAILABLE, reason=why)
        else:
            try:
                if adapter.graph and adapter.name not in ("tensorflow", "openvino"):
                    ctx._load()
                    res = (Result(adapter.name, Outcome.FAILED, reason=f"model could not be built: {ctx.load_error}")
                           if ctx.load_error else adapter.run(ctx))
                else:
                    res = adapter.run(ctx)
            except Exception as exc:  # noqa: BLE001 - one adapter failing never stops the others
                res = Result(adapter.name, Outcome.FAILED, reason=f"{type(exc).__name__}: {str(exc)[:400]}")
        manifest["results"].append(res.as_dict())
        print(f"  {adapter.name:18} {res.outcome.value:11} {res.reason[:110] if res.outcome != Outcome.OK else ''}"
              f"{'parity ' + str(res.parity['passed']) if res.parity else ''}")
    manifest["seconds"] = round(time.monotonic() - t0, 1)
    src_label = f"{spec.get('hf_repo')}@{(ctx.hf or {}).get('revision', '')[:8]}"
    for r in manifest["results"]:
        if r["outcome"] != "ok":
            continue
        for f in r["files"]:
            if r["adapter"] == "safetensors":
                artifacts.append(_artifact(f, role="weights", provenance=ctx.hf["classification"],
                                           classification=ctx.hf["classification"], origin=src_label, graph=False,
                                           label=f"{src_label} safetensors", init="pretrained"))
            elif r["adapter"] == "pytorch-checkpoint":
                artifacts.append(_artifact(f, role="weights", provenance="official", classification="official",
                                           origin=manifest["official_checkpoint"]["url"], graph=False,
                                           label="Official checkpoint (linked from the official README)",
                                           init="pretrained"))
            elif r["graph"] and r["format"] != "fx-text" and parity_ok(r):
                artifacts.append(_artifact(f, role="graph", provenance="exported",
                                           classification="exported_by_ris", graph=True, init=init,
                                           origin=f"{r['config'].get('exporter', r['adapter'])} from {src_label} with "
                                                  f"transformers {manifest['versions'].get('transformers')}",
                                           label=f"{r['format'].upper()} graph exported by RIS"
                                                 + (" (random weights)" if init == "random_init" else "")))
    graph_ok = [r for r in manifest["results"] if r["graph"] and r["outcome"] == "ok" and (r.get("parity") or {}).get("passed")]
    weights_ok = [r for r in manifest["results"] if not r["graph"] and r["outcome"] == "ok"]
    if graph_ok:
        manifest["status"], manifest["plan"] = "graph_exported", "A+B" if weights_ok else "B"
    elif weights_ok:
        manifest["status"], manifest["plan"] = "weights_only", "A"
        manifest["status_reason"] = ctx.load_error or "no graph exporter succeeded"
    else:
        manifest["status"], manifest["plan"] = "conceptual_only", "C"
        manifest["status_reason"] = ctx.load_error or "no artifact could be opened"
    return _finish(model_id, spec, paper, manifest, artifacts, data, ctx)


def _finish(model_id, spec, paper, manifest, artifacts, data: Path, ctx: ExportContext | None = None) -> dict:
    out_dir = data / "models" / "exports" / model_id
    out_dir.mkdir(parents=True, exist_ok=True)
    ir_rel, ir_summary = None, None
    onnx_res = next((r for r in manifest.get("results", []) if r.get("adapter") == "onnx"), {})
    if ctx is not None and ctx.onnx_path is not None and parity_ok(onnx_res):
        from ris.modelarch.ir import build_ir_from_onnx, verify_runtime_shapes

        ir = build_ir_from_onnx(ctx.onnx_path, model_id=model_id, manifest=manifest, data=data)
        rs = verify_runtime_shapes(ctx.onnx_path, ir, {"pixel_values": ctx.example.numpy()})
        print(f"  runtime shapes     {rs['verified']}/{rs['checked']} tensors verified")
        ir_path = data / "models" / "ir" / f"{model_id}.json"
        atomic_write_json(ir_path, ir)
        ir_rel, ir_summary = str(ir_path.relative_to(data)), ir["summary"]
    manifest["artifacts"] = artifacts
    atomic_write_json(out_dir / "manifest.json", manifest)
    reg_path = data / "models" / "registry.json"
    reg = json.loads(reg_path.read_text()) if reg_path.exists() else {"schema_version": "ris.model-registry/1",
                                                                      "models": {}}
    prev = reg["models"].get(model_id, {})
    reg["models"][model_id] = {
        "arxiv_id": spec["arxiv_id"], "paper": paper["title"], "label": spec["label"],
        "plan": manifest.get("plan", "C"), "status": manifest["status"], "status_reason": manifest.get("status_reason"),
        "source": manifest.get("source", {}) and {k: manifest["source"].get(k) for k in
                                                  ("hf_repo", "revision", "classification", "ported_by", "license")},
        "official_repository": manifest["official_repository"], "init": manifest["init"],
        "artifacts": [{**a, "netron_ok": next((p.get("netron_ok") for p in prev.get("artifacts", [])
                                               if p.get("sha256") == a["sha256"]), None)} for a in artifacts],
        "ir": ir_rel, "ir_summary": ir_summary, "checks": prev.get("checks", {}),
        "manifest": str((out_dir / "manifest.json").relative_to(data)), "updated_utc": utc_now(),
    }
    reg["generated_utc"] = utc_now()
    atomic_write_json(reg_path, reg)
    return manifest


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    init = "random_init" if "--random-init" in argv else "pretrained"
    ids = [a for a in argv if not a.startswith("--")] or list(SPECS)
    rc = 0
    for mid in ids:
        print(f"== {mid}")
        try:
            m = export_model(mid, init=init)
            print(f"   status={m['status']} plan={m.get('plan')} {m.get('status_reason') or ''}"[:300])
        except (IdentityError, LoadError) as exc:
            print(f"   FAILED: {exc}")
            rc = 1
    sys.exit(rc)


if __name__ == "__main__":
    main()
