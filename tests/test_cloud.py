from types import SimpleNamespace

import pytest

from ris.artifacts import papers
from ris.artifacts.store import ArtifactStore, IntegrityError
from test_workspace_online import W, dsn, env  # noqa: F401


def test_removable_papers(tmp_path, monkeypatch):
    monkeypatch.setenv("RIS_DATA_DIR", str(tmp_path))
    volume = tmp_path/"volume"
    volume.mkdir()
    monkeypatch.setattr(papers.weights, "root", lambda: volume/"models")
    monkeypatch.setattr(papers, "configured", lambda: True)
    monkeypatch.setattr(papers.shutil, "disk_usage", lambda _: SimpleNamespace(free=papers.RESERVE+100))
    root = tmp_path/"artifacts"
    local = ArtifactStore(root)
    external = ArtifactStore(root, paper=True)
    def put(store, data):
        return store.put(data, media_type="application/pdf").sha256
    old = put(local, b"old")
    assert external.path(put(external, b"old")).is_relative_to(root)
    sha = put(external, b"public")
    path = local.path(sha)
    assert path.is_relative_to(volume/"papers")
    assert local.get(sha) == b"public"
    path.write_bytes(b"tamper")
    with pytest.raises(IntegrityError):
        local.get(sha)
    with pytest.raises(OSError, match="insufficient"):
        put(external, b"x"*101)
    monkeypatch.setattr(papers.weights, "root", lambda: None)
    with pytest.raises(OSError, match="Reconnect"):
        put(external, b"new")
    assert external.get(old) == b"old"
    assert len(list((root/"objects").glob("*/*/*"))) == 1
    local.close()
    external.close()


def test_private_research(env, monkeypatch):
    alice, bob, conn, data = env
    changes = {"policy":"LOCAL_ONLY","notes":{"a":"private"},"collections":{"a":"vision"},
               "history":{"a":"2026-12-15"}}
    assert alice.patch("/api/workspace/preferences", json=changes, headers=W).is_success
    assert alice.patch("/api/workspace/preferences", json={"notes":{"b":"second"}}, headers=W).is_success
    assert alice.get("/api/workspace/home").json()["profile"]["notes"] == {"a":"private","b":"second"}
    assert not bob.get("/api/workspace/home").json()["profile"]["notes"]
    path = "/api/workspace/question"
    assert bob.post(path, json={"query":"test","collection":"vision"}, headers=W).status_code == 422
    assert bob.post(path, json={"query":"test","book":"J-"+"a"*16}, headers=W).status_code == 404
    from ris.online import retrieval
    def offline(*args):
        raise OSError()
    monkeypatch.setattr(retrieval, "embed", offline)
    assert alice.post(path, json={"query":"detectors"}, headers=W).json()["sources"] == []
    assert retrieval.hybrid(conn,"detectors",["global"],papers=["a"]) == []
    monkeypatch.setattr(papers.weights,"root",lambda: data/"models")
    assert papers.snapshot(conn) == 0
    assert (data/"papers/catalog.jsonl").read_bytes() == b""
