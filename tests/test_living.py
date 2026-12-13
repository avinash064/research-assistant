import json
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ris.common.io import atomic_write_json, sha256_file
from ris.living import discovery as d
from ris.living.audit import compare
from ris.living.compiler import Selection, plan
from ris.living.reasoning import reason
from ris.living.updates import chapters, digest, promote
from ris.living.workspace import create


def test_profile_roundtrip(tmp_path):
    p = d.Preferences(
        interests=["Computer Vision", "Video"],
        topics=["Piano gestures"],
        excluded=["GAN"],
        depth="advanced",
        content=["code"],
        bookmarks=["a"],
        progress={"a": 0.75},
        followed=["b"],
        subscriptions=["x"],
    )
    assert d.preferences(tmp_path, p) == d.preferences(tmp_path) == p
    assert not (tmp_path / ".agent").exists()
    with pytest.raises(ValidationError):
        d.Preferences(progress={"bad": 2})


def test_private_writes(tmp_path):
    key = "x" * 40
    c = TestClient(create(tmp_path, key), base_url="http://127.0.0.1:8790")
    for endpoint in ["preferences", "books"]:
        method = c.put if endpoint == "preferences" else c.post
        assert method("/api/" + endpoint, json={}).status_code == 401
    c.headers.update({"Authorization": "Bearer " + key})
    assert c.get("/api/home", headers={"host": "outside"}).status_code == 403
    assert (
        c.put(
            "/api/preferences", json={}, headers={"Origin": "https://outside.example"}
        ).status_code
        == 403
    )
    assert c.put("/api/preferences", json={"topics": ["science"]}).status_code == 200
    assert c.get("/api/home").json()["profile"]["topics"] == ["science"]
    assert c.post("/api/plan", json={"papers": ["../../private"]}).status_code == 422
    assert c.post("/api/plan", json={"papers": ["detr-r50"]}).json() == [
        "index",
        "foundations",
        "detr-r50",
        "synthesis",
    ]
    assert c.get("/assets/workspace.key").status_code == 404


def test_ranking_separate_from_votes():
    rows = [
        dict(
            paper_key=str(i),
            rank=i,
            upvotes=100 - i,
            title=t,
            observed_utc="2026-12-01",
        )
        for i, t in enumerate(["quantization", "DETR", "segmentation"], 1)
    ]
    out = d.feed(
        rows,
        d.Preferences(interests=["Object detection"], excluded=["segmentation"]),
        "daily",
        date(2026, 12, 2),
    )
    assert len(out) == 2 and out[0]["rank"] == 2 and out[0]["upvotes"] == 98
    assert out[0]["window"] == "2026-12-01" and "score" not in rows[0]
    assert d.feed(rows, d.Preferences(interests=["ML Systems"]))[0]["rank"] == 1


def test_history():
    class Fake:
        def get(self, url, params):
            return SimpleNamespace(
                content=b'{"results":[{"title":"X","id":"Y","publication_year":2019}]}'
            )

    assert d.history("object detection", "openalex", Fake())[0]["year"] == 2019


def test_frozen_proposals():
    pairs, result = compare([2, 0], [0, 2], [0.5, 0.1, 0.500002])
    assert (
        pairs == [(0, 1), (1, 0)]
        and result["permutation_only"]
        and result["within_tie_band"]
    )
    _, r = compare([1, 0], [1, 2], [0.5, 0.1, 0.8])
    assert not r["permutation_only"] and not r["within_tie_band"]
    with pytest.raises(ValueError):
        compare([1, 0], [0, 0], [0.5, 0.1])


def test_provider_defer_and_fallback():
    ev = SimpleNamespace(
        evidence_id="ev:test", content="This sentence came from a paper."
    )

    def timeout(_):
        raise TimeoutError

    def fabricate(_):
        return json.dumps(
            {
                "quote": "An unsupported generated assertion.",
                "evidence_id": ev.evidence_id,
            }
        )

    name, result, errors = reason(ev, [("a", timeout), ("b", fabricate)])
    assert name == "local" and result.quote == ev.content and len(errors) == 2
    ok = lambda e: json.dumps({"quote": e.content, "evidence_id": e.evidence_id})
    assert reason(ev, [("a", timeout), ("b", ok)])[0] == "b"


def test_approval_and_rollback(tmp_path):
    ids = ["J-" + s * 16 for s in "ab"]
    approvals = []
    for k in ids:
        root = tmp_path / k
        src = root / "source"
        src.mkdir(parents=True)
        (src / "a.qmd").write_text(k)
        m = dict(
            chapters=chapters(src),
            outputs={
                "html": {"file": "source/a.qmd", "sha256": sha256_file(src / "a.qmd")}
            },
        )
        atomic_write_json(root / "manifest.json", m)
        approvals.append(
            dict(
                manifest=digest(m),
                reviewer="test fixture",
                approved=True,
                reuse_cleared=True,
            )
        )
    with pytest.raises(PermissionError):
        promote(tmp_path, ids[0], None, {})
    promote(tmp_path, ids[0], None, approvals[0])
    with pytest.raises(ValueError):
        promote(tmp_path, ids[1], None, approvals[1])
    promote(tmp_path, ids[1], ids[0], approvals[1])
    promote(tmp_path, ids[0], ids[1], approvals[0], rollback=True)
    (tmp_path / ids[1] / "source/a.qmd").write_text("changed")
    with pytest.raises(ValueError):
        promote(tmp_path, ids[1], ids[0], approvals[1])
    assert json.loads((tmp_path / "published.json").read_text())["active"] == ids[0]


def test_math_and_options():
    assert min(1 + 2, 4 + 3) == 3 and 625**2 == 390625
    assert plan(Selection(coverage="selected", papers=["dino-4scale"])) == [
        "index",
        "dino-4scale",
        "synthesis",
    ]
    with pytest.raises(ValidationError):
        Selection(field="unsupported")


def test_incremental_on_paper(tmp_path, monkeypatch):
    from ris.artifacts.store import ArtifactStore
    from ris.contracts.models import Evidence, PdfLocator
    from ris.extraction import pdf_native
    from ris.extraction.pdf_native import extraction_info
    from ris.living import updates

    store = ArtifactStore(tmp_path / "artifacts")
    art = store.put(b"fixture", media_type="application/pdf")
    record = Evidence.build(
        category="TEXT",
        paper_key="arxiv:2005.12872",
        paper_version=3,
        artifact=art,
        content="Object detection with self-attention.",
        locator=PdfLocator(page=1),
        extraction=extraction_info(),
        source_uri="https://arxiv.org/pdf/2005.12872v3",
    )
    monkeypatch.setattr(updates, "extract_evidence", lambda *a, **k: [record])
    monkeypatch.setattr(pdf_native, "verify_locator", lambda b, e: e == record)
    ed = tmp_path / "edition"
    source = ed / "source"
    (source / "figures").mkdir(parents=True)
    (source / "_quarto.yml").write_text("test")
    for name in ["foundations", "synthesis", "other"]:
        (source / (name + ".qmd")).write_text(name)
    atomic_write_json(ed / "manifest.json", dict(chapters=chapters(source)))
    atomic_write_json(ed / "plan.json", {"concept_evidence": {"dense attention": []}})
    key = updates.propose(ed, b"fixture", "2005.12872", 3, "test")
    new = updates.candidate(ed, key, store)
    assert chapters(new)["other"] == chapters(source)["other"]
    assert record.evidence_id in (new / "foundations.qmd").read_text()
    (source / "other.qmd").write_text("modified")
    with pytest.raises(ValueError, match="Stale"):
        updates.candidate(ed, key, store)


def test_update_intervals():
    from ris.living.subscriptions import period

    day = date(2026, 12, 14)
    assert [period(day, x) for x in ["daily", "weekly", "monthly", "manual"]] == [
        "2026-12-14",
        "2026-W51",
        "2026-12",
        None,
    ]


def test_subscription_queues_at_most_one_post_freeze_paper(tmp_path, monkeypatch):
    from ris.living import subscriptions as sub
    from ris.workflow.jobs import Controller

    jid = "J-" + "b" * 16
    root = tmp_path / "editions" / jid
    atomic_write_json(root / "plan.json", {"selection": {"frequency": "weekly"}})
    atomic_write_json(root / "manifest.json", {"created": "2026-12-01T00:00:00Z"})
    d.preferences(tmp_path, d.Preferences(subscriptions=[jid]))

    def rows(_):
        return [
            dict(
                paper_key="arxiv:" + aid,
                observed_utc="2026-12-14T00:00:00Z",
                title="Object detection",
                rank=i,
            )
            for i, aid in enumerate(["1706.03762", "2005.12872", "2206.02777"])
        ]

    monkeypatch.setattr(sub, "snapshot", rows)
    c = Controller(tmp_path / "jobs.sqlite")
    jobs = sub.enqueue(tmp_path, c, date(2026, 12, 14))
    assert len(jobs) == 1 and c.job(jobs[0])["payload"]["arxiv_id"] == "2206.02777"
    assert not sub.enqueue(tmp_path, c, date(2026, 12, 15))
