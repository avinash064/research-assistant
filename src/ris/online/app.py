"""RIS Online: the authenticated, search-first research workspace (P7.18).

Run:
  python -m ris.online.app adduser <user_id> "<Display Name>"      # password from RIS_NEW_PASSWORD or a prompt
  python -m ris.online.app addteam <team_id> "<Team name>" <user_id>
  python -m ris.online.app serve [--host 127.0.0.1] [--port 8770] [--studio-port 8786]
  python -m ris.online.app import-workspace <user_id>             # once: earlier single-user workspace -> this account

One login opens search, shared memory and the Research Workspace (``/workspace``, P7.24).

Binds to 127.0.0.1 unless ``--host`` is given (for example a LAN or Tailscale address). Being on that network grants
nothing: every API route except ``/api/login`` requires a token (``Authorization: Bearer`` or the HttpOnly session
cookie). Cookie-authenticated writes must carry ``X-RIS-Request: 1`` (browsers cannot add it cross-site). The
Engineering Console (``ris studio``) stays a separate, private, loopback-only service.
"""
from __future__ import annotations

import re
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from ris.common.paths import data_dir
from ris.living import workspace
from ris.online import auth, retrieval
from ris.online.workspace_store import PgStore
from ris.online.jobs import KINDS, AnalysisService
from ris.online.search import results, search_and_record
from ris.scimem import db

STATIC = Path(__file__).parent / "static"
COOKIE = "ris_session"
SHA = re.compile(r"^[0-9a-f]{64}$")
PAPER = re.compile(r"^(arxiv|doi|openalex|s2):[\w./:-]{1,200}$")


MAX_BODY = 65536


def create_app(*, worker: bool = True, dsn: str | None = None, subscriptions: bool = False,
               studio_port: int | None = None) -> FastAPI:
    """``worker`` runs the shared analysis worker; ``subscriptions`` runs the workspace's 30-minute book subscription
    check (only the serving process should). ``studio_port`` is where the workspace links to the Engineering Console."""
    import os

    svc = AnalysisService(dsn=dsn)
    studio = studio_port or int(os.getenv("RIS_STUDIO_PORT", "8786"))
    limiter = auth.RateLimiter()
    stop = threading.Event()
    local = threading.local()

    def conn():
        c = getattr(local, "conn", None)
        if c is None or c.closed:
            c = local.conn = db.connect(dsn, autocommit=True)
        return c

    @asynccontextmanager
    async def lifespan(_app):
        c = db.connect(dsn)
        db.migrate(c)
        c.close()
        t = threading.Thread(target=svc.work, args=(stop,), name="ris-online-worker", daemon=True) if worker else None
        if t:
            t.start()
        if subscriptions:
            threading.Thread(target=workspace.poll_subscriptions, args=(data_dir(), store, stop),
                             name="ris-workspace-subscriptions", daemon=True).start()
        yield
        stop.set()

    app = FastAPI(title="RIS Online", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    store = PgStore(conn)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        if request.method != "GET" and int(request.headers.get("content-length") or 0) > MAX_BODY:
            return JSONResponse({"error": "request too large"}, status_code=413)
        if path.startswith("/api/") and path != "/api/login":
            header = request.headers.get("authorization", "")
            bearer = header[7:] if header.lower().startswith("bearer ") else None
            token = bearer or request.cookies.get(COOKIE)
            user = auth.authenticate(conn(), token)
            if user is None:
                return JSONResponse({"error": "authentication required"}, status_code=401)
            if not bearer and request.method != "GET" and request.headers.get("x-ris-request") != "1":
                return JSONResponse({"error": "missing X-RIS-Request header"}, status_code=403)
            if not limiter.allow(user):
                return JSONResponse({"error": "rate limit: 120 requests per minute"}, status_code=429)
            request.state.user = user
        resp = await call_next(request)
        if path.startswith("/workspace/edition/"):  # generated book pages: sandboxed, no scripts
            resp.headers["Content-Security-Policy"] = workspace.EDITION_CSP
        else:
            resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self'; "
                                                       "script-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["X-Frame-Options"] = "DENY"
        if path.startswith(("/api/", "/workspace")):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    def user(request: Request) -> str:
        return request.state.user

    @app.post("/api/login")
    async def login(request: Request):
        body = await request.json()
        token = auth.login(conn(), str(body.get("user", ""))[:64], str(body.get("password", ""))[:256])
        if token is None:
            return JSONResponse({"error": "invalid credentials"}, status_code=401)
        resp = JSONResponse({"token": token, "user": body.get("user")})
        resp.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=auth.TOKEN_HOURS * 3600)
        return resp

    @app.post("/api/logout")
    async def logout(request: Request):
        token = request.cookies.get(COOKIE) or request.headers.get("authorization", "")[7:]
        auth.logout(conn(), token)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE)
        return resp

    @app.get("/api/me")
    def me(request: Request):
        u = user(request)
        return {"user": u, "scopes": db.visible_scopes(conn(), u), "analyses_today": auth.analyses_today(conn(), u),
                "daily_analyses": auth.DAILY_ANALYSES}

    def indicators(c, paper_ids: list[str], scopes: list[str]) -> dict[str, dict]:
        out = {p: {"available": [], "in_progress": False} for p in paper_ids}
        for r in c.execute("""SELECT paper_id, array_agg(DISTINCT kind) AS kinds FROM artifacts
                              WHERE paper_id = ANY(%s) AND scope = ANY(%s) AND invalidated_utc IS NULL GROUP BY 1""",
                           (paper_ids, scopes)):
            out[r["paper_id"]]["available"] = sorted(r["kinds"])
        jobs = svc.controller()
        for pid in paper_ids:
            row = jobs.db.execute("SELECT state FROM jobs WHERE kind=? AND json_extract(payload,'$.paper_id')=? "
                                  "ORDER BY created_utc DESC LIMIT 1", ("v2.analyze", pid)).fetchone()
            out[pid]["in_progress"] = bool(row and row["state"] in ("PENDING", "RUNNING"))
        return out

    @app.post("/api/search")
    async def search(request: Request):
        u = user(request)
        body = await request.json()
        q = str(body.get("query", "")).strip()
        if not 2 <= len(q) <= 300:
            raise HTTPException(400, "query must be 2-300 characters")
        kw = {k: body[k] for k in ("date_from", "date_to", "author") if body.get(k)}
        for k in ("date_from", "date_to"):
            if k in kw and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(kw[k])):
                raise HTTPException(400, f"{k} must be YYYY-MM-DD")
        c = conn()
        rec = search_and_record(c, user_id=u, query=q, limit=int(body.get("limit", 15)), **kw)
        scopes = db.visible_scopes(c, u)
        hits = results(c, rec["search_id"], scopes)
        rec["embedded"] = retrieval.embed_papers(c, [h["paper_id"] for h in hits])
        ind = indicators(c, [h["paper_id"] for h in hits], scopes)
        for h in hits:
            h["published"] = str(h["published"] or "")
            h["knowledge"] = ind[h["paper_id"]]
        return {**rec, "hits": hits}

    @app.get("/api/papers/{paper_id:path}")
    def paper(paper_id: str, request: Request):
        if not PAPER.match(paper_id):
            raise HTTPException(404, "unknown paper")
        u, c = user(request), conn()
        scopes = db.visible_scopes(c, u)
        p = c.execute("SELECT paper_id, title, abstract, authors, published, venue, links, license_url, retain_bytes "
                      "FROM papers WHERE paper_id=%s", (paper_id,)).fetchone()
        if p is None:
            raise HTTPException(404, "unknown paper")
        arts = c.execute("""SELECT artifact_id, kind, created_utc, generation FROM artifacts WHERE paper_id=%s
                            AND scope = ANY(%s) AND invalidated_utc IS NULL ORDER BY kind""", (paper_id, scopes)).fetchall()
        return {**dict(p), "published": str(p["published"] or ""), "artifacts": [dict(a) for a in arts],
                "knowledge": indicators(c, [paper_id], scopes)[paper_id],
                "related": retrieval.related(c, paper_id, scopes)}

    @app.post("/api/papers/{paper_id:path}/analyze")
    async def analyze(paper_id: str, request: Request):
        u, c = user(request), conn()
        body = await request.json()
        kind = body.get("kind", "summary.quick")
        if kind not in KINDS or not PAPER.match(paper_id):
            raise HTTPException(400, "bad request")
        out = svc.request(c, u, paper_id, kind)
        if out["cache"] == "miss" and auth.analyses_today(c, u) > auth.DAILY_ANALYSES:
            raise HTTPException(429, f"daily analysis budget of {auth.DAILY_ANALYSES} reached")
        return out

    @app.get("/api/jobs/{job_id}")
    def job(job_id: str, request: Request):
        c = conn()
        if not re.fullmatch(r"J-[0-9a-f]{16}", job_id) or not c.execute(
                "SELECT 1 FROM job_requests WHERE job_id=%s AND scope = ANY(%s)",
                (job_id, db.visible_scopes(c, user(request)))).fetchone():
            raise HTTPException(404, "unknown job")
        j = svc.job(job_id)
        waiting = c.execute("SELECT count(DISTINCT user_id) n FROM job_requests WHERE job_id=%s", (job_id,)).fetchone()
        return {**j, "requesters": waiting["n"]}

    @app.get("/api/artifacts/{artifact_id}")
    def artifact(artifact_id: str, request: Request):
        u, c = user(request), conn()
        row = c.execute("SELECT * FROM artifacts WHERE artifact_id=%s AND scope = ANY(%s)",
                        (artifact_id, db.visible_scopes(c, u))).fetchone()
        if row is None:
            raise HTTPException(404, "unknown artifact")
        with c.transaction():
            c.execute("INSERT INTO artifact_access(artifact_id, cache_key, user_id, hit) VALUES (%s,%s,%s,true)",
                      (artifact_id, row["cache_key"], u))
        return {k: row[k] for k in ("artifact_id", "kind", "paper_id", "scope", "content", "generation", "created_utc",
                                    "invalidated_utc", "cache_identity")}

    @app.get("/api/retrieve")
    def retrieve(q: str, request: Request):
        if not 2 <= len(q) <= 300:
            raise HTTPException(400, "query must be 2-300 characters")
        u, c = user(request), conn()
        scopes = db.visible_scopes(c, u)
        return {"query": q, "passages": retrieval.hybrid(c, q, scopes), "papers": retrieval.papers_hybrid(c, q),
                "note": "From shared memory only; combine with /api/search for newly published literature."}

    @app.get("/fig/{sha}")
    def figure(sha: str, request: Request):
        token = request.cookies.get(COOKIE)
        u = auth.authenticate(conn(), token)
        if u is None or not SHA.match(sha):
            raise HTTPException(404, "not found")
        ok = conn().execute("""SELECT 1 FROM artifacts WHERE kind='blog' AND scope = ANY(%s) AND invalidated_utc IS NULL
                               AND content::text LIKE %s LIMIT 1""",
                            (db.visible_scopes(conn(), u), f'%"image": "{sha}"%')).fetchone()
        path = data_dir() / "artifacts" / "objects" / sha[:2] / sha[2:4] / sha
        if not ok or not path.is_file():  # only images a visible blog shows, which licenses allowed it to show
            raise HTTPException(404, "not found")
        return FileResponse(path, media_type="image/png" if path.read_bytes()[:4] == b"\x89PNG" else "image/jpeg")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return HTMLResponse((STATIC / "index.html").read_text())

    @app.get("/static/{name}")
    def static(name: str):
        if name not in ("app.js", "style.css"):
            raise HTTPException(404, "not found")
        return FileResponse(STATIC / name, media_type="text/javascript" if name.endswith(".js") else "text/css")

    app.include_router(workspace.router(data_dir(), store, f"http://127.0.0.1:{studio}"))
    return app


def main(argv: list[str] | None = None) -> None:
    import getpass
    import os

    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "serve"
    if cmd == "adduser":
        c = db.connect(autocommit=True)
        pw = os.environ.get("RIS_NEW_PASSWORD") or getpass.getpass("password: ")
        auth.create_user(c, argv[1], argv[2] if len(argv) > 2 else argv[1], pw)
        print(f"created {argv[1]}")
    elif cmd == "addteam":
        auth.add_to_team(db.connect(autocommit=True), argv[1], argv[2], argv[3])
        print(f"{argv[3]} added to {argv[1]}")
    elif cmd == "import-workspace":
        from ris.online.workspace_store import import_legacy

        c = db.connect(autocommit=True)
        db.migrate(db.connect())
        print(import_legacy(c, data_dir(), argv[1]))
    elif cmd == "serve":
        import uvicorn

        host = argv[argv.index("--host") + 1] if "--host" in argv else "127.0.0.1"
        port = int(argv[argv.index("--port") + 1]) if "--port" in argv else 8770
        studio = int(argv[argv.index("--studio-port") + 1]) if "--studio-port" in argv else None
        uvicorn.run(create_app(subscriptions=True, studio_port=studio), host=host, port=port, log_level="warning")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
