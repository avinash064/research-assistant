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


def test_local_retry_still_requires_exact_evidence():
    import json
    from ris.online.book_analysis import local_points

    calls = []
    phrase = "the detector uses labels for its training examples"
    sources = {"S3":{"text":phrase, "title":"Method"}}
    def generate(*args, **kwargs):
        calls.append(kwargs["max_output_tokens"])
        point = dict(heading="Training", explanation="The labels provide supervision.", section="S3",
                     phrase=phrase if len(calls)==2 else "an invented quote with no supporting evidence")
        return SimpleNamespace(text=json.dumps({"points":[point]}), input_tokens=30, output_tokens=12,
                               finish_reason="STOP")
    provider = SimpleNamespace(generate=generate)
    content, usage = local_points(sources, provider, "test")
    assert calls == [1300,512] and usage["generation_calls"] == 2
    assert usage["input_tokens"] == 60 and content["points"][0]["phrase"] == phrase
    with pytest.raises(ValueError, match="grounded"):
        local_points(sources, provider, "test")
