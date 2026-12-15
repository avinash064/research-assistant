"""Architecture routes for every signed-in reader (TS02): Netron, exported graphs and Architecture IR, at /arch.

These are the parts of the Studio's architecture view a reader needs, separated from the Studio itself (which stays
an engineers-only console on this Mac). They are read-only and serve only what is listed here:

* ``/arch/netron/…``: the pinned, self-hosted Netron viewer (no network access beyond this origin; see the Studio's
  NETRON_CSP).
* ``/arch/models/<id>/<name>``: exported graphs registered in var/models: ONNX graphs and Netron's SVG/PNG drawings.
  Checkpoints (``.pth``, ``.safetensors``, ``.pt2``, TorchScript) are never served here: they are weights, and the
  PyTorch formats load through pickle.
* ``/arch/view/<model_id>``: opens a registered model's exported ONNX graph in that Netron.
* ``/arch/api/architectures`` and ``/arch/api/architectures/<id>/ir``: the registry summary and each model's
  Architecture IR manifest, redacted.

RIS Online's guard requires a session (cookie or bearer token) for every /arch path.
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse

from ris.common.redact import redact_obj

SERVED_SUFFIXES = {".onnx": "application/octet-stream", ".svg": "image/svg+xml", ".png": "image/png"}
NETRON_SOURCE = Path("vendor/src/netron/source")


def _registry(data: Path) -> dict:
    p = data / "models" / "registry.json"
    reg = json.loads(p.read_text()) if p.is_file() else {"models": {}}
    return reg if isinstance(reg.get("models"), dict) else {"models": {}}


def model_artifacts(data: Path) -> dict[str, tuple[dict, Path]]:
    """Opaque artifact id -> (record, path): files listed in the model registry or the Hugging Face graph index and
    inside var/models. The Studio serves all of them to engineers; /arch serves only SERVED_SUFFIXES."""
    out: dict[str, tuple[dict, Path]] = {}
    models_dir = (data / "models").resolve()
    for m in _registry(data)["models"].values():
        for a in m.get("artifacts", []):
            p = (data / a["path"]).resolve() if not Path(a["path"]).is_absolute() else Path(a["path"]).resolve()
            if p.is_file() and p.is_relative_to(models_dir):
                out[a["id"]] = (a, p)
    hf_index = data / "models" / "hf-graphs" / "index.json"  # graphs built from Hugging Face configs
    if hf_index.is_file():
        for g in json.loads(hf_index.read_text()).get("graphs", {}).values():
            p = (data / g["path"]).resolve()
            if p.is_file() and p.is_relative_to(models_dir):
                out[g["id"]] = ({"name": g["name"]}, p)
            tr = g.get("trained_render") or {}
            for kind in ("svg", "png"):  # Netron's drawing of the trained model
                f = tr.get(kind)
                p = (data / f["path"]).resolve() if f else None
                if p and p.is_file() and p.is_relative_to(models_dir):
                    out[f["id"]] = ({"name": f["name"]}, p)
    return out


def router(data: Path, sanitize=redact_obj) -> APIRouter:
    r = APIRouter()

    @r.get("/arch/models/{artifact_id}/{filename}")
    def model_file(artifact_id: str, filename: str):
        hit = model_artifacts(data).get(artifact_id)
        suffix = Path(filename).suffix.lower()
        if hit is None or hit[0]["name"] != filename or suffix not in SERVED_SUFFIXES \
                or hit[1].suffix.lower() != suffix:
            raise HTTPException(404, "not found")
        return FileResponse(hit[1], media_type=SERVED_SUFFIXES[suffix],
                            filename=filename if suffix == ".onnx" else None)

    @r.get("/arch/view/{model_id}")
    def view(model_id: str):
        from urllib.parse import quote

        m = _registry(data)["models"].get(model_id)
        served = model_artifacts(data)
        for a in (m or {}).get("artifacts", []):
            if Path(a.get("name", "")).suffix.lower() == ".onnx" and a.get("id") in served:
                url = quote(f"/arch/models/{a['id']}/{a['name']}", safe="")
                return RedirectResponse(f"/arch/netron/index.html?url={url}&identifier={quote(a['name'], safe='')}",
                                        status_code=303)
        raise HTTPException(404, "not found")

    @r.get("/arch/api/architectures")
    def architectures() -> dict:
        reg = _registry(data)
        keep = ("id", "name", "format", "role", "provenance", "classification", "origin", "sha256", "size_bytes",
                "netron_ok", "label")
        models = []
        for mid, m in reg["models"].items():
            arts = [{k: a.get(k) for k in keep} for a in m.get("artifacts", [])
                    if Path(a.get("name", "")).suffix.lower() in SERVED_SUFFIXES]
            models.append({**{k: m.get(k) for k in ("paper", "arxiv_id", "label", "plan", "status", "source",
                                                     "ir_summary", "official_repository", "init", "updated_utc")},
                           "id": mid, "artifacts": arts})
        return sanitize({"models": models, "generated_utc": reg.get("generated_utc"),
                           "netron": (data / NETRON_SOURCE / "index.html").exists()})

    @r.get("/arch/api/architectures/{model_id}/ir")
    def architecture_ir(model_id: str) -> dict:
        m = _registry(data)["models"].get(model_id)
        if not m or not m.get("manifest"):
            raise HTTPException(404, "not found")
        p = (data / m["manifest"]).resolve()
        if not p.is_file() or not p.is_relative_to((data / "models").resolve()):
            raise HTTPException(404, "not found")
        return sanitize(json.loads(p.read_text()))

    return r
