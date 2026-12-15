"""V2 shared memory: sections (P2.16), representation (P2.17), exact cache (P4.14), single-flight jobs (P7.17),
authentication and access isolation (P7.16, P7.18). No network; temporary database per test."""
from __future__ import annotations

import io
import os
import tarfile
import threading
import uuid

import pytest

psycopg = pytest.importorskip("psycopg")

from ris.online import auth, cache, representation  # noqa: E402
from ris.online import sections as sec  # noqa: E402
from ris.scimem import db, server  # noqa: E402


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
def conn(dsn):
    c = db.connect(dsn, autocommit=True)
    with c.transaction():
        for u in ("alice", "bob", "carol"):
            c.execute("INSERT INTO users(user_id, display_name, password_hash) VALUES (%s,%s,%s)",
                      (u, u, auth.hash_password(f"{u}-password-123")))
        c.execute("INSERT INTO papers(paper_id, title, abstract) VALUES ('arxiv:2401.00001', 'Sparse Experts', 'x')")
    yield c
    c.close()


TEX = rb"""\documentclass{article}\begin{document}
\begin{abstract}Sparse models are costly to route. We propose a router that balances experts.\end{abstract}
\section{Introduction} However, existing routers fail to balance load across experts in practice today.
In this paper, we propose Balanced Routing, a method that equalises expert load during training.
\section{Method} Our router computes a softmax over experts and keeps the top two per token in every layer.
\begin{equation} g(x) = \mathrm{softmax}(W x) \end{equation}
\section{Experiments} Balanced Routing improves accuracy by 2.1 points on the benchmark over the baseline router.
\section{Limitations} A limitation is that we do not handle more than 64 experts in a single layer yet.
\end{document}"""


def _tar(files):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for n, d in files.items():
            info = tarfile.TarInfo(n)
            info.size = len(d)
            t.addfile(info, io.BytesIO(d))
    return buf.getvalue()


def test_latex_sections_kinds_and_representation_quotes():
    sections, eqs, figs = sec.from_latex(_tar({"main.tex": TEX}))
    assert [s.kind for s in sections] == ["abstract", "introduction", "method", "experiments", "limitations"]
    assert any("softmax" in e["latex"] for e in eqs)
    parsed = sec.Parsed("arxiv:2401.00001", "v1", "latex", "a" * 64, False, None, sections, eqs, figs, [])
    rep = representation.build(parsed, title="Sparse Experts")
    assert rep["contributions"][0]["text"].startswith("We propose a router")      # quoted, not paraphrased
    assert any("2.1 points" in r["text"] for r in rep["results"])
    assert rep["limitations"] and rep["problem"]
    assert all(c["status"] == "author_reported" for c in rep["claims"])
    assert sec.kind_of("4.2 Ablation Studies") == "ablation" and sec.kind_of("Related Work") == "related_work"
    assert not sec.permissive("http://arxiv.org/licenses/nonexclusive-distrib/1.0/")
    assert sec.permissive("http://creativecommons.org/licenses/by/4.0/")


def test_non_retained_sections_keep_index_but_not_text(conn):
    sections, eqs, figs = sec.from_latex(_tar({"main.tex": TEX}))
    parsed = sec.Parsed("arxiv:2401.00001", "v1", "latex", "b" * 64, False, None, sections, eqs, figs, [])
    with conn.transaction():
        sec.store(conn, parsed)
    rows = conn.execute("SELECT body, excerpt, retained, tsv IS NOT NULL AS indexed FROM sections").fetchall()
    assert all(r["body"] == "" and r["excerpt"] and r["retained"] is False and r["indexed"] for r in rows)
    found = conn.execute("SELECT count(*) n FROM sections WHERE tsv @@ websearch_to_tsquery('english', 'balanced load')")
    assert found.fetchone()["n"] >= 1  # searchable although the text itself is not kept


def test_cache_publish_race_scope_and_invalidation(conn):
    ident = {"kind": "summary.quick", "paper_id": "arxiv:2401.00001", "revision": "v1", "pipeline": "p"}
    with conn.transaction():
        rep, created = cache.publish(conn, {**ident, "kind": "representation"}, {"r": 1}, scope="global",
                                     paper_id="arxiv:2401.00001", created_by="alice", deps=[("paper_revision", "arxiv:2401.00001v1")])
        a, c1 = cache.publish(conn, ident, {"s": 1}, scope="global", paper_id="arxiv:2401.00001", created_by="alice",
                              deps=[("artifact", rep["artifact_id"])])
        b, c2 = cache.publish(conn, ident, {"s": 2}, scope="global", paper_id="arxiv:2401.00001", created_by="bob")
        private, _ = cache.publish(conn, {**ident, "kind": "blog"}, {"b": 1}, scope="user:alice",
                                   paper_id="arxiv:2401.00001", created_by="alice")
    assert created and c1 and not c2 and b["artifact_id"] == a["artifact_id"]   # first writer wins
    with conn.transaction():
        assert cache.lookup(conn, ident, db.visible_scopes(conn, "bob"), user_id="bob")["artifact_id"] == a["artifact_id"]
        assert cache.lookup(conn, {**ident, "kind": "blog"}, db.visible_scopes(conn, "bob"), user_id="bob") is None
        assert cache.lookup(conn, {**ident, "kind": "blog"}, db.visible_scopes(conn, "alice"), user_id="alice")
        gone = cache.invalidate(conn, "paper_revision", "arxiv:2401.00001v1")
    assert set(gone) == {rep["artifact_id"], a["artifact_id"]}              # transitive, private blog untouched
    with conn.transaction():
        assert cache.lookup(conn, ident, ["global"]) is None
    assert conn.execute("SELECT count(*) n FROM artifacts").fetchone()["n"] == 3   # history kept
    assert cache.reuse_stats(conn) == {"hits": 2, "misses": 2}


def test_twenty_concurrent_requests_create_one_job(dsn, conn, tmp_path):
    from ris.online.jobs import AnalysisService

    svc = AnalysisService(data=tmp_path, dsn=dsn)
    svc._revisions["arxiv:2401.00001"] = "v1"
    outs, errors = [], []

    def ask(user):
        try:
            c = db.connect(dsn, autocommit=True)
            outs.append(svc.request(c, user, "arxiv:2401.00001", "blog"))
            c.close()
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=ask, args=(("alice", "bob", "carol")[i % 3],)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors and len(outs) == 20
    assert len({o["job_id"] for o in outs}) == 1
    assert conn.execute("SELECT count(DISTINCT user_id) n FROM job_requests").fetchone()["n"] == 3
    with pytest.raises(RuntimeError, match="autocommit"):
        svc.request(db.connect(dsn), "alice", "arxiv:2401.00001", "blog")


def test_passwords_tokens_and_rate_limit(conn):
    assert auth.check_password("alice-password-123", auth.hash_password("alice-password-123"))
    assert not auth.check_password("wrong-password!!", auth.hash_password("alice-password-123"))
    with pytest.raises(ValueError):
        auth.hash_password("short")
    assert auth.login(conn, "alice", "nope-nope-nope") is None and auth.login(conn, "nobody", "x" * 12) is None
    tok = auth.login(conn, "alice", "alice-password-123")
    assert auth.authenticate(conn, tok) == "alice"
    assert conn.execute("SELECT count(*) n FROM api_tokens WHERE token_sha256=%s", (tok,)).fetchone()["n"] == 0  # hashed
    with conn.transaction():
        conn.execute("UPDATE api_tokens SET expires_utc = now() - interval '1 minute'")
    assert auth.authenticate(conn, tok) is None
    rl = auth.RateLimiter(per_minute=3)
    assert [rl.allow("u") for _ in range(4)] == [True, True, True, False]


def test_app_requires_auth_csrf_and_isolates_users(dsn, conn):
    from fastapi.testclient import TestClient

    from ris.online.app import create_app

    with conn.transaction():
        cache.publish(conn, {"kind": "blog", "paper_id": "arxiv:2401.00001", "revision": "v1"},
                      {"blocks": [{"heading": "Original figures", "figures": [{"image": "f" * 64}]}]},
                      scope="user:alice", paper_id="arxiv:2401.00001", created_by="alice")
    aid = conn.execute("SELECT artifact_id FROM artifacts").fetchone()["artifact_id"]
    with TestClient(create_app(worker=False, dsn=dsn)) as client:
        assert client.get("/api/me").status_code == 401
        r = client.post("/api/login", json={"user": "alice", "password": "alice-password-123"})
        assert r.status_code == 200 and "ris_session" in r.cookies
        assert client.get("/api/me").json()["user"] == "alice"
        assert client.post("/api/logout").status_code == 403          # cookie write without X-RIS-Request
        assert client.get(f"/api/artifacts/{aid}").status_code == 200
        bob = TestClient(create_app(worker=False, dsn=dsn))
        tok = bob.post("/api/login", json={"user": "bob", "password": "bob-password-123"}).json()["token"]
        h = {"Authorization": f"Bearer {tok}"}
        assert bob.get(f"/api/artifacts/{aid}", headers=h).status_code == 404   # alice's private artifact
        assert bob.get("/fig/" + "f" * 64, headers=h).status_code == 404
        assert client.get("/").headers["content-security-policy"].startswith("default-src 'self'")


def test_summary_and_blog_keep_sources_apart_and_respect_licenses():
    from ris.online import analysis

    sections, eqs, figs = sec.from_latex(_tar({"main.tex": TEX}))
    parsed = sec.Parsed("arxiv:2401.00001", "v1", "latex", "c" * 64, False, None, sections, eqs, figs,
                        ["https://github.com/example/balanced-routing"])
    rep = representation.build(parsed, title="Sparse Experts")
    s = analysis.summary(rep, {"authors": ["A. Author"]}, depth="quick")
    assert s["generator"] == "plan-c-extractive" and "not verified" in s["notice"]
    assert s["key_idea"][0]["status"] == "author_reported" and s["reported_results"]
    caption_only = [{"caption": "Router diagram", "image": None}]
    b = analysis.blog(rep, {}, figures=caption_only, related=[], license_info={"publication_allowed": False})
    kinds = {blk["kind"] for blk in b["blocks"]}
    assert kinds <= {"author_reported", "ris_structure"} and "verified" not in kinds    # Plan C verifies nothing
    figures = next(blk for blk in b["blocks"] if blk["heading"] == "Original figures")
    assert "does not allow" in figures["note"] and figures["figures"][0]["image"] is None
    graph = next(blk for blk in b["blocks"] if "computational graph" in blk["heading"])
    assert "does not wait" in graph["note"]                      # a missing model export never blocks the blog
    assert b["blocks"][-1]["links"][1]["url"] == "https://github.com/example/balanced-routing"


def test_daily_budget_blocks_new_jobs_before_submission(dsn, conn, tmp_path, monkeypatch):
    from ris.online.jobs import AnalysisService

    svc = AnalysisService(data=tmp_path, dsn=dsn)
    svc._revisions["arxiv:2401.00001"] = "v1"
    monkeypatch.setattr(auth, "analyses_today", lambda c, u: auth.DAILY_ANALYSES)
    with pytest.raises(auth.BudgetExceeded):
        svc.request(conn, "alice", "arxiv:2401.00001", "blog")
    assert sum(svc.controller().counts().values()) == 0  # the refusal started nothing
    assert conn.execute("SELECT count(*) n FROM job_requests").fetchone()["n"] == 0


def test_per_user_daily_limit_set_by_engineers_only(dsn, conn):
    from fastapi.testclient import TestClient

    from ris.online.app import create_app

    assert auth.daily_limit(conn, "alice") == auth.DAILY_ANALYSES
    auth.set_daily_limit(conn, "alice", 5)
    assert auth.daily_limit(conn, "alice") == 5
    for bad in (-1, auth.MAX_DAILY_ANALYSES + 1, 2.5, True, "7"):
        with pytest.raises(ValueError):
            auth.set_daily_limit(conn, "alice", bad)
    with pytest.raises(ValueError, match="unknown user"):
        auth.set_daily_limit(conn, "nobody", 3)
    auth.grant_role(conn, "carol", "engineer")
    with TestClient(create_app(worker=False, dsn=dsn, studio_hosts=("testclient",))) as client:
        def login(u):
            return {"Authorization": "Bearer " + client.post(
                "/api/login", json={"user": u, "password": f"{u}-password-123"}).json()["token"]}
        alice, carol = login("alice"), login("carol")
        assert client.get("/api/me", headers=alice).json()["daily_analyses"] == 5
        assert client.get("/api/admin/limits", headers=alice).status_code == 404          # not an engineer
        assert client.put("/api/admin/limits/alice", json={"limit": 999}, headers=alice).status_code == 404
        rows = {u["user"]: u for u in client.get("/api/admin/limits", headers=carol).json()["users"]}
        assert rows["alice"]["limit"] == 5 and rows["bob"]["limit"] is None
        assert client.put("/api/admin/limits/bob", json={"limit": 0}, headers=carol).json()["limit"] == 0
        assert client.put("/api/admin/limits/alice", json={"limit": None}, headers=carol).json()["limit"] == \
            auth.DAILY_ANALYSES
        assert client.put("/api/admin/limits/bob", json={"limit": -3}, headers=carol).status_code == 400
    with TestClient(create_app(worker=False, dsn=dsn)) as remote:                       # engineer, not local
        tok = remote.post("/api/login", json={"user": "carol", "password": "carol-password-123"}).json()["token"]
        assert remote.get("/api/admin/limits", headers={"Authorization": f"Bearer {tok}"}).status_code == 404


def test_local_only_figures_are_refused_to_other_computers(dsn, conn, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from ris.online import app as online_app

    sha = "e" * 64
    obj = tmp_path / "artifacts" / "objects" / sha[:2] / sha[2:4]
    obj.mkdir(parents=True)
    (obj / sha).write_bytes(b"\x89PNG fake")
    monkeypatch.setattr(online_app, "data_dir", lambda: tmp_path)
    with conn.transaction():
        cache.publish(conn, {"kind": "blog.v3", "paper_id": "arxiv:2401.00001", "revision": "v1"},
                      {"blocks": [{"figures": [{"image": None, "local_image": sha}]}]},
                      scope="global", paper_id="arxiv:2401.00001", created_by="alice")
    for hosts, expected in ((("testclient",), 200), (("127.0.0.1",), 404)):
        with TestClient(online_app.create_app(worker=False, dsn=dsn, studio_hosts=hosts)) as client:
            client.post("/api/login", json={"user": "bob", "password": "bob-password-123"})
            assert client.get(f"/fig/{sha}").status_code == expected


def test_models_page_asks_before_downloading(dsn, conn, monkeypatch):
    from fastapi.testclient import TestClient

    from ris.llm import catalog
    from ris.online.app import create_app

    entry = {"key": "splash:m", "name": "M", "repo": "unsloth/M-GGUF", "runtime": "splash",
             "variants": [{"id": v, "kind": k, "bytes": 1, "download_bytes": 1, "installed": False, "suggested": False,
                           "fit": {"ok": ok, "disk_ok": ok, "memory_ok": ok, "reasons": [] if ok else ["too big"]}}
                          for v, k, ok in (("UD-IQ3_XXS", "quantized", True), ("BF16", "full", False))]}
    monkeypatch.setattr(catalog, "find", lambda key, variant=None, refresh=False: (
        entry, next(v for v in entry["variants"] if v["id"] == (variant or "UD-IQ3_XXS"))))
    started = []
    monkeypatch.setattr("ris.llm.engine.start", lambda *a, **k: started.append((a, k)))
    auth.grant_role(conn, "carol", "engineer")
    with TestClient(create_app(worker=False, dsn=dsn, studio_hosts=("testclient",))) as client:
        def login(u):
            return {"Authorization": "Bearer " + client.post(
                "/api/login", json={"user": u, "password": f"{u}-password-123"}).json()["token"]}
        alice, carol = login("alice"), login("carol")
        assert client.post("/api/admin/models/load", json={"key": "splash:m"}, headers=alice).status_code == 404
        r = client.post("/api/admin/models/load", json={"key": "splash:m"}, headers=carol)
        assert r.status_code == 409 and r.json()["needs_download"] and {o["kind"] for o in r.json()["options"]} == \
            {"quantized", "full"}
        assert client.post("/api/admin/models/download", json={"key": "splash:m", "variant": "UD-IQ3_XXS"},
                           headers=carol).status_code == 400                     # no approval given
        assert client.post("/api/admin/models/download", json={"key": "splash:m", "variant": "BF16", "approve": True},
                           headers=carol).status_code == 400                     # does not fit this Mac
        assert started == []                                                    # nothing loaded or downloaded so far
        r = client.post("/api/admin/models/download", json={"key": "splash:m", "variant": "UD-IQ3_XXS", "approve": True},
                        headers=carol)
        assert r.status_code == 200 and r.json()["status"] == "downloading"
    import time
    for _ in range(50):
        if started:
            break
        time.sleep(0.05)
    assert started == [(("splash:m", "UD-IQ3_XXS"), {"download": True})]


def test_known_revision_answers_without_waiting_for_arxiv(dsn, conn, tmp_path, monkeypatch):
    import threading
    import time

    from ris.online.jobs import AnalysisService

    with conn.transaction():
        conn.execute("INSERT INTO paper_revisions VALUES ('arxiv:2401.00001', 'v2', 'latex', %s, false)", ("b" * 64,))
    svc = AnalysisService(data=tmp_path, dsn=dsn)
    gate, asked = threading.Event(), []

    def slow_arxiv(pid):
        asked.append(pid)
        gate.wait(5)           # arXiv answering slowly
        return "v3"
    monkeypatch.setattr(svc, "_fetch_revision", slow_arxiv)
    t0 = time.monotonic()
    assert svc.revision("arxiv:2401.00001", conn) == "v2"    # shared memory answers at once
    assert time.monotonic() - t0 < 1
    for _ in range(50):
        if asked:
            break
        time.sleep(0.02)
    assert asked == ["arxiv:2401.00001"]                     # arXiv is asked in the background
    gate.set()
    for _ in range(100):
        if svc._revisions["arxiv:2401.00001"] == "v3":
            break
        time.sleep(0.02)
    assert svc.revision("arxiv:2401.00001", conn) == "v3"    # the newer revision is used from then on
