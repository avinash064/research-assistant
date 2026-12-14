"""P7.24: the Research Workspace inside RIS Online under one login. Per-user preferences and book grants, private by
default; edition files only for users who can see the book; legacy single-user data imported to one named account.
No network; temporary database and data directory per test."""
from __future__ import annotations

import json
import os
import uuid

import pytest

psycopg = pytest.importorskip("psycopg")

from fastapi.testclient import TestClient  # noqa: E402

from ris.living import workspace  # noqa: E402
from ris.living.compiler import Selection, controller  # noqa: E402
from ris.online import auth  # noqa: E402
from ris.online.workspace_store import PgStore, import_legacy  # noqa: E402
from ris.scimem import db, server  # noqa: E402

W = {"X-RIS-Request": "1"}


@pytest.fixture()
def dsn():
    try:
        admin = db.connect(autocommit=True)
    except Exception:  # noqa: BLE001
        pytest.skip("shared-memory PostgreSQL is not running")
    name = f"ris_test_{os.getpid()}_{uuid.uuid4().hex[:6]}"
    admin.execute(f'CREATE DATABASE "{name}"')
    d = server.dsn().replace(f"dbname={server.DB_NAME}", f"dbname={name}")
    c = db.connect(d)
    db.migrate(c)
    c.close()
    try:
        yield d
    finally:
        admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        admin.close()


@pytest.fixture()
def env(dsn, tmp_path, monkeypatch):
    monkeypatch.setenv("RIS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(workspace, "run_jobs", lambda: None)  # never build a real book in a unit test
    c = db.connect(dsn, autocommit=True)
    for u in ("alice", "bob"):
        auth.create_user(c, u, u.title(), f"{u}-password-123")
    from ris.online.app import create_app

    with TestClient(create_app(worker=False, dsn=dsn)) as alice:
        bob = TestClient(alice.app)
        assert alice.post("/api/login", json={"user": "alice", "password": "alice-password-123"}).status_code == 200
        tok = bob.post("/api/login", json={"user": "bob", "password": "bob-password-123"}).json()["token"]
        bob.cookies.clear()
        bob.headers["Authorization"] = f"Bearer {tok}"
        yield alice, bob, c, tmp_path
    c.close()


def _edition(data, job, html="<p>chapter</p>"):
    folder = data / "editions" / job
    (folder / "source/_book").mkdir(parents=True)
    (folder / "source/_book/index.html").write_text(html)
    (folder / "manifest.json").write_text(json.dumps({"outputs": {"html": {"file": "source/_book/index.html"}}}))


def test_one_login_opens_search_and_workspace(env):
    alice, bob, _, _ = env
    anon = TestClient(alice.app)
    assert anon.get("/api/workspace/home").status_code == 401
    assert anon.get("/workspace").status_code == 200                   # the page shell; its API needs the login
    assert anon.get("/workspace/assets/workspace.js").status_code == 200
    assert anon.get("/workspace/assets/workspace.key").status_code == 404
    home = alice.get("/api/workspace/home").json()
    assert home["user"] == "alice" and home["profile"]["topics"] == []
    assert alice.get("/api/me").json()["user"] == "alice"              # the same session serves search
    assert alice.put("/api/workspace/preferences", json={"topics": ["science"]}).status_code == 403  # no CSRF header
    assert alice.put("/api/workspace/preferences", json={"topics": ["science"]}, headers=W).status_code == 200
    assert alice.get("/api/workspace/home").json()["profile"]["topics"] == ["science"]
    assert bob.get("/api/workspace/home").json()["profile"]["topics"] == []     # preferences are per user
    assert alice.post("/api/workspace/plan", json={"papers": ["../../private"]}, headers=W).status_code == 422
    assert alice.post("/api/workspace/plan", json={"papers": ["detr-r50"]}, headers=W).json() == [
        "index", "foundations", "detr-r50", "synthesis"]
    big = {"topics": ["x" * 200] * 400}
    assert alice.put("/api/workspace/preferences", json=big, headers=W).status_code == 413
    r = alice.get("/api/workspace/home")
    assert r.headers["cache-control"] == "no-store" and r.headers["x-frame-options"] == "DENY"


def test_books_and_editions_are_private_to_requesters(env):
    alice, bob, _, data = env
    job = alice.post("/api/workspace/books", json={}, headers=W).json()["job"]
    assert [b["job"] for b in alice.get("/api/workspace/books").json()] == [job]
    assert bob.get("/api/workspace/books").json() == []
    _edition(data, job)
    page = alice.get(f"/workspace/edition/{job}/source/_book/index.html")
    csp = page.headers["content-security-policy"]
    assert page.status_code == 200 and csp.startswith("sandbox allow-same-origin ")
    assert "allow-scripts" not in csp and "allow-forms" not in csp and "default-src 'none'" in csp
    assert bob.get(f"/workspace/edition/{job}/source/_book/index.html").status_code == 404
    assert TestClient(alice.app).get(f"/workspace/edition/{job}/source/_book/index.html").status_code == 404
    assert alice.get(f"/workspace/edition/{job}/../../private/preferences.json").status_code == 404
    # bob cannot request an update of alice's book, or learn that it exists
    upd = {"base": job, "arxiv_id": "2401.00001"}
    assert bob.post("/api/workspace/updates", json=upd, headers={**W}).status_code == 404
    # the same selection is one job; bob asking for it grants bob access without exposing alice
    assert bob.post("/api/workspace/books", json={}, headers=W).json()["job"] == job
    assert [b["job"] for b in bob.get("/api/workspace/books").json()] == [job]


def test_update_drafts_follow_the_update_job(env):
    alice, bob, conn, data = env
    job = alice.post("/api/workspace/books", json={}, headers=W).json()["job"]
    (data / "editions" / job).mkdir(parents=True)
    (data / "editions" / job / "manifest.json").write_text(json.dumps({"outputs": {}, "chapters": {}}))
    patch = alice.post("/api/workspace/updates", json={"base": job, "arxiv_id": "2401.00001"}, headers=W).json()["job"]
    cand = "candidate-" + "a" * 64
    c = controller()
    try:
        c.db.execute("UPDATE jobs SET state='SUCCEEDED', result=? WHERE job_id=?", (json.dumps({"job": cand}), patch))
        c.db.commit()
    finally:
        c.db.close()
    _edition(data, cand)
    assert alice.get(f"/workspace/edition/{cand}/source/_book/index.html").status_code == 200
    assert bob.get(f"/workspace/edition/{cand}/source/_book/index.html").status_code == 404


def test_subscriptions_are_per_user_and_limited_to_visible_books(env, monkeypatch):
    alice, bob, conn, data = env
    from ris.living import subscriptions

    store = PgStore(lambda: conn)
    job = alice.post("/api/workspace/books", json={}, headers=W).json()["job"]
    calls = []

    def fake_enqueue(data, ctl, today=None, profile=None):
        calls.append((profile.subscriptions,))
        for base in profile.subscriptions:
            ctl.submit("living_patch", {"base": base}, idempotency_key=f"subscription:{base}:2401.00001")
        return []

    monkeypatch.setattr(subscriptions, "enqueue", fake_enqueue)
    for who in (alice, bob):
        who.put("/api/workspace/preferences", json={"subscriptions": [job]}, headers=W)
    granted = workspace.check_subscriptions(data, store, run=False)
    assert calls == [([job],)]                                   # bob cannot subscribe to a book he cannot see
    assert [u for u, _ in granted] == ["alice"]
    store.grant("bob", job, "living_book")                       # bob is granted the book; next pass shares updates
    assert [u for u, _ in workspace.check_subscriptions(data, store, run=False)] == ["bob"]


def test_legacy_import_goes_to_one_account_only(env):
    alice, bob, conn, data = env
    (data / "private").mkdir(parents=True, exist_ok=True)
    (data / "private/preferences.json").write_text(json.dumps({"topics": ["legacy"], "bookmarks": ["arxiv:1"]}))
    c = controller()
    try:
        job = c.submit("living_book", Selection(topic="legacy").model_dump())
    finally:
        c.db.close()
    (data / "editions/reference-04").mkdir(parents=True)
    out = import_legacy(conn, data, "alice")
    assert out["preferences"] == "imported" and out["books"] == 1 and out["reference_editions"] == 1
    assert alice.get("/api/workspace/home").json()["profile"]["topics"] == ["legacy"]
    assert job in {b["job"] for b in alice.get("/api/workspace/books").json()}
    assert bob.get("/api/workspace/books").json() == [] and bob.get("/api/workspace/home").json()["profile"]["topics"] == []
    scopes = {r["scope"] for r in conn.execute("SELECT scope FROM workspace_books")}
    assert scopes == {"user:alice"}
    assert import_legacy(conn, data, "alice")["preferences"] == "kept: the account already has preferences"
    assert (data / "private/preferences.json").is_file()        # the legacy file is left unchanged
    with pytest.raises(SystemExit):
        import_legacy(conn, data, "mallory")


def test_the_key_locked_server_is_retired():
    with pytest.raises(SystemExit, match="part of RIS Online"):
        workspace.main()


def test_studio_is_in_the_package_but_private(env, dsn):
    """P7.25: the Studio is mounted at /studio behind the same login, for engineers on this machine, read-only."""
    from ris.online.app import STUDIO_BOOK_CSP, create_app
    from ris.api.studio import NETRON_CSP, NETRON_SOURCE

    alice, bob, conn, data = env
    (data / NETRON_SOURCE).mkdir(parents=True)
    (data / NETRON_SOURCE / "index.html").write_text("<!doctype html><title>netron stub</title>")
    anon = TestClient(alice.app)
    r = anon.get("/studio/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/?next=studio"
    assert anon.get("/studio/api/overview").status_code == 401
    assert alice.get("/studio/").status_code == 404                       # not an engineer
    auth.grant_role(conn, "alice", "engineer")
    assert alice.get("/studio/").status_code == 404                       # an engineer, but not on this machine
    assert alice.get("/api/workspace/home").json()["studio"] == "/studio"
    assert bob.get("/api/workspace/home").json()["studio"] is None        # no console link without the role
    with TestClient(create_app(worker=False, dsn=dsn, studio_hosts=("testclient",))) as local:
        assert local.post("/api/login", json={"user": "alice", "password": "alice-password-123"}).status_code == 200
        assert "engineer" in local.get("/api/me").json()["roles"]
        page = local.get("/studio/")
        assert page.status_code == 200 and 'src="static/app.js"' in page.text  # relative: works at / and /studio/
        csp = page.headers["content-security-policy"]
        assert "frame-ancestors 'self'" in csp and "script-src 'self'" in csp and page.headers["x-frame-options"] == "SAMEORIGIN"
        assert local.get("/studio/api/overview").status_code == 200
        assert local.get("/studio/static/app.js").status_code == 200
        assert local.post("/studio/api/overview", headers=W).status_code == 405   # read-only
        netron = local.get("/studio/netron/index.html")                          # the Studio's own Netron policy
        assert netron.headers["content-security-policy"] == NETRON_CSP
        assert "Path=/studio/netron" in netron.headers.get("set-cookie", "")
        assert local.get("/studio/arch-book/").headers["content-security-policy"] == STUDIO_BOOK_CSP
        local.cookies.clear()
        tok = local.post("/api/login", json={"user": "bob", "password": "bob-password-123"}).json()["token"]
        assert local.get("/studio/api/overview", headers={"Authorization": f"Bearer {tok}"}).status_code == 404
    with TestClient(create_app(worker=False, dsn=dsn, studio_port=8765)) as separate:   # a separate ris studio
        separate.post("/api/login", json={"user": "alice", "password": "alice-password-123"})
        assert separate.get("/studio/").status_code == 404
        assert separate.get("/api/workspace/home").json()["studio"] == "http://127.0.0.1:8765"


def test_book_netron_links_point_at_the_studio():
    h = '<a href="./netron/index.html?url=%2Fmodels%2Fab%2Fx.onnx&amp;identifier=x">'
    assert workspace._netron_links(h, "/studio") == \
        '<a href="/studio/netron/index.html?url=%2Fstudio%2Fmodels%2Fab%2Fx.onnx&amp;identifier=x">'
    assert workspace._netron_links(h, "http://127.0.0.1:8765") == \
        '<a href="http://127.0.0.1:8765/netron/index.html?url=%2Fmodels%2Fab%2Fx.onnx&amp;identifier=x">'


def test_one_package_in_browser():
    """Live (P7.25): one sign-in opens the Studio at /studio; its views, all five Netron graphs and the original
    figures work under the prefix. Needs RIS_TEST_ONLINE, and RIS_TEST_USER / RIS_TEST_PASSWORD of an engineer."""
    import time

    base, user, password = (os.getenv(k) for k in ("RIS_TEST_ONLINE", "RIS_TEST_USER", "RIS_TEST_PASSWORD"))
    if not (base and user and password):
        pytest.skip("live RIS Online and an engineer test account not configured")
    from ris.modelarch.netron_render import PipeCDP, chrome

    b = PipeCDP(chrome())

    def wait(expr, tries=300):
        for _ in range(tries):
            if b.eval(expr):
                return
            time.sleep(0.2)
        pytest.fail(expr)

    def get(path):
        return json.loads(b.eval("(()=>{const x=new XMLHttpRequest();x.open('GET'," + json.dumps(path)
                                 + ",false);x.send();return x.responseText})()"))

    try:
        b.open(base + "/studio/")  # signed out: the Studio sends the browser to the shared sign-in first
        wait("location.search==='?next=studio' && !!document.querySelector('#login')")
        b.eval("document.querySelector('#u').value=" + json.dumps(user) + ";document.querySelector('#p').value="
               + json.dumps(password) + ";document.querySelector('#login').requestSubmit()")
        wait("location.pathname==='/studio/' && document.querySelectorAll('#nav a').length===11")
        view = "(document.querySelector('#view')?.innerText||'')"
        wait(f"{view}.length>300 && !/HTTP [45][0-9][0-9]/.test({view})")       # the overview, from /studio/api
        graphs = [m["id"] for m in get("api/architectures")["models"] if any(a.get("graph") for a in m["artifacts"])]
        assert len(graphs) == 5
        nodes = "(()=>{const f=document.querySelector('iframe.netron');" \
                "return f&&f.contentDocument?f.contentDocument.querySelectorAll('.graph-node').length:0})()"
        counts = {}
        for mid in graphs:
            b.eval(f"location.hash='#/arch/{mid}'")
            wait(f"{nodes}>100", tries=600)
            counts[mid] = b.eval(nodes)
        assert counts["detr-r50"] == 896, counts
        b.eval("location.hash='#/figures/2005.12872'")
        imgs = "[...document.querySelectorAll('#view img')]"
        wait(f"{imgs}.length>0 && {imgs}.every(i=>i.complete && i.naturalWidth>0)")
        assert b.eval(f"{imgs}.every(i=>new URL(i.src).pathname.startsWith('/studio/fig/'))")
    finally:
        b.close()


def test_paper_reader_in_browser():
    """Live (P7.26): the reader opens a paper's cached summaries and blog at once; maths is real MathML, figures load,
    Plan A text is labelled, and every stored version is listed. Needs RIS_TEST_ONLINE, RIS_TEST_USER and
    RIS_TEST_PASSWORD, and RIS_TEST_PAPER (default arxiv:2207.07039) analysed beforehand."""
    import time

    base, user, password = (os.getenv(k) for k in ("RIS_TEST_ONLINE", "RIS_TEST_USER", "RIS_TEST_PASSWORD"))
    if not (base and user and password):
        pytest.skip("live RIS Online and a test account not configured")
    paper = os.getenv("RIS_TEST_PAPER", "arxiv:2207.07039")
    from ris.modelarch.netron_render import PipeCDP, chrome

    b = PipeCDP(chrome())

    def wait(expr, tries=200):
        for _ in range(tries):
            if b.eval(expr):
                return
            time.sleep(0.2)
        pytest.fail(expr)

    def tab(name):
        b.eval(f"document.querySelector('[data-tab=\"{name}\"]').click()")

    try:
        b.open(base + "/")
        wait("!!document.querySelector('#login')")
        b.eval("document.querySelector('#u').value=" + json.dumps(user) + ";document.querySelector('#p').value="
               + json.dumps(password) + ";document.querySelector('#login').requestSubmit()")
        wait("!!document.querySelector('#q')")
        b.eval("location.hash='#/paper/" + paper + "'")
        wait("document.querySelectorAll('.tabs button').length===12 && !!document.querySelector('#tab h3')")
        assert b.eval("document.querySelector('.chips').innerText.includes('of 19 sections with evidence')")
        tab("s2")
        wait("document.querySelectorAll('#tab h3').length===7")
        tab("math")
        wait("document.querySelectorAll('#tab math').length>=1")
        assert b.eval("[...document.querySelectorAll('#tab math')].every(m=>m.namespaceURI==='http://www.w3.org/1998/Math/MathML')")
        tab("figures")
        wait("document.querySelectorAll('#tab figure').length>=1")
        imgs = "[...document.querySelectorAll('#tab img')]"
        if b.eval(f"{imgs}.length>0"):
            wait(f"{imgs}.every(i=>i.complete && i.naturalWidth>0)")
        tab("blog")
        wait("document.querySelectorAll('#tab h3').length===19")
        if b.eval("document.querySelector('.chips').innerText.includes('Plan A')"):
            assert b.eval("document.querySelectorAll('#tab .ris').length>0")
        tab("versions")
        wait("document.querySelectorAll('#tab table tr').length>=5")
    finally:
        b.close()


def test_followed_papers_queue_bounded_revision_updates(env):
    """PB13: a followed paper with a newer arXiv revision becomes one Plan C job through the existing controller."""
    from psycopg.types.json import Jsonb

    from ris.online import updates

    alice, bob, conn, _ = env
    alice.put("/api/workspace/preferences", json={"followed": ["arxiv:2401.00001", "arxiv:2401.00002", "detr-r50"]},
              headers=W)
    for pid in ("arxiv:2401.00001", "arxiv:2401.00002"):
        conn.execute("INSERT INTO papers(paper_id, title) VALUES (%s, 'x') ON CONFLICT DO NOTHING", (pid,))
        conn.execute("""INSERT INTO artifacts(artifact_id, kind, cache_key, cache_identity, paper_id, scope, content,
                        content_sha256, created_by) VALUES (%s, 'blog.v3', %s, '{}', %s, 'global', %s, %s, 'alice')""",
                     ("A-" + pid[-5:], "k" + pid, pid, Jsonb({"revision": "v1"}), "s" + pid))
    calls = []

    class Svc:
        def request(self, conn_, user, pid, kind, *, plan, revision):
            calls.append((user, pid, kind, plan, revision))
            return {"cache": "miss", "job_id": "J-" + "0" * 16}

    assert updates.followed(conn) == {"arxiv:2401.00001": ["alice"], "arxiv:2401.00002": ["alice"]}  # detr-r50 ignored
    q = updates.check(conn, Svc(), latest={"2401.00001": 2, "2401.00002": 1})
    assert [x["paper_id"] for x in q] == ["arxiv:2401.00001"] and q[0]["to"] == "v2"
    assert calls == [(updates.SYSTEM_USER, "arxiv:2401.00001", "blog.v3", "c", "v2")]   # Plan C only, never paid
    assert updates.check(conn, Svc(), latest={"2401.00001": 3, "2401.00002": 4}, limit=1).__len__() == 1  # bounded
    sys_user = conn.execute("SELECT password_hash FROM users WHERE user_id=%s", (updates.SYSTEM_USER,)).fetchone()
    assert sys_user["password_hash"] == "!" and auth.roles(conn, updates.SYSTEM_USER) == set()
    assert auth.login(conn, updates.SYSTEM_USER, "!") is None                       # the system account cannot log in


def test_paper_blog_library(env):
    from ris.online import cache
    from ris.online.jobs import identity

    alice, bob, c, _ = env
    pid = "arxiv:1234.56789"
    c.execute("INSERT INTO papers(paper_id,title) VALUES (%s,'Example')", (pid,))

    def publish(kind, revision, scope):
        with c.transaction():
            cache.publish(c, identity(kind, pid, revision), {}, scope=scope, paper_id=pid,
                          created_by="alice", deps=[("revision", revision)])

    def posts(client):
        return [(p["paper_id"], p["kind"], p["revision"]) for p in client.get("/api/blog").json()["posts"]]

    assert TestClient(alice.app).get("/api/blog").status_code == 401
    publish("summary.s1", "v1", "global")
    assert posts(alice) == []
    publish("blog", "v1", "global")
    assert posts(bob) == [(pid, "blog", "v1")]
    publish("blog.v3", "v10", "user:alice")
    publish("blog.v3", "v2", "global")
    assert posts(alice) == [(pid, "blog.v3", "v10")]
    assert posts(bob) == [(pid, "blog.v3", "v2")]
    cache.invalidate(c, "revision", "v10")
    assert posts(alice) == posts(bob) == [(pid, "blog.v3", "v2")]


@pytest.mark.skipif(not os.getenv("RIS_TEST_BLOG_LIBRARY"), reason="requires local V3 corpus and Chrome")
def test_illustrated_library_in_browser(dsn):
    """Exercise the real assets and public analyses using an isolated account and disposable DB."""
    import secrets
    import socket
    import threading
    import time

    import uvicorn

    from ris.common.paths import data_dir
    from ris.modelarch.netron_render import PipeCDP, chrome
    from ris.online import cache, library
    from ris.online.app import create_app
    from ris.online.jobs import identity

    password = secrets.token_urlsafe()
    originals = library.illustrated(data_dir())
    assert len(originals) == 5
    with db.connect(dsn, autocommit=True) as dest, db.connect() as source:
        auth.create_user(dest, "tester", "Tester", password)
        auth.grant_role(dest, "tester", "engineer")
        posts = library.posts(source, ["global"])
        for post in reversed(posts):
            pid = post["paper_id"]
            dest.execute("INSERT INTO papers(paper_id,title) VALUES (%s,%s)", (pid, post["title"]))
            for row in source.execute("""SELECT cache_identity,content FROM artifacts WHERE paper_id=%s
                                      AND scope='global' AND invalidated_utc IS NULL AND kind IN ('blog','blog.v3')
                                      ORDER BY created_utc""", (pid,)):
                cache.publish(dest, row["cache_identity"], row["content"], scope="global", paper_id=pid,
                              created_by="tester")
        print(len(posts), "distinct papers,", sum(p["kind"] == "blog.v3" for p in posts), "V3")
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        app = create_app(worker=False, dsn=dsn)
        web = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=web.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        b = PipeCDP(chrome())

        def wait(expr, seconds=10):
            for _ in range(seconds * 10):
                if b.eval(expr):
                    return
                time.sleep(.1)
            pytest.fail(expr + " " + str(b.eval("document.body.innerText.slice(0,200)")))

        try:
            b.open(base + "/studio/#/arch")
            wait("!!document.querySelector('#login')")
            b.eval("document.querySelector('#u').value='tester';document.querySelector('#p').value="
                   + json.dumps(password) + ";document.querySelector('#login').requestSubmit()")
            wait(f"document.querySelectorAll('.arch-card').length==={len(posts)}")
            wait("document.querySelector('.arch-preview')?.naturalWidth>0")
            print(b.eval("document.querySelector('#view .notice').innerText"))
            if out := os.getenv("RIS_TEST_STUDIO_SCREENSHOT"):
                import base64
                from pathlib import Path

                Path(out).write_bytes(base64.b64decode(b.send("Page.captureScreenshot", {"format": "png"})["data"]))
            b.eval("location.hash='#/figures'")
            wait("document.querySelector('.fig-window img')?.naturalWidth>0")
            assert b.eval("document.querySelector('.fig-window img').src.startsWith(location.origin+'/fig/')")
            b.eval("location.hash='#/blog'")
            wait(f"document.querySelectorAll('.post').length === {len(posts)}")
            wait("document.querySelectorAll('.post img').length===5 && "
                 "[...document.querySelectorAll('.post img')].every(i=>i.naturalWidth)")
            if out := os.getenv("RIS_TEST_LIBRARY_SCREENSHOT"):
                import base64
                from pathlib import Path

                Path(out).write_bytes(base64.b64decode(b.send("Page.captureScreenshot", {"format": "png"})["data"]))
            b.eval("document.querySelector('#filter').value='2005.12872';document.querySelector('#filter').oninput()")
            wait("document.querySelectorAll('.post').length===1")
            b.eval("document.querySelector('.post').click()")
            wait("document.querySelector('.originals a')?.href.endsWith('/2005.12872')")
            for pid, orig in originals.items():
                aid = orig["aid"]
                b.eval(f"location.hash='#/blog/arxiv:{aid}'")
                wait(f"document.querySelector('.originals a')?.href.endsWith('/{aid}')")
                wait("document.querySelectorAll('#tab h3').length===19 && "
                     "[...document.querySelectorAll('#tab img')].every(i=>i.naturalWidth)")
                expected = [f["image"] for f in library.illustrated(data_dir(), pid)[pid]["figures"]]
                actual = b.eval("[...document.querySelectorAll('.originals img')].map(i=>i.src.split('/').pop())")
                assert actual == expected
                print(pid, orig["revision"], len(actual), "original images")
            assert sum(o["count"] for o in originals.values()) == 44
            b.eval("document.querySelector('.originals a').click()")
            wait("document.querySelectorAll('.paper-figure img').length>0")
            b.eval("location.hash='#/blog'")
            wait(f"document.querySelectorAll('.post').length === {len(posts)}")
            pid = "arxiv:9999.12345"
            dest.execute("INSERT INTO papers(paper_id,title) VALUES (%s,'New analysis')", (pid,))
            cache.publish(dest, identity("blog.v3", pid, "v1"), {}, scope="global", paper_id=pid, created_by="tester")
            wait(f"document.querySelectorAll('.post').length === {len(posts)+1}", 25)
            b.eval("[...document.querySelectorAll('.post')].find(a=>a.querySelector('.chip').textContent==='V2').click()")
            wait("document.querySelectorAll('#tab section').length>0")
            b.eval("location.href='/workspace'")
            wait("document.querySelectorAll('nav button').length>=4")
            b.eval("document.querySelectorAll('nav button')[3].click()")
            wait(f"document.querySelectorAll('.post').length === {len(posts)+1}")
            print("Original explainer, Studio and Workspace links, title filter, automatic addition and V2 passed")
            b.eval("location.href='/studio/#/arch'")
            wait(f"document.querySelectorAll('.arch-card').length==={len(posts)+1}")
            wait("document.querySelector('.arch-preview')?.naturalWidth>0")
            print(b.eval("document.querySelector('#view .notice').innerText"))
            b.eval("document.querySelector('#arch-filter').value='graph';document.querySelector('#arch-filter').onchange()")
            assert b.eval("document.querySelectorAll('.arch-card').length") == 5
            b.eval("location.hash='#/figures/2207.07039/2005.12872'")
            wait("document.querySelectorAll('.fig-window img').length===2 && "
                 "[...document.querySelectorAll('.fig-window img')].every(i=>i.naturalWidth>0)")
            assert b.eval("document.querySelector('.fig-window img').src.includes('/fig/')") is True
            print(b.eval("document.querySelector('#fig-count').innerText"))
            b.eval("location.hash='#/figures/2502.05465'")
            wait("document.querySelector('.fig-detail')?.innerText.includes('Caption only')")
            assert b.eval("document.querySelector('.fig-stage').hidden")
            cache.publish(dest, identity("blog.v3", pid, "v2"),
                          {"blocks": [{"figures": [{"caption": "New figure"}]}]},
                          scope="global", paper_id=pid, created_by="tester")
            wait("!!document.querySelector('#paper-a option[value=\"9999.12345\"]')", 27)
            assert b.eval("document.querySelector('#paper-a').value") == "2502.05465"
            print("Diagram preview, graph filter, comparison, caption-only and automatic refresh passed")
        finally:
            b.close()
            web.should_exit = True
            thread.join(5)
            sock.close()


def test_studio_collection_access_and_revision(env, dsn):
    from ris.online import cache
    from ris.online.app import create_app
    from ris.online.jobs import identity

    alice, bob, c, _ = env
    path = "/studio/api/collection"
    assert bob.get(path).status_code == 404
    auth.grant_role(c, "alice", "engineer")
    assert alice.get(path).status_code == 404  # outside the Studio host list
    pid = "arxiv:1234.56789"
    c.execute("INSERT INTO papers(paper_id,title) VALUES (%s,'Example')", (pid,))

    def add(kind, rev, scope, captions):
        cache.publish(c, identity(kind, pid, rev), {"blocks": [{"figures": [{"caption": x} for x in captions]}]},
                      scope=scope, paper_id=pid, created_by="alice", deps=[("revision", rev)])

    with TestClient(create_app(worker=False, dsn=dsn, studio_hosts=("testclient",))) as local:
        assert local.get(path).status_code == 401
        local.cookies.update(alice.cookies)
        add("blog", "v1", "global", ["A", "B"])
        add("blog.v3", "v1", "global", ["A"])
        add("blog.v3", "v3", "user:bob", ["Private"])
        assert [f["caption"] for f in local.get(path).json()[0]["figures"]] == ["A", "B"]
        add("blog.v3", "v2", "global", ["New", "New"])
        assert [f["caption"] for f in local.get(path).json()[0]["figures"]] == ["New"]
        cache.invalidate(c, "revision", "v2")
        assert local.get(path).json()[0]["revision"] == "v1"


def test_desktop_catalog_visibility(env):
    from ris.online import cache
    from ris.online.jobs import identity

    alice, bob, c, _ = env
    pid = "arxiv:1234.56789"
    c.execute("INSERT INTO papers(paper_id,title,abstract,abstract_scope) VALUES (%s,'Test','private','user:alice')",
              (pid,))
    assert TestClient(alice.app).get("/api/catalog").status_code == 401
    cache.publish(c, identity("blog.v3", pid, "v1"), {}, scope="user:alice", paper_id=pid, created_by="alice")
    assert alice.get("/api/catalog").json()[0]["analysed"]
    assert bob.get("/api/catalog").json() == []
    c.execute("INSERT INTO provider_records(provider,provider_id,paper_id,scope,payload) VALUES ('arxiv',%s,%s,'global','{}')",
              (pid, pid))
    assert not bob.get("/api/catalog").json()[0]["analysed"]
    assert bob.get("/api/papers/" + pid).json()["abstract"] is None


@pytest.mark.skipif(not os.getenv("RIS_TEST_DESKTOP"), reason="requires Mac desktop and built RIS resources")
def test_mac_desktop(dsn, tmp_path):
    """Run the native window against public data with a disposable local account and database."""
    import secrets
    import socket
    import subprocess
    import threading

    import uvicorn

    from ris.online import cache, library
    from ris.online.app import create_app

    exe = tmp_path / "check"
    subprocess.run(["swiftc", "-swift-version", "5", "-D", "CHECK", "desktop/main.swift",
                    "desktop/Check.swift", "-o", str(exe)], check=True)
    password = secrets.token_hex(18)
    with db.connect(dsn, autocommit=True) as dest, db.connect() as source:
        auth.create_user(dest, "desktop_test", "Desktop Test", password)
        auth.grant_role(dest, "desktop_test", "engineer")
        posts = library.posts(source, ["global"])
        papers = source.execute("""SELECT paper_id,title FROM papers WHERE paper_id IN
                                 (SELECT paper_id FROM provider_records WHERE scope='global')""").fetchall()
        for p in papers:
            pid = p["paper_id"]
            dest.execute("INSERT INTO papers(paper_id,title) VALUES (%s,%s)", (pid, p["title"]))
            dest.execute("INSERT INTO provider_records(provider,provider_id,paper_id,payload) VALUES ('test',%s,%s,'{}')",
                         (pid, pid))
        for row in source.execute("""SELECT paper_id,cache_identity,content FROM artifacts WHERE scope='global'
                                  AND invalidated_utc IS NULL AND kind IN ('blog','blog.v3') ORDER BY created_utc"""):
            cache.publish(dest, row["cache_identity"], row["content"], scope="global", paper_id=row["paper_id"],
                          created_by="desktop_test")
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        web = uvicorn.Server(uvicorn.Config(create_app(worker=False, dsn=dsn), log_level="error"))
        thread = threading.Thread(target=web.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            print(len(papers), "catalog entries,", len(posts), "blogs")
            subprocess.run([str(exe), str(sock.getsockname()[1]), str(len(papers)), str(len(posts))],
                           input=password+"\n", text=True, check=True, timeout=85)
        finally:
            web.should_exit = True
            thread.join(5)
            sock.close()
