"""Separate private workspace. The engineering application never receives a write route."""

import hmac
import json
import os
import re
import secrets
import threading
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from ris.common.io import atomic_write_text
from ris.common.paths import data_dir
from ris.living.compiler import ORDER, SPECS, Selection, controller, plan
from ris.living.discovery import (
    FIELDS,
    Preferences,
    feed,
    history,
    norm,
    preferences,
    snapshot,
)

STATIC = Path(__file__).parent
LOCK = threading.Lock()


def run_jobs():
    with LOCK:
        c = controller()
        try:
            c.run_until_idle(["living_book", "living_patch"])
        finally:
            c.db.close()


def poll_subscriptions():
    from ris.living.subscriptions import enqueue
    import logging
    import time

    while True:
        try:
            with LOCK:
                c = controller()
                try:
                    enqueue(data_dir(), c)
                    c.run_until_idle(["living_book", "living_patch"])
                finally:
                    c.db.close()
        except Exception as exc:
            logging.warning("Subscription check deferred (%s)", type(exc).__name__)
        time.sleep(1800)


def create(data, token, port=8790, studio=8786):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    host = f"127.0.0.1:{port}"
    console = f"http://127.0.0.1:{studio}"
    if len(token) < 32:
        raise ValueError("Short key")

    @app.middleware("http")
    async def local(req: Request, call_next):
        path = req.url.path
        if (
            req.headers.get("host") != host
            or req.headers.get("origin", "http://" + host) != "http://" + host
        ):
            return JSONResponse({"detail": "Loopback origin required"}, 403)
        if path.startswith("/api/") and not hmac.compare_digest(
            req.headers.get("authorization", "").encode(), ("Bearer " + token).encode()
        ):
            return JSONResponse(
                {"detail": "Unlock the workspace with its local key"}, 401
            )
        if req.method != "GET" and (
            not path.startswith("/api/")
            or req.headers.get("content-type") != "application/json"
        ):
            return JSONResponse({"detail": "JSON required"}, 415)
        if int(req.headers.get("content-length") or 0) > 65536:
            return JSONResponse({"detail": "Request too large"}, 413)
        response = await call_next(req)
        response.headers.update(
            {
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
            }
        )
        if path.startswith("/edition/"):
            response.headers["Content-Security-Policy"] = (
                "sandbox allow-popups allow-popups-to-escape-sandbox; default-src 'none'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; font-src 'self'"
            )
        else:
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
            )
        return response

    @app.get("/")
    def page():
        return FileResponse(STATIC / "workspace.html")

    @app.get("/assets/{name}")
    def assets(name: str):
        if name not in {"workspace.css", "workspace.js"}:
            raise HTTPException(404)
        return FileResponse(STATIC / name)

    @app.get("/api/home")
    def home():
        return dict(
            fields=FIELDS,
            profile=preferences(data),
            studio=console,
            papers={
                m: dict(title=SPECS[m]["label"], id=SPECS[m]["arxiv_id"]) for m in ORDER
            },
            selection=Selection(),
        )

    @app.put("/api/preferences")
    def save(p: Preferences):
        return preferences(data, p)

    @app.get("/api/feed")
    def listing(cadence: str = "weekly"):
        if cadence not in ("daily", "weekly"):
            raise HTTPException(422)
        return feed(
            [r for r in snapshot(data) if r["source"] == "hf_" + cadence],
            preferences(data),
            cadence,
        )

    @app.post("/api/history-search")
    def lookup(args: dict[str, str]):
        if (
            args.get("source") not in ("openalex", "arxiv")
            or not 1 <= len(args.get("query", "")) <= 160
        ):
            raise HTTPException(422)
        try:
            return history(args["query"], args["source"])
        except Exception:
            raise HTTPException(
                502, "Historical service unavailable. Local snapshot is unchanged."
            ) from None

    @app.post("/api/assistant")
    def answer(args: dict[str, str]):
        words = {w for w in norm(args.get("query", "")).split() if len(w) > 2}
        g = json.loads((data / "knowledge/detectors.json").read_text())
        passages = []
        for eid, ev in g["evidence"].items():
            for sent in re.split(r"(?<=[.?])\s+", ev["content"]):
                hits = len(words & set(norm(sent).split()))
                if hits and 30 < len(sent) < 550:
                    passages.append(
                        (
                            hits,
                            eid,
                            sent,
                            ev["source_uri"] + "#page=" + str(ev["locator"]["page"]),
                        )
                    )
        return sorted(passages, reverse=True)[:5]

    @app.post("/api/plan")
    def preview(selection: Selection):
        return plan(selection)

    @app.post("/api/books")
    def submit(selection: Selection, bg: BackgroundTasks):
        c = controller()
        try:
            jid = c.submit("living_book", selection.model_dump(), max_attempts=2)
        finally:
            c.db.close()
        bg.add_task(run_jobs)
        return {"job": jid}

    @app.post("/api/updates")
    def request_update(args: dict[str, str], bg: BackgroundTasks):
        from ris.living.updates import digest

        base = args.get("base", "")
        aid = args.get("arxiv_id", "")
        if not re.fullmatch("J-[a-f0-9]{16}", base) or not re.fullmatch(
            r"\d{4}\.\d{4,5}", aid
        ):
            raise HTTPException(422)
        path = data / "editions" / base / "manifest.json"
        if not path.exists():
            raise HTTPException(404)
        payload = dict(
            base=base, arxiv_id=aid, base_digest=digest(json.loads(path.read_text()))
        )
        c = controller()
        try:
            jid = c.submit("living_patch", payload, max_attempts=2)
        finally:
            c.db.close()
        bg.add_task(run_jobs)
        return {"job": jid}

    @app.get("/api/books")
    def editions():
        c = controller()
        try:
            return [
                dict(job=r[0], state=r[1], result=json.loads(r[2]) if r[2] else None)
                for r in c.db.execute(
                    "select job_id,state,result from jobs where kind in ('living_book','living_patch') order by created_utc desc"
                )
            ]
        finally:
            c.db.close()

    @app.get("/edition/{job}/{path:path}")
    def read_edition(job: str, path: str):
        if not re.fullmatch(
            r"(?:J-[0-9a-f]{16}|candidate-[a-f0-9]{64}|reference-0[34])", job
        ):
            raise HTTPException(404)
        folder = data / "editions" / job
        if job.startswith("reference-"):
            if path not in (
                "_book/index.html",
                "_build/pdf/book.pdf",
            ) and not path.startswith("_book/"):
                raise HTTPException(404)
            file = (folder / path).resolve()
            if not file.is_file() or not (
                file.is_relative_to((folder / "_book").resolve())
                or file == folder / "_build/pdf/book.pdf"
            ):
                raise HTTPException(404)
            if file.suffix == ".html":
                from fastapi.responses import HTMLResponse

                return HTMLResponse(
                    file.read_text().replace(
                        'href="./netron/', f'href="{console}/netron/'
                    )
                )
            return FileResponse(file)
        if not (folder / "manifest.json").is_file():
            raise HTTPException(404)
        manifest = json.loads((folder / "manifest.json").read_text())
        file = (folder / path).resolve()
        if not file.is_file() or not file.is_relative_to(folder.resolve()):
            raise HTTPException(404)
        if file.is_relative_to((folder / "source/_book").resolve()):
            if file.suffix == ".html":
                from fastapi.responses import HTMLResponse

                return HTMLResponse(
                    re.sub(
                        r'href="(?:\.)?/netron/',
                        f'href="{console}/netron/',
                        file.read_text(),
                    )
                )
            return FileResponse(file)
        if path in [m["file"] for m in manifest["outputs"].values()]:
            return FileResponse(file, filename=file.name)
        raise HTTPException(404)

    return app


def main():
    import uvicorn

    data = data_dir()
    path = data / "private/workspace.key"
    if not path.exists():
        atomic_write_text(path, secrets.token_urlsafe(32))
    key = path.read_text().strip()
    port = int(os.getenv("RIS_WORKSPACE_PORT", "8790"))
    studio = int(os.getenv("RIS_STUDIO_PORT", "8786"))
    print("Workspace key file", path, flush=True)
    threading.Thread(target=poll_subscriptions, daemon=True).start()
    uvicorn.run(
        create(data, key, port, studio), host="127.0.0.1", port=port, access_log=False
    )


if __name__ == "__main__":
    main()
