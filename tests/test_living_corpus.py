"""Opt-in qualification, using a scratch job directory and the local immutable detector records."""

import json
import os

import pytest

from ris.artifacts.store import ArtifactStore
from ris.common.paths import data_dir
from ris.living.compiler import Selection, controller
from ris.living.knowledge import TYPES
from ris.living.qualify import check, classification
from ris.living.updates import candidate, chapters, propose

pytestmark = pytest.mark.skipif(
    not os.getenv("RIS_TEST_EDITION"), reason="requires built detector draft"
)


def test_graph_and_book():
    classification()
    check(os.environ["RIS_TEST_EDITION"])
    graph = json.loads((data_dir() / "knowledge/detectors.json").read_text())
    assert TYPES == {n["type"] for n in graph["nodes"].values()}
    assert all(
        e["state"] == "proposed"
        for e in graph["edges"]
        if e["relation"] == "illustrates"
    )
    assert sum("fig:arxiv:" in a[1] for a in graph["audit"]) == 8


def test_custom_book(tmp_path, monkeypatch):
    real = data_dir()
    for d in ["artifacts", "figures", "knowledge", "models"]:
        (tmp_path / d).symlink_to(real / d, target_is_directory=True)
    monkeypatch.setenv("RIS_DATA_DIR", str(tmp_path))
    c = controller()
    spec = Selection(
        papers=["detr-r50"],
        repositories=[],
        depth="overview",
        netron=False,
        code=False,
        maths=False,
        originals=False,
        diagrams=False,
        formats=["html"],
        topic="Query assignment",
    )
    jid = c.submit("living_book", spec.model_dump())
    assert jid == c.submit("living_book", spec.model_dump())
    c.run_until_idle(["living_book"])
    assert c.job(jid)["state"] == "SUCCEEDED", c.job(jid)["error"]
    ed = tmp_path / "editions" / jid
    folder = ed / "source"
    text = (folder / "detr-r50.qmd").read_text()
    assert not (folder / "dino-4scale.qmd").exists()
    assert "Source:" not in text and "/netron/" not in text and "fig-paper" not in text
    assert (folder / "_book/detr-r50.html").is_file()
    g = json.loads((real / "knowledge/detectors.json").read_text())
    ev = next(v for v in g["evidence"].values() if v["paper_key"] == "arxiv:2203.03605")
    store = ArtifactStore(real / "artifacts")
    key = propose(
        ed,
        store.get(ev["artifact"]["sha256"]),
        "2203.03605",
        ev["paper_version"],
        "DINO",
    )
    draft = candidate(ed, key, store)
    assert chapters(draft)["detr-r50"] == chapters(folder)["detr-r50"]
    assert chapters(draft)["foundations"] != chapters(folder)["foundations"]
    assert not (ed.parent / "published.json").exists()


def test_workspace_in_browser():
    from ris.modelarch.netron_render import PipeCDP, chrome
    import httpx
    import time

    # The workspace is part of RIS Online (P7.24): one login opens search and the workspace.
    base, user, password = (os.getenv(k) for k in ("RIS_TEST_ONLINE", "RIS_TEST_USER", "RIS_TEST_PASSWORD"))
    if not (base and user and password):
        pytest.skip("live RIS Online and a test account not configured")
    assert base.startswith("http://127.0.0.1:")
    assert httpx.get(base + "/api/workspace/home").status_code == 401
    b = PipeCDP(chrome())

    def wait(expr):
        for _ in range(80):
            if b.eval(expr):
                return
            time.sleep(0.1)
        pytest.fail(expr)

    try:
        b.open(base + "/workspace")  # signed out: the workspace sends the browser to the shared login
        wait("location.search==='?next=workspace' && !!document.querySelector('#login')")
        b.eval(
            "document.querySelector('#u').value=" + json.dumps(user)
            + ";document.querySelector('#p').value=" + json.dumps(password)
            + ";document.querySelector('#login').requestSubmit()"
        )
        wait("location.pathname==='/workspace' && document.querySelectorAll('nav button').length===10")
        assert b.eval("document.querySelector('#who').textContent") == user.upper()
        assert b.eval("document.querySelectorAll('form section h2').length") == 10
        b.eval("document.querySelectorAll('nav button')[1].click()")
        # Discovery listings change daily. Compare displayed totals and the first card to the signed-in feed.
        for cadence in ("weekly", "daily"):
            if cadence == "daily":
                b.eval("document.querySelector('#listing select').value='daily';"
                       "document.querySelector('#listing').requestSubmit()")
            wait("!!document.querySelector('#rows section h2') && "
                 "!document.querySelector('#feed-status').innerText.includes('Checking')")
            items = json.loads(b.eval("(()=>{const x=new XMLHttpRequest();x.open('GET',"
                                      "'/api/workspace/feed?cadence="+cadence+"',false);x.send();"
                                      "return x.responseText})()"))
            assert items
            wait(f"document.querySelector('#rows p').textContent.startsWith('{len(items)} papers')")
            assert b.eval("document.querySelector('#rows section h2').textContent") == items[0]["title"]
        b.eval("document.querySelectorAll('nav button')[7].click();"
               "document.querySelectorAll('article button[aria-pressed]')[1].click();"
               "document.querySelector('article form').requestSubmit()")
        wait("document.querySelectorAll('#plan li').length>=8")
        b.eval("document.querySelectorAll('nav button')[9].click()")
        wait("!!document.querySelector('#books a')")
        book = base + "/workspace/edition/" + os.environ["RIS_TEST_EDITION"] + "/source/_book/"
        b.eval("location.href=" + json.dumps(book + "foundations.html"))
        wait("document.querySelectorAll('math').length>=2")
        b.eval("location.href=" + json.dumps(book + "detr-r50.html"))
        wait(
            "document.images.length===14 && [...document.images].every(i=>i.naturalWidth>0)"
        )
        url = b.eval('document.querySelector("a[href*=netron]").href')
        assert url.startswith(os.environ["RIS_TEST_STUDIO"] + "/netron/")
        b.eval("location.href=" + json.dumps(url))
        wait("document.querySelectorAll('.graph-node').length===896")
    finally:
        b.close()


def test_supplementary_manifest():
    from ris.common.paths import repo_root
    from ris.living.related import reading
    from ris.common.io import sha256_file

    docs = repo_root() / "docs/qualification"
    old = json.loads((docs / "corpus-v1.json").read_text())
    new = json.loads((docs / "detector-reading-v2.json").read_text())
    assert (
        old["development"] == new["development"] and old["held_out"] == new["held_out"]
    )
    assert len(new["related"]) == 25
    _, refs = reading(data_dir())
    for row in new["related"]:
        sha = row["pdf"]
        assert (
            sha256_file(data_dir() / "artifacts/objects" / sha[:2] / sha[2:4] / sha)
            == sha
        )
        assert row["arxiv_id"] in refs
