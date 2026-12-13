"""N04: self-hosted Netron mount and the read-only architecture API."""
import json

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from ris.api.studio import NETRON_CSP, create_app  # noqa: E402


@pytest.fixture()
def client(tmp_path):
    data = tmp_path / "var"
    (data / "vendor/src/netron/source").mkdir(parents=True)
    (data / "vendor/src/netron/source/index.html").write_text("<!DOCTYPE html><title>Netron</title>")
    (data / "vendor/src/netron/source/view.js").write_text("export const x = 1;")
    exp = data / "models/exports/toy"
    exp.mkdir(parents=True)
    (exp / "toy.onnx").write_bytes(b"onnx-bytes")
    (exp / "manifest.json").write_text(json.dumps({"results": [], "versions": {}, "note": "token=AQ." + "x" * 40}))
    (data / "models/ir").mkdir(parents=True)
    (data / "models/ir/toy.json").write_text(json.dumps({"graph": {"nodes": []}, "summary": {"nodes": 0}}))
    (tmp_path / ".env").write_text("GEMINI_API_KEY=AQ." + "s" * 50)
    reg = {"models": {
        "toy": {"arxiv_id": "1", "label": "Toy", "plan": "B", "status": "graph_exported", "ir": "models/ir/toy.json",
                "manifest": "models/exports/toy/manifest.json",
                "artifacts": [{"id": "abc123", "name": "toy.onnx", "path": "models/exports/toy/toy.onnx", "graph": True,
                               "sha256": "f" * 64}]},
        "evil": {"arxiv_id": "2", "label": "Evil", "ir": "../.env", "manifest": "../../.env",
                 "artifacts": [{"id": "env", "name": ".env", "path": "../.env", "graph": False, "sha256": "e" * 64}]}}}
    (data / "models/registry.json").write_text(json.dumps(reg))
    return TestClient(create_app(tmp_path, data))


def test_netron_is_served_locked_down(client):
    r = client.get("/netron/index.html")
    assert r.status_code == 200 and "Netron" in r.text
    assert r.headers["content-security-policy"] == NETRON_CSP and "connect-src 'self'" in NETRON_CSP
    assert r.headers["x-frame-options"] == "SAMEORIGIN"
    assert "consent=ris-local" in r.headers["set-cookie"]
    assert client.get("/netron/view.js").headers["content-security-policy"] == NETRON_CSP
    assert client.get("/netron/../.env").status_code == 404


def test_models_served_only_by_id_and_name_from_the_models_dir(client):
    listing = client.get("/api/architectures").json()
    assert listing["netron"] is True and {m["id"] for m in listing["models"]} == {"toy", "evil"}
    assert client.get("/models/abc123/toy.onnx").content == b"onnx-bytes"
    assert client.get("/models/abc123/other.onnx").status_code == 404
    assert client.get("/models/env/.env").status_code == 404  # registry path escapes models/: never served
    assert client.get("/api/architectures/evil/ir").status_code == 404
    assert client.get("/api/architectures/evil/manifest").status_code == 404
    assert client.get("/api/architectures/toy/ir").json()["summary"]["nodes"] == 0
    assert "AQ." not in client.get("/api/architectures/toy/manifest").text  # manifests pass the redactor
    assert client.post("/models/abc123/toy.onnx").status_code == 405


def test_figure_whitelist_and_redaction(client, tmp_path):
    data = tmp_path / "var"
    figs = data / "figures"
    figs.mkdir()
    aid = "2005.12872"
    (figs / "index.json").write_text(json.dumps({"papers": {aid: {}}}))
    assets = []
    for digit, mime in [("1", "image/png"), ("2", "application/pdf"), ("3", "image/jpeg")]:
        sha = digit * 64
        path = data / "artifacts/objects" / sha[:2] / sha[2:4] / sha
        path.parent.mkdir(parents=True)
        if digit == "3":
            path.symlink_to(tmp_path / ".env")
        else:
            path.write_bytes(b"figure")
        assets.append({"sha256": sha, "media_type": mime, "method": "original"})
    doc = {"summary": {}, "records": [{"display": assets[0], "original_artifacts": assets,
           "printed_number": "1", "caption": "AQ." + "x" * 50, "extracted_artifacts": []}]}
    (figs / f"{aid}.json").write_text(json.dumps(doc))
    for url in ["/api/figures", f"/api/figures/{aid}"]:
        response = client.get(url)
        assert response.status_code == 200 and "x" * 40 not in response.text
    assert client.get("/fig/" + "1"*64).content == b"figure"
    for url in ["/fig/" + "1"*64 + "?download=1", "/fig/" + "2"*64]:
        assert client.get(url).headers["content-disposition"].startswith("attachment")
    for url in ["/fig/" + "3"*64, "/fig/" + "4"*64, "/api/figures/no", "/api/architectures/evil/summary"]:
        assert client.get(url).status_code == 404
