"""RIS Online: the authenticated, search-first research workspace (P7.18).

Run:
  python -m ris.online.app adduser <user_id> "<Display Name>"      # password from RIS_NEW_PASSWORD or a prompt
  python -m ris.online.app addteam <team_id> "<Team name>" <user_id>
  python -m ris.online.app serve [--host 127.0.0.1] [--port 8770] [--studio-port PORT]   # PORT: a separate ris studio
  python -m ris.online.app import-workspace <user_id>             # once: earlier single-user workspace -> this account
  python -m ris.online.app grant-role <user_id> engineer          # may open the Studio (/studio); revoke-role undoes it
  python -m ris.online.app set-limit <user_id> <n|default>         # daily analysis limit (default 30); engineers: #/limits

One login opens search, shared memory, the Research Workspace (``/workspace``, P7.24) and, for engineers on this
machine, the read-only Studio (``/studio``, P7.25). ``ris up`` starts the database and this app together.

Binds to 127.0.0.1 unless ``--host`` is given (for example a LAN or Tailscale address). Being on that network grants
nothing: every API route except ``/api/login`` requires a token (``Authorization: Bearer`` or the HttpOnly session
cookie). Cookie-authenticated writes must carry ``X-RIS-Request: 1`` (browsers cannot add it cross-site). The
Studio (Engineering Console) stays private inside the package: it needs a login, the engineer role and a client on
this machine, and it is read-only. ``ris studio`` still serves it alone on loopback, for the qualification tools.
"""
from __future__ import annotations

import re
import json
from ris.artifacts.papers import object_path
import sys
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from ris.common.paths import data_dir
from ris.living import workspace
from ris.online import arch, auth, library, retrieval, studio_collection
from ris.online.jobs import KINDS, AnalysisService
from ris.online.search import results, search_and_record
from ris.online.workspace_store import PgStore
from ris.online import assistant
from ris.scimem import db

STATIC = Path(__file__).parent / "static"
COOKIE = "ris_session"
SHA = re.compile(r"^[0-9a-f]{64}$")
PAPER = re.compile(r"^(arxiv|doi|openalex|s2):[\w./:-]{1,200}$")


MAX_BODY = 65536
LOOPBACK = ("127.0.0.1", "::1")
# The Studio's own page: its client escapes every API value; inline style attributes are part of its layout.
STUDIO_CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
              "frame-src 'self'; frame-ancestors 'self'; base-uri 'none'; object-src 'none'")
# Quarto books inside the Studio quote paper text: no scripts or forms, framed only by the Studio.
STUDIO_BOOK_CSP = workspace.EDITION_CSP.replace("frame-ancestors 'none'", "frame-ancestors 'self'")


# A request that passed through a proxy (Tailscale Serve, or any other) is never "this machine", whatever address
# it arrives from: these headers mark it. Forging one can only take privileges away.
PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-forwarded-port", "forwarded",
                 "x-real-ip", "tailscale-user-login", "tailscale-user-name", "tailscale-user-profile-pic",
                 "tailscale-headers-info", "tailscale-app-capabilities")


def _in_studio(path: str) -> bool:
    return path == "/studio" or path.startswith("/studio/")


def _arch_redirect(path: str, query: str) -> str | None:
    """Netron and model links that point into the Studio (older blogs, book pages), for readers who cannot open the
    Studio: the same files from the readers' /arch routes."""
    if not path.startswith(("/studio/netron/", "/studio/models/")):
        return None
    query = query.replace("%2Fstudio%2Fmodels%2F", "%2Farch%2Fmodels%2F").replace("url=/studio/models/",
                                                                                  "url=/arch/models/")
    return "/arch" + path[len("/studio"):] + (f"?{query}" if query else "")


_LOCAL_PATH_MODEL = re.compile(r"^local:(/[^@]*)@(\w*)$")


def model_label(generator: str) -> str:
    """Explanations made before 2026-12-16 name the local model by its folder (``local:/Users/…/models--org--Name/
    snapshots/<rev>@<rev12>``). Show the model's name instead: ``local:Name@<rev12>``. Other labels are unchanged."""
    m = _LOCAL_PATH_MODEL.match(generator)
    if not m:
        return generator
    parts = [x for x in m.group(1).split("/") if x]
    name = next((x.split("--")[-1] for x in parts if x.startswith("models--")), None)
    if name is None:  # an external folder such as …/models/org/Name/<rev>: the part before the revision folder
        name = parts[-2] if len(parts) >= 2 and re.fullmatch(r"[0-9a-f]{3,40}", parts[-1]) else parts[-1]
    return f"local:{name}@{m.group(2)}"


def tidy_labels(value):
    """Apply model_label to every ``generator`` field in an artifact's content."""
    if isinstance(value, list):
        return [tidy_labels(x) for x in value]
    if isinstance(value, dict):
        return {k: (model_label(v) if k == "generator" and isinstance(v, str) else tidy_labels(v))
                for k, v in value.items()}
    return value


def reader_safe(value):
    """Keep engineering metadata and historical model paths off the remote reader."""
    if isinstance(value, list):
        return [reader_safe(x) for x in value]
    if isinstance(value, dict):
        return {k: reader_safe(v) for k, v in value.items()
                if k not in {"local_image", "local_path", "model_path", "error", "traceback"}}
    if isinstance(value, str) and any(x in value for x in ("/Users/", "/Volumes/", "/private/tmp/")):
        return "Local resource"
    return value


def create_app(*, worker: bool = True, dsn: str | None = None, subscriptions: bool = False,
               studio_port: int | None = None, studio_hosts: tuple[str, ...] = LOOPBACK, remote: bool = False,
               allowed_hosts: tuple[str, ...] | None = None, migrate: bool = True) -> FastAPI:
    """One package (P7.25): search, shared memory, the Research Workspace and the Studio (Engineering Console, at
    /studio) behind one login. ``worker`` runs the shared analysis worker; ``subscriptions`` runs the workspace's
    30-minute book subscription check (only the serving process should). The Studio opens only for accounts with
    the engineer role, from ``studio_hosts`` (this machine), and is read-only. ``studio_port`` links to a separate
    ``ris studio`` instead of mounting it.

    ``remote=True`` is the research gateway for other devices (TS02; served on its own port behind Tailscale Serve).
    There nothing is "this machine", whatever address or header a request carries: no Studio, no admin pages or
    model loading, allowlisted Gemini, no figures licensed for reading on this Mac only, and accounts have no engineer role.
    Readers get Netron, exported graphs and Architecture IR from /arch instead. ``allowed_hosts`` limits the Host
    header (the Mac's tailnet name and loopback)."""
    svc = AnalysisService(dsn=dsn)
    if remote:
        studio_port = None
    console = "/arch" if remote else (f"http://127.0.0.1:{studio_port}" if studio_port else "/studio")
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
        if migrate:
            c = db.connect(dsn)
            db.migrate(c)
            c.close()
        t = threading.Thread(target=svc.work, args=(stop,), name="ris-online-worker", daemon=True) if worker else None
        if t:
            t.start()
        if subscriptions:
            from ris.artifacts import papers
            if papers.configured():
                threading.Thread(target=papers.sync, args=(stop, dsn), name="ris-paper-snapshot", daemon=True).start()
            from ris.online import updates

            threading.Thread(target=workspace.poll_subscriptions, args=(data_dir(), store, stop),
                             kwargs={"extra": lambda: updates.check(conn(), svc)},
                             name="ris-workspace-subscriptions", daemon=True).start()
        yield
        stop.set()

    app = FastAPI(title="RIS Online", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    store = PgStore(conn)
    if remote:  # Plan A is a separate capability. Never project the engineer role onto this listener.
        all_roles = store.roles
        def remote_roles(u):
            granted = all_roles(u)
            result = granted - {"engineer"}
            try:
                allowed = json.loads((data_dir() / "online/remote-gemini.json").read_text())
            except (OSError, ValueError):
                allowed = []
            if "engineer" in granted and isinstance(allowed, list) and u in allowed:
                result.add("gemini")
            return result
        store.roles = remote_roles

    def is_local(request: Request) -> bool:
        """This machine: a loopback (studio_hosts) client on the local listener, with no proxy headers."""
        if remote or request.client is None or request.client.host not in studio_hosts:
            return False
        return not any(h in request.headers for h in PROXY_HEADERS)

    def roles(u: str) -> set[str]:
        return store.roles(u)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        if request.method != "GET" and int(request.headers.get("content-length") or 0) > MAX_BODY:
            return JSONResponse({"error": "request too large"}, status_code=413)
        if remote and _in_studio(path):  # the Studio does not exist here; its Netron links lead to /arch
            target = _arch_redirect(path, request.url.query)
            return RedirectResponse(target, status_code=307) if target else \
                JSONResponse({"error": "not found"}, status_code=404)
        if _in_studio(path) and not studio_port:
            header = request.headers.get("authorization", "")
            bearer = header[7:] if header.lower().startswith("bearer ") else None
            u = auth.authenticate(conn(), bearer or request.cookies.get(COOKIE))
            if u is None:
                if request.method == "GET" and path in ("/studio", "/studio/"):
                    return RedirectResponse("/?next=studio", status_code=303)
                return JSONResponse({"error": "authentication required"}, status_code=401)
            if not is_local(request) or "engineer" not in roles(u):
                target = _arch_redirect(path, request.url.query)
                if target:
                    return RedirectResponse(target, status_code=307)
                return JSONResponse({"error": "not found"}, status_code=404)  # the same answer as for no Studio
            if request.method not in ("GET", "HEAD"):
                return JSONResponse({"error": "the Studio is read-only"}, status_code=405)
            if path.startswith("/studio/api/") and not limiter.allow(u):
                return JSONResponse({"error": "rate limit: 120 requests per minute"}, status_code=429)
            request.state.user = u
        elif path.startswith("/arch/"):  # Netron, exported graphs and Architecture IR: any signed-in reader
            header = request.headers.get("authorization", "")
            bearer = header[7:] if header.lower().startswith("bearer ") else None
            user = auth.authenticate(conn(), bearer or request.cookies.get(COOKIE))
            if user is None:
                return JSONResponse({"error": "authentication required"}, status_code=401)
            if request.method not in ("GET", "HEAD"):
                return JSONResponse({"error": "read-only"}, status_code=405)
            if not limiter.allow(user):
                return JSONResponse({"error": "rate limit: 120 requests per minute"}, status_code=429)
            request.state.user = user
        elif path.startswith("/api/") and path != "/api/login":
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
        if _in_studio(path):
            # Netron's own policy is set by the Studio; its books and its page get theirs here. Framing stays
            # within this origin (the Studio frames Netron, the blueprint and the sample book).
            if path.startswith(("/studio/book/", "/studio/arch-book/")):
                resp.headers["Content-Security-Policy"] = STUDIO_BOOK_CSP
            elif "content-security-policy" not in resp.headers and \
                    resp.headers.get("content-type", "").startswith("text/html"):
                resp.headers["Content-Security-Policy"] = STUDIO_CSP
            resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        elif path.startswith("/arch/netron/"):  # the pinned Netron: fetches from this origin only
            from ris.api.studio import NETRON_CSP

            resp.headers["Content-Security-Policy"] = NETRON_CSP
            resp.headers["X-Frame-Options"] = "SAMEORIGIN"
            if path in ("/arch/netron/", "/arch/netron/index.html"):  # skips Netron's consent dialog and lookup
                resp.headers.append("Set-Cookie", "consent=ris-local; Path=/arch/netron; SameSite=Strict")
        elif path.startswith("/workspace/edition/"):  # generated book pages: sandboxed, no scripts
            resp.headers["Content-Security-Policy"] = workspace.EDITION_CSP
            resp.headers["X-Frame-Options"] = "DENY"
        else:
            resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self'; "
                                                       "script-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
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
        resp.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=auth.TOKEN_HOURS * 3600,
                        secure=remote)  # the remote gateway is reached only over Tailscale Serve's HTTPS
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
                "daily_analyses": auth.daily_limit(conn(), u), "roles": sorted(roles(u)),
                "remote": remote}

    def admin(request: Request) -> str:  # engineers on this machine manage limits; anyone else gets "not found"
        u = user(request)
        if not is_local(request) or "engineer" not in roles(u):
            raise HTTPException(404, "not found")
        return u

    # ---------------------------------------------------------------- local models (Plan L): engineers on this Mac
    model_task: dict = {}  # the one load or download in progress: {key, variant, state, error}

    def _run_model(key: str, variant: str | None, download: bool) -> None:
        from ris.llm import engine

        try:
            model_task.update(state="downloading" if download else "loading")
            engine.start(key, variant, download=download)
            model_task.update(state="ready")
        except BaseException as exc:  # noqa: BLE001 - SystemExit from the engine carries the reason
            model_task.update(state="failed", error=str(exc) or type(exc).__name__)

    def _model_busy() -> bool:
        return model_task.get("state") in ("downloading", "loading")

    @app.get("/api/admin/models")
    def models(request: Request):
        admin(request)
        from ris.llm import catalog, engine

        st = engine.running()
        from ris.artifacts.papers import health
        return {"storage": health(), "registry": engine.registry(), "machine": catalog.machine(), "running": st and {k: st.get(k) for k in
                                                                  ("model_key", "variant", "runtime", "quantization")},
                "task": dict(model_task), "downloads": catalog.progress(),
                "models": [{**e, "variants": [{k: v for k, v in x.items() if k != "files"} for x in e["variants"]],
                            "draft": e.get("draft") and {k: v for k, v in e["draft"].items() if k != "files"}}
                           for e in catalog.catalog()]}

    @app.post("/api/admin/models/load")
    async def load_model(request: Request):
        admin(request)
        from ris.llm import catalog

        body = await request.json()
        key, variant = str(body.get("key", ""))[:80], body.get("variant")
        try:
            entry, v = catalog.find(key, variant)
        except KeyError as exc:
            raise HTTPException(400, str(exc)) from None
        if _model_busy():
            raise HTTPException(409, "another model is being loaded or downloaded")
        if not v["installed"]:  # never download without the user's answer: the page asks which variant
            return JSONResponse({"needs_download": True, "key": key, "chosen": v["id"], "name": entry["name"],
                                 "repo": entry["repo"], "runtime": entry["runtime"],
                                 "options": [{k: x[k] for k in ("id", "kind", "bytes", "download_bytes", "fit",
                                                                "suggested")} for x in entry["variants"]]},
                                status_code=409)
        model_task.clear()
        model_task.update(key=key, variant=v["id"], state="loading")
        threading.Thread(target=_run_model, args=(key, v["id"], False), daemon=True).start()
        return {"status": "loading", "key": key, "variant": v["id"]}

    @app.post("/api/admin/models/download")
    async def download_model(request: Request):
        admin(request)
        from ris.llm import catalog

        body = await request.json()
        if body.get("approve") is not True:
            raise HTTPException(400, "a download needs approve: true after the size has been shown")
        key, variant = str(body.get("key", ""))[:80], str(body.get("variant", ""))[:40]
        try:
            _, v = catalog.find(key, variant)
        except KeyError as exc:
            raise HTTPException(400, str(exc)) from None
        if not v["fit"]["ok"] and not v["installed"]:
            raise HTTPException(400, f"{variant} does not fit this Mac: {'; '.join(v['fit']['reasons'])}")
        if _model_busy():
            raise HTTPException(409, "another model is being loaded or downloaded")
        model_task.clear()
        model_task.update(key=key, variant=variant, state="downloading", bytes=v["download_bytes"])
        threading.Thread(target=_run_model, args=(key, variant, True), daemon=True).start()
        return {"status": "downloading", "key": key, "variant": variant, "bytes": v["download_bytes"]}

    @app.post("/api/admin/models/stop")
    def stop_model(request: Request):
        admin(request)
        from ris.llm import engine

        engine.stop()
        return {"status": "stopped"}

    @app.get("/api/admin/limits")
    def limits(request: Request):
        admin(request)
        c = conn()
        rows = c.execute("""SELECT user_id, display_name, daily_analyses, disabled FROM users
                            WHERE password_hash <> '!' ORDER BY user_id""").fetchall()
        return {"default": auth.DAILY_ANALYSES, "max": auth.MAX_DAILY_ANALYSES,
                "users": [{"user": r["user_id"], "name": r["display_name"], "disabled": r["disabled"],
                           "limit": r["daily_analyses"], "used_today": auth.analyses_today(c, r["user_id"])}
                          for r in rows]}

    @app.put("/api/admin/limits/{target}")
    async def set_limit(target: str, request: Request):
        admin(request)
        body = await request.json()
        try:
            auth.set_daily_limit(conn(), target[:64], body.get("limit"))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return {"user": target, "limit": auth.daily_limit(conn(), target)}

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

    def local_studio(request, u):
        return not studio_port and is_local(request) and "engineer" in roles(u)

    if not studio_port and not remote:
        @app.get("/studio/api/collection")
        def studio_papers(request: Request):
            c = conn()
            papers = studio_collection.collection(c, db.visible_scopes(c, user(request)))
            return JSONResponse(jsonable_encoder(papers), headers={"Cache-Control": "private, no-store"})

    @app.get("/api/blog")
    def blog_library(request: Request):
        u, c = user(request), conn()
        rows = library.posts(c, db.visible_scopes(c, u))
        local = library.illustrated(data_dir()) if local_studio(request, u) else {}
        return {"posts": [{**r, "original": local.get(r["paper_id"])} for r in rows]}

    @app.get("/api/catalog")
    def catalog(request: Request):
        c = conn()
        scopes = db.visible_scopes(c, user(request))
        # Include canonical metadata only when the account has a source or a live analysis.
        return c.execute("""
            WITH visible AS (
                SELECT paper_id FROM provider_records WHERE scope = ANY(%s)
                UNION SELECT paper_id FROM artifacts WHERE scope = ANY(%s) AND invalidated_utc IS NULL
            )
            SELECT p.paper_id, p.title, p.published, p.authors,
                EXISTS (SELECT FROM artifacts a WHERE a.paper_id=p.paper_id AND a.scope = ANY(%s)
                        AND a.kind IN ('blog','blog.v3') AND a.invalidated_utc IS NULL) AS analysed
            FROM papers p JOIN visible USING (paper_id)
            ORDER BY analysed DESC, p.published DESC NULLS LAST, p.paper_id
        """, (scopes, scopes, scopes)).fetchall()

    @app.get("/api/papers/{paper_id:path}")
    def paper(paper_id: str, request: Request):
        if not PAPER.match(paper_id):
            raise HTTPException(404, "unknown paper")
        u, c = user(request), conn()
        scopes = db.visible_scopes(c, u)
        if remote and not c.execute("""
                SELECT 1 FROM provider_records WHERE paper_id=%s AND scope=ANY(%s)
                UNION ALL SELECT 1 FROM artifacts WHERE paper_id=%s AND scope=ANY(%s) AND invalidated_utc IS NULL
                LIMIT 1""", (paper_id, scopes, paper_id, scopes)).fetchone():
            raise HTTPException(404, "unknown paper")
        p = c.execute("SELECT paper_id, title, CASE WHEN abstract_scope=ANY(%s) THEN abstract END AS abstract, "
                      "authors, published, venue, links, license_url, retain_bytes "
                      "FROM papers WHERE paper_id=%s", (scopes, paper_id)).fetchone()
        if p is None:
            raise HTTPException(404, "unknown paper")
        arts = c.execute("""SELECT artifact_id, kind, created_utc, generation, cache_identity->>'revision' AS revision,
                                   cache_identity->>'provider' AS provider, cache_identity->>'model' AS model,
                                   cache_identity->>'pipeline' AS pipeline FROM artifacts WHERE paper_id=%s
                            AND scope = ANY(%s) AND invalidated_utc IS NULL AND kind <> 'explanation.unit'
                            ORDER BY kind, created_utc""", (paper_id, scopes)).fetchall()
        original = library.illustrated(data_dir(), paper_id).get(paper_id) if local_studio(request, u) else None
        return {**dict(p), "original": original, "published": str(p["published"] or ""), "artifacts": [dict(a) for a in arts],
                "knowledge": indicators(c, [paper_id], scopes)[paper_id],
                "related": retrieval.related(c, paper_id, scopes)}

    @app.post("/api/papers/{paper_id:path}/analyze")
    async def analyze(paper_id: str, request: Request):
        u, c = user(request), conn()
        body = await request.json()
        kind, plan, revision = body.get("kind", "summary.quick"), body.get("plan", "c"), body.get("revision")
        if kind not in KINDS or not PAPER.match(paper_id) or plan not in ("a", "c", "l") or \
                (revision is not None and not re.fullmatch(r"v\d{1,3}", str(revision))):
            raise HTTPException(400, "bad request")
        if remote and plan == "a" and "gemini" not in roles(u):
            raise HTTPException(403, "Without a remote grant, Plan A is available only on the Mac")
        if remote and not c.execute("""
                SELECT 1 FROM provider_records WHERE paper_id=%s AND scope='global'
                UNION ALL SELECT 1 FROM artifacts WHERE paper_id=%s AND scope='global' AND invalidated_utc IS NULL
                LIMIT 1""", (paper_id, paper_id)).fetchone():
            raise HTTPException(404, "Unknown public paper")
        try:  # on a worker thread with its own connection: starting a local model must not stall other requests
            from starlette.concurrency import run_in_threadpool

            out = await run_in_threadpool(lambda: svc.request(conn(), u, paper_id, kind, plan=plan, revision=revision))
        except auth.BudgetExceeded as exc:  # checked before submission: no job was started
            raise HTTPException(429, str(exc)) from None
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from None
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from None
        return out

    @app.get("/api/jobs/{job_id}")
    def job(job_id: str, request: Request):
        c = conn()
        if not re.fullmatch(r"J-[0-9a-f]{16}", job_id) or not c.execute(
                "SELECT 1 FROM job_requests WHERE job_id=%s AND scope = ANY(%s)",
                (job_id, db.visible_scopes(c, user(request)))).fetchone():
            raise HTTPException(404, "unknown job")
        j = svc.job(job_id)
        if remote:
            if j.get("error"):
                j["error"] = "Analysis unavailable. Retry later."
            usage = (j.get("result") or {}).get("plan_a")
            if usage and usage.get("failed"):
                usage["failed"] = ["Explanation unavailable"] * len(usage["failed"])
        waiting = c.execute("SELECT count(DISTINCT user_id) n FROM job_requests WHERE job_id=%s", (job_id,)).fetchone()
        return {**(reader_safe(j) if remote else j), "requesters": waiting["n"]}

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
        result = {k: row[k] for k in ("artifact_id", "kind", "paper_id", "scope", "content", "generation", "created_utc",
                                     "invalidated_utc", "cache_identity")}
        result["content"] = tidy_labels(result["content"])
        if remote:
            result = reader_safe(result)
        return result

    @app.post("/api/workspace/question")
    def question(q: assistant.Question, request: Request):
        return assistant.answer(store, user(request), q)

    @app.get("/api/retrieve")
    def retrieve(q: str, request: Request):
        if not 2 <= len(q) <= 300:
            raise HTTPException(400, "query must be 2-300 characters")
        u, c = user(request), conn()
        scopes = db.visible_scopes(c, u)
        return {"query": q, "passages": retrieval.hybrid(c, q, scopes), "papers": retrieval.papers_hybrid(c, q, scopes=scopes),
                "note": "From shared memory only; combine with /api/search for newly published literature."}

    @app.get("/fig/{sha}")
    def figure(sha: str, request: Request):
        token = request.cookies.get(COOKIE)
        u = auth.authenticate(conn(), token)
        if u is None or not SHA.match(sha):
            raise HTTPException(404, "not found")
        local = is_local(request)
        keys = ['"image"'] + (['"local_image"'] if local else [])  # local_image: figures licensed for reading here only
        ok = conn().execute("""SELECT 1 FROM artifacts WHERE kind IN ('blog', 'blog.v3') AND scope = ANY(%s)
                               AND invalidated_utc IS NULL
                               AND content::text LIKE ANY(%s) LIMIT 1""",
                            (db.visible_scopes(conn(), u), [f'%{k}: "{sha}"%' for k in keys])).fetchone()
        path = object_path(data_dir() / "artifacts", sha, verify=True)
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

    app.include_router(workspace.router(data_dir(), store, console))
    app.include_router(arch.router(data_dir(), lambda obj: reader_safe(arch.redact_obj(obj))) if remote else arch.router(data_dir()))
    app.mount("/arch/netron", StaticFiles(directory=data_dir() / arch.NETRON_SOURCE, html=True, check_dir=False),
              name="arch-netron")
    if remote and allowed_hosts:
        from starlette.middleware.trustedhost import TrustedHostMiddleware

        app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))
    if not studio_port and not remote:
        from ris.api.studio import create_app as studio_app
        from ris.common.paths import repo_root

        app.mount("/studio", studio_app(repo_root(), data_dir()))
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
    elif cmd in ("grant-role", "revoke-role"):
        c = db.connect(autocommit=True)
        db.migrate(db.connect())
        (auth.grant_role if cmd == "grant-role" else auth.revoke_role)(c, argv[1], argv[2])
        print(f"{argv[1]}: roles {sorted(auth.roles(c, argv[1])) or 'none'}")
    elif cmd == "set-limit":  # set-limit <user_id> <n|default>
        c = db.connect(autocommit=True)
        db.migrate(db.connect())
        auth.set_daily_limit(c, argv[1], None if argv[2] == "default" else int(argv[2]))
        print(f"{argv[1]}: {auth.daily_limit(c, argv[1])} analyses a day")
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
