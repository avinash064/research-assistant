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
    monkeypatch.setattr(workspace, "run_jobs", lambda *args: None)  # never build a real book in a unit test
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
        # The overview, from /studio/api. A failed request shows as "<path>: HTTP <code>" (static/app.js); ledger text
        # quoted on the page (a blocker mentioning HTTP 429, say) is not an error.
        wait(f"{view}.length>300 && !/api\\/[\\w\\/.-]*: HTTP [45][0-9][0-9]/.test({view})")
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
        # Plan buttons: every existing plan can be shown again, and the shown one is marked
        shows = b.eval("[...document.querySelectorAll('[data-show]')].map(x=>x.dataset.show)")
        assert "local" in shows, "a Plan C analysis exists, so its button must be there"
        for prov, chip in (("local", "Plan C"), ("local-llm", "Plan L")):
            if prov in shows:
                b.eval(f"document.querySelector('[data-show=\"{prov}\"]').click()")
                wait(f"document.querySelector('.chips').innerText.includes('{chip}')"
                     f" && document.querySelector('[data-show=\"{prov}\"]').className===''")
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
        PgStore(lambda: dest).grant("desktop_test", "reference-08", "reference")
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


def test_workspace_patch_preserves_other_sessions(env):
    alice, bob, _, _ = env
    path = "/api/workspace/preferences"
    key = "arxiv:2203.03605"
    assert alice.patch(path, json={"depth": "advanced"}).status_code == 403
    assert alice.patch(path, headers=W, json={"followed": {key: True}, "topics": ["vision"]}).is_success
    change = {"progress": {key: .5}, "bookmarks": {"arxiv:1234.56789": True}}
    assert alice.patch(path, headers=W, json=change).is_success
    profile = alice.patch(path, headers=W, json={"followed": {"arxiv:2401.12345": True}}).json()
    assert profile["followed"] == [key, "arxiv:2401.12345"]
    assert profile["topics"] == ["vision"] and profile["progress"] == {key: .5}
    assert profile["bookmarks"] == ["arxiv:1234.56789"]
    assert bob.get("/api/workspace/home").json()["profile"]["bookmarks"] == []
    assert alice.patch(path, headers=W, json={"progress": {key: 2}}).status_code == 422
    profile = alice.patch(path, headers=W, json={"followed": {key: False}}).json()
    assert profile["followed"] == ["arxiv:2401.12345"] and profile["progress"][key] == .5


def test_workspace_public_refresh(env, monkeypatch):
    from ris.discovery.hf import HFPapersClient, ListingPage

    alice, bob, _, _ = env
    calls = []

    def listing(self, kind, period, page, limit):
        calls.append((kind, period))
        if kind == "weekly":
            raise RuntimeError("offline")
        items = [{"paper": {"id": "2401.12345", "title": "New entry", "upvotes": 3}}]
        return ListingPage(kind, period, page, limit, "https://huggingface.co/api/daily_papers",
                           json.dumps(items).encode(), items)

    monkeypatch.setattr(HFPapersClient, "page", listing)
    monkeypatch.setattr("ris.living.refresh.time", type("Clock", (), {"time": lambda: 500}))
    path = "/api/workspace/refresh?cadence="
    assert alice.post(path+"daily").status_code == 403
    assert alice.post(path+"bad", headers=W).status_code == 422
    assert alice.post(path+"daily", headers=W).json()["records"] == 1
    assert bob.post(path+"daily").is_success and len(calls) == 1
    assert alice.post(path+"weekly", headers=W).status_code == 503
    item, = alice.get("/api/workspace/feed?cadence=daily").json()
    assert item["title"] == "New entry"
    alice.patch("/api/workspace/preferences", headers=W, json={"bookmarks": {item["paper_key"]: True}})
    assert alice.get("/api/workspace/bookmarks").json() == {item["paper_key"]: "New entry"}
    assert bob.get("/api/workspace/bookmarks").json() == {}


@pytest.mark.skipif(not os.getenv("RIS_TEST_WORKSPACE_SYNC"), reason="requires local Chrome")
def test_workspace_sync_in_browser(env, monkeypatch):
    import socket
    import threading
    import time

    import uvicorn

    from ris.discovery.hf import HFPapersClient, ListingPage
    from ris.modelarch.netron_render import PipeCDP, chrome

    alice, _, conn, _ = env
    auth.grant_role(conn, "alice", "engineer")

    def listing(self, kind, period, page, limit):
        items = [{"paper": {"id": "2401.12345", "title": "A daily listing", "upvotes": 1}}]
        return ListingPage(kind, period, page, limit, "https://huggingface.co/api/daily_papers",
                           json.dumps(items).encode(), items)

    def add(pid, title):
        conn.execute("INSERT INTO papers(paper_id,title) VALUES (%s,%s)", (pid, title))
        conn.execute("INSERT INTO provider_records(provider,provider_id,paper_id,payload) VALUES ('test',%s,%s,'{}')",
                     (pid, pid))

    monkeypatch.setattr(HFPapersClient, "page", listing)
    add("arxiv:2401.12345", "Visible entry")
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    web = uvicorn.Server(uvicorn.Config(alice.app, log_level="error", lifespan="off"))
    thread = threading.Thread(target=web.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    b = PipeCDP(chrome())

    def wait(expr):
        for _ in range(100):
            if b.eval(expr):
                return
            time.sleep(.1)
        pytest.fail(expr + " " + str(b.eval("document.body.innerText.slice(-350)")))

    try:
        b.open(base + "/workspace")
        wait("!!document.querySelector('#login')")
        b.eval("document.querySelector('#u').value='alice';document.querySelector('#p').value='alice-password-123';"
               "document.querySelector('#login').requestSubmit()")
        wait("document.querySelectorAll('nav button').length===10")
        b.eval("document.querySelectorAll('nav button')[2].click()")
        wait("document.querySelector('#total')?.innerText.includes('1 catalog')")
        add("arxiv:2402.12345", "Added in another session")
        path = "/api/workspace/preferences"
        alice.patch(path, headers=W, json={"followed": {"arxiv:2402.12345": True}, "topics": ["other session"]})
        b.eval("window.dispatchEvent(new Event('focus'))")
        wait("document.querySelector('#total')?.innerText.includes('2 catalog') && "
             "document.querySelector('input[value=\"arxiv:2402.12345\"][name=follow]')?.checked")
        b.eval("""(()=>{const el=document.querySelector('[data-paper="arxiv:2402.12345"] [name=progress]');
               el.value='31'; el.dispatchEvent(new Event('change',{bubbles:true}))})()""")
        wait("document.querySelector('#status').innerText.includes('Saved')")
        result = alice.get("/api/workspace/home").json()["profile"]
        assert result["followed"] == ["arxiv:2402.12345"] and result["topics"] == ["other session"]
        assert result["progress"] == {"arxiv:2402.12345": .31}
        b.eval("document.querySelectorAll('nav button')[1].click()")
        wait("document.querySelector('#rows')?.innerText.includes('A daily listing')")
        b.eval("document.querySelector('[data-pin]').click()")
        wait("document.querySelector('[data-pin]')?.innerText.includes('Remove bookmark')")
        assert alice.get("/api/workspace/bookmarks").json() == {"arxiv:2401.12345": "A daily listing"}
        b.eval("document.querySelectorAll('nav button')[9].click()")
        wait("document.querySelector('#books')?.innerText.includes('No editions')")
        job = alice.post("/api/workspace/books", json={}, headers=W).json()["job"]
        b.eval("window.dispatchEvent(new Event('focus'))")
        wait(f"document.querySelector('#books')?.innerText.includes('{job}') && "
             "document.querySelector('#books strong')?.innerText==='PENDING'")
        c = controller()

        def build(ctx):
            _edition(env[3], ctx.job_id)
            return {"job": ctx.job_id, "title": "Ready", "outputs": {"html": {"file": "source/_book/index.html"}}}

        try:
            c.register("living_book", build)
            c.run_until_idle(["living_book"])
            wait("document.querySelector('#books strong')?.innerText==='SUCCEEDED' && !!document.querySelector('#books a')")
            b.eval("document.querySelector('#books summary').click();document.querySelector('#books input').value='2401'")
            b.eval("document.querySelector('#books button').click()")
            wait("document.querySelector('#books strong')?.innerText==='PENDING'")
            c.run_until_idle(["living_book"])
            wait("document.querySelectorAll('#books a').length===2 && document.querySelector('#books details[open] input')?.value==='2401'")
            print("Verified automatic book completion, successor and open form preservation")
        finally:
            c.db.close()
        b.eval("document.querySelectorAll('nav button')[7].click()")
        wait("document.querySelectorAll('#picker input').length===2")
        b.eval("""const field=document.querySelector('#reader select[name=field]');
                  field.value='Custom field';field.dispatchEvent(new Event('change'));
                  document.querySelector('input[name=custom]').value='New discipline';
                  document.querySelectorAll('#picker input').forEach(el=>el.click());
                  document.querySelector('[aria-label="Move down"]').click();
                  document.querySelector('#reader').requestSubmit()""")
        wait("document.querySelectorAll('#plan li').length===2")
        assert b.eval("document.querySelector('#plan li').innerText.includes('Visible entry')") == b.eval(
            "document.querySelector('#chapters span').innerText.includes('Visible entry')")
        b.eval("document.querySelector('#build').click()")
        wait("document.querySelector('#books section')?.innerText.includes('Library collection')")
        c = controller()
        try:
            c.run_until_idle(["library_book"])
            wait("document.querySelector('#books section strong')?.innerText==='SUCCEEDED'")
        finally:
            c.db.close()
        b.eval("document.querySelectorAll('nav button')[7].click();document.querySelector('#modes button:last-child').click()")
        wait("document.querySelectorAll('input[name=papers]').length===5 && !!document.querySelector('#build')")
        print("Verified custom field, chapter ordering, preview, library build and detector controls")
        b.eval("document.querySelectorAll('nav button')[4].click()")
        wait("!!document.querySelector('#arch-filter')")
        print("Workspace sync verified: catalog addition, account follow, progress, refreshed feed, bookmark and Studio")
    finally:
        b.close()
        web.should_exit = True
        thread.join(5)
        sock.close()


def test_book_history_grants_and_retry(env):
    alice, bob, conn, data = env
    root = data / "editions/reference-08"
    epub = root / "_build/epub/Study, One.epub"
    epub.parent.mkdir(parents=True)
    epub.write_bytes(b"study")
    (epub.parent / "other.epub").symlink_to(epub)
    path = "/api/workspace/books"
    PgStore(lambda: conn).grant("alice", root.name, "reference")
    ref, = alice.get(path).json()
    assert ref["result"]["outputs"]["epub"]["file"] == "_build/epub/Study, One.epub"
    url = "/workspace/edition/reference-08/_build/epub/"
    assert alice.get(url + epub.name).content == b"study"
    assert alice.get(url + "other.epub").status_code == bob.get(url + epub.name).status_code == 404
    job = alice.post(path, headers=W, json={}).json()["job"]
    retry = f"{path}/{job}/rebuild"
    assert alice.post(retry, headers=W).status_code == 409
    c = controller()
    try:
        c.register("living_book", lambda ctx: 1 / 0)
        c.run_until_idle()
        assert c.job(job)["state"] == "FAILED"
        assert bob.post(retry, headers=W).status_code == 404
        successor = alice.post(retry, headers=W).json()["job"]
        assert successor != job and alice.post(retry, headers=W).json()["job"] == successor
        assert c.job(successor)["state"] == "PENDING"
        assert c.job(job)["state"] == "FAILED"
        assert bob.get(path).json() == []
    finally:
        c.db.close()


def test_library_book_private_snapshot(env):
    alice, bob, conn, data = env
    pid = "arxiv:2401.12345"
    conn.execute("""INSERT INTO papers(paper_id,title,abstract,abstract_scope)
                    VALUES (%s,'A <script>title</script>', 'Private abstract','user:alice')""", (pid,))
    conn.execute("""INSERT INTO provider_records(provider,provider_id,paper_id,payload,scope)
                    VALUES ('test',%s,%s,'{}','user:alice')""", (pid, pid))
    path = "/api/workspace/reader/"
    spec = dict(field="Physics", topic="Waves", papers=[pid], formats=["html"])
    assert bob.post(path+"books", headers=W, json=spec).status_code == 404
    assert alice.post(path+"plan", headers=W, json=spec).json()[0]["abstract"]
    assert alice.post(path+"plan", headers=W, json=dict(spec, papers=[pid, pid])).status_code == 422
    job = alice.post(path+"books", headers=W, json=spec).json()["job"]
    c = controller()
    try:
        assert c.run_until_idle(["library_book"]) == 1
        assert c.job(job)["state"] == "SUCCEEDED"
    finally:
        c.db.close()
    page = f"/workspace/edition/{job}/source/_book/index.html"
    assert bob.get(page).status_code == 404
    html = alice.get(page).text
    assert "Physics" in html and "Private abstract" in html and "&lt;script&gt;" in html
    conn.execute("UPDATE provider_records SET scope='global' WHERE paper_id=%s", (pid,))
    assert not bob.post(path+"plan", headers=W, json=spec).json()[0]["abstract"]
    assert bob.post(path+"books", headers=W, json=spec).json()["job"] != job
    assert bob.get(page).status_code == 404


@pytest.mark.skipif(not os.getenv("RIS_TEST_DESKTOP"), reason="requires local Chrome and Quarto")
def test_library_book_formats(tmp_path, monkeypatch):
    import hashlib
    import zipfile
    from types import SimpleNamespace

    from PIL import Image

    from ris.living.reader import ReaderSpec, chapter, image_path, render

    monkeypatch.setenv("RIS_DATA_DIR", str(tmp_path))
    sample = tmp_path / "figure.png"
    Image.new("RGB", (96, 64), "teal").save(sample)
    sha = hashlib.sha256(sample.read_bytes()).hexdigest()
    image_path(sha).parent.mkdir(parents=True)
    sample.rename(image_path(sha))
    row = dict(paper_id="test", title="Analysis", authors=["Example"], published=None, abstract="A",
               revision="v1", blocks=[dict(id="arch_figures", figures=[
                   dict(image=sha, kind="architecture", caption="Original <diagram>", attribution="Author")
               ])])
    spec = ReaderSpec(field="Custom", topic="Book", papers=["test"], formats=["html", "epub", "pdf"], figures=False)
    ch = chapter(row, spec)
    assert ch["images"][0]["architecture"]
    assert not chapter(row, spec.model_copy(update={"architecture": False}))["images"]
    result = render(SimpleNamespace(job_id="sample", heartbeat=lambda: None,
                                    payload=dict(spec=spec.model_dump(), chapters=[ch])))
    paths = {k: tmp_path / "editions/sample" / v["file"] for k, v in result["outputs"].items()}
    assert "Original &lt;diagram&gt;" in paths["html"].read_text()
    assert paths["pdf"].read_bytes().startswith(b"%PDF")
    with zipfile.ZipFile(paths["epub"]) as epub:
        assert any(name.endswith(".png") for name in epub.namelist())


def test_current_revision_survives_v1_rebuild(env):
    from ris.online import blog_acceptance, cache

    _, _, conn, _ = env
    pid = "arxiv:2310.02743"
    conn.execute("INSERT INTO papers(paper_id,title) VALUES (%s,'Test')", (pid,))
    for rev in ["v2", "v10", "v1"]:
        ident = dict(paper_id=pid, revision=rev, kind="blog.v3", provider="local")
        cache.publish(conn, ident, {"revision": rev, "blocks": []}, scope="global", paper_id=pid, created_by="alice")
    assert blog_acceptance._latest(conn, pid, "blog.v3", "local")["content"]["revision"] == "v10"
    assert blog_acceptance._latest(conn, pid, "blog.v3", "local", "v2")["content"]["revision"] == "v2"
    assert PgStore(lambda: conn).reader_sources("alice", [pid])[0]["revision"] == "v10"


def test_uncached_plan_l_unavailable(env, monkeypatch):
    from ris.llm import engine
    from ris.online.jobs import AnalysisService

    _, _, conn, data = env
    monkeypatch.setattr(engine, "ensure_running", lambda: False)
    svc = AnalysisService(data)
    job = svc.request(conn, "alice", "arxiv:2401.00001", "blog.v3", plan="l", revision="v2")
    assert job["cache"] == "miss" and job["fallback"] == "plan_l_unavailable"
    assert svc.controller().job(job["job_id"])["payload"]["plan"] == "c"


def test_deep_book_quota_and_cache(env, monkeypatch):
    from types import SimpleNamespace

    from ris.llm import engine
    from ris.online import book_analysis as ba

    alice, bob, conn, _ = env
    store = PgStore(lambda: conn)
    auth.grant_role(conn, "alice", "engineer")
    pids = ["doi:10.1111/abc", "doi:10.1111/def", "internal:private"]
    phrase = "the model learns from annotated examples"
    for i, pid in enumerate(pids):
        scope = "user:alice" if i == 2 else "global"
        conn.execute("INSERT INTO papers(paper_id,title,abstract,abstract_scope) VALUES (%s,%s,%s,%s)",
                     (pid, "Private name", "Private data" if i == 2 else f"Here {phrase} in the dataset. " * 3, scope))
        conn.execute("INSERT INTO provider_records(provider,provider_id,paper_id,payload,scope) VALUES ('openalex',%s,%s,'{}',%s)",
                     (pid, pid, scope))
    spec = dict(deep=True, field="Private field", topic="Private topic", papers=pids, formats=["html"])
    attempts = []
    monkeypatch.setenv("GEMINI_API_KEY", "test-only")
    monkeypatch.setattr(ba, "local_identity", lambda: dict(model="test"))

    def unavailable(*args):
        attempts.append("gemini")
        raise ba.ProviderError("HTTP 429")

    def local(system, prompt, **kwargs):
        assert "Private" not in prompt
        attempts.append("local")
        point = dict(heading="Method", explanation="The examples provide supervision.", section="S0", phrase=phrase)
        points = [point, dict(point, phrase="an invented citation does not match"), dict(point, explanation="Score 99.34")]
        return SimpleNamespace(text=json.dumps(dict(points=points)), finish_reason="STOP", input_tokens=100, output_tokens=50)

    monkeypatch.setattr(ba.GeminiText, "count_tokens", unavailable)
    monkeypatch.setattr(engine, "provider", lambda: SimpleNamespace(generate=local, http=SimpleNamespace(close=lambda: None)))
    path = "/api/workspace/reader/"
    assert bob.post(path+"books", headers=W, json=spec).status_code == 403
    assert alice.post(path+"plan", headers=W, json=spec).status_code == 200
    assert not attempts
    job = alice.post(path+"books", headers=W, json=spec).json()["job"]
    c = controller()
    try:
        workspace.drain(c, store)
        result = c.job(job)
        assert result["state"] == "SUCCEEDED", result["error"]
        assert attempts == ["gemini", "local", "local"]
        assert [r["points"] for r in result["result"]["coverage"]] == [1, 1, 0]
        assert bob.post(path+job+"/retry", headers=W).status_code == 404
        again = alice.post(path+job+"/retry", headers=W).json()["job"]
        workspace.drain(c, store)
        assert again != job and c.job(again)["result"]["coverage"][0]["status"] == "Cached Plan L"
        assert attempts == ["gemini", "local", "local"]
        html = alice.get(f"/workspace/edition/{job}/source/_book/index.html").text
        assert "Plan L" in html and phrase in html and "99.34" not in html
    finally:
        c.db.close()


@pytest.mark.skipif(not os.getenv("RIS_TEST_DEEP_LOCAL"), reason="requires local Plan L server and public DETR sections")
def test_uncached_local_chapter(dsn, monkeypatch, tmp_path):
    from ris.llm import engine
    from ris.online import book_analysis as ba

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert engine.running()
    pid = "arxiv:2005.12872"
    with db.connect() as src, db.connect(dsn, autocommit=True) as conn:
        rows = src.execute("""SELECT ord,title,body,kind FROM sections WHERE scope='global' AND retained
                              AND paper_id=%s AND revision='v3' ORDER BY ord""", (pid,)).fetchall()
        passages = ba.select([{**r, "body": r["body"][:1400]} for r in rows[:4]])
        assert passages
        auth.create_user(conn, "local_test", "Test", uuid.uuid4().hex)
        conn.execute("INSERT INTO papers(paper_id,title) VALUES (%s, 'DETR')", (pid,))
        args = (conn, "local_test", "J-0000000000000000", pid, "v3", passages, None)
        result, status, _ = ba.explain(*args)
        assert status.startswith("Plan L") and result["points"], status
        assert ba.explain(*args)[1] == "Cached Plan L"
        print("Fresh local analysis and reuse", result["model"], len(result["points"]), "matched points")
