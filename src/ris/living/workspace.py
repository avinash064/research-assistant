"""Research Workspace routes, served inside RIS Online behind its login (P7.24).

The workspace used to be a separate single-user server unlocked by a local key. It now mounts into RIS Online, so one
account and one session open search, shared memory and the workspace. Everything a user writes here (preferences,
bookmarks, reading progress, subscriptions, book and update requests) belongs to that user and is private by default:
book jobs are deduplicated by the controller, so access is a per-user grant kept by the ``Store`` (PostgreSQL in RIS
Online). The Engineering Console stays a separate, read-only, loopback-only service; this module only links to it.

Every ``/api/workspace/*`` route relies on RIS Online's guard for authentication, CSRF and rate limits, and reads the
user from ``request.state.user``. Edition files are not under ``/api``, so ``read_edition`` authenticates itself.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Protocol

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

from ris.living.reader import ReaderSpec, chapter
from ris.living.compiler import ORDER, SPECS, Selection, controller, plan
from ris.living.discovery import FIELDS, PreferenceChanges, Preferences, feed, history, norm, snapshot

STATIC = Path(__file__).parent
LOCK = threading.Lock()
BOOK = re.compile(r"J-[0-9a-f]{16}")
CANDIDATE = re.compile(r"candidate-[a-f0-9]{64}")
REFERENCE = re.compile(r"reference-0[3-9]")  # visible only to users granted the edition
# Generated book pages run sandboxed with no scripts and no forms. They keep their own origin (allow-same-origin):
# edition files sit behind the login, and a page with an opaque origin would make every figure request cross-site,
# so the SameSite=Strict session cookie would be withheld. Same origin without scripts cannot read or act as the user.
EDITION_CSP = ("sandbox allow-same-origin allow-popups allow-popups-to-escape-sandbox; default-src 'none'; "
               "img-src 'self' data:; style-src 'self' 'unsafe-inline'; font-src 'self'; frame-ancestors 'none'")


class Store(Protocol):
    """Per-user workspace data. RIS Online implements it on PostgreSQL (``ris.online.workspace_store``)."""

    def enrich_reader(self, ctx) -> None: ...

    def reader_sources(self, user: str, papers: list[str]) -> list[dict]: ...

    def preferences(self, user: str) -> Preferences: ...

    def save_preferences(self, user: str, p: Preferences) -> Preferences: ...

    def patch_preferences(self, user: str, patch: PreferenceChanges) -> Preferences: ...

    def grant(self, user: str, job: str, kind: str, *, base: str | None = None, origin: str = "request") -> None: ...

    def visible(self, user: str) -> set[str]: ...

    def session_user(self, request: Request) -> str | None: ...

    def roles(self, user: str) -> set[str]: ...

    def subscribers(self) -> list[tuple[str, Preferences]]: ...


def drain(c, store):
    kinds = ["living_book", "living_patch", "library_book"]
    if store is not None:
        from ris.living.reader import render

        def deep_book(ctx):
            store.enrich_reader(ctx)
            return render(ctx)

        c.register("deep_book", deep_book)
        kinds.append("deep_book")
    c.run_until_idle(kinds)


def run_jobs(store=None):
    with LOCK:
        c = controller()
        try:
            drain(c, store)
        finally:
            c.db.close()


def check_subscriptions(data: Path, store: Store, today=None, run: bool = True) -> list[tuple[str, str]]:
    """One subscription pass. Each user's subscriptions count only for books that user can see; at most one update
    per book and period is queued (``subscriptions.enqueue``). Every subscriber who can see a book is then granted
    the subscription updates of that book, whoever's pass queued them, and the queue is run unless ``run`` is
    false. Returns the new (user, job) grants."""
    from ris.living.subscriptions import enqueue

    granted: list[tuple[str, str]] = []
    with LOCK:
        c = controller()
        try:
            subs = store.subscribers()
            for user, profile in subs:
                mine = sorted(set(profile.subscriptions) & store.visible(user))
                if mine:
                    enqueue(data, c, today=today, profile=profile.model_copy(update={"subscriptions": mine}))
            for user, profile in subs:
                seen = store.visible(user)
                for base in sorted(set(profile.subscriptions) & seen):
                    rows = c.db.execute(
                        "SELECT job_id FROM jobs WHERE kind='living_patch' AND idempotency_key LIKE ?",
                        (f"subscription:{base}:%",),
                    ).fetchall()
                    for (job,) in (tuple(r) for r in rows):
                        if job not in seen:
                            store.grant(user, job, "living_patch", base=base, origin="subscription")
                            granted.append((user, job))
            if run:
                drain(c, store)
        finally:
            c.db.close()
    return granted


def poll_subscriptions(data: Path, store: Store, stop: threading.Event, every: float = 1800, extra=None) -> None:
    """Every ``every`` seconds: book subscriptions, then ``extra`` (RIS Online passes its paper-revision check)."""
    while not stop.is_set():
        for step in (lambda: check_subscriptions(data, store), extra):
            if step is None:
                continue
            try:
                step()
            except Exception as exc:  # a provider or build failure must not stop the server
                logging.warning("Subscription check deferred (%s)", type(exc).__name__)
        stop.wait(every)


def _reference_file(folder: Path, path: str) -> Path | None:
    if not (path.startswith("_book/") or path == "_build/pdf/book.pdf"
            or re.fullmatch(r"_build/epub/[^/]+[.]epub", path)):
        return None
    file = folder / path
    # Reject traversal and symlink aliases, including links to another edition.
    if folder.is_symlink() or file.resolve() != folder.resolve() / path or not file.is_file():
        return None
    return file


def book_history(data: Path, seen: set[str]) -> list[dict]:
    """Combine granted workflow jobs and standalone editions without scanning other users' books."""
    items = []
    c = controller()
    try:
        for job in seen:
            if REFERENCE.fullmatch(job):
                folder = data / "editions" / job
                files = {"html": "_book/index.html", "pdf": "_build/pdf/book.pdf"}
                for epub in sorted((folder / "_build/epub").glob("*.epub")):
                    path = epub.relative_to(folder).as_posix()
                    if _reference_file(folder, path):
                        files["epub"] = path
                        break
                outputs = {k: {"file": path} for k, path in files.items() if _reference_file(folder, path)}
                if outputs:
                    stamp = max((folder / v["file"]).stat().st_mtime for v in outputs.values())
                    items.append(dict(job=job, kind="reference", state="SUCCEEDED",
                                      updated=datetime.fromtimestamp(stamp, UTC).isoformat(),
                                      result=dict(job=job, title="Transformer detectors, from paper to graph",
                                                  outputs=outputs)))
            elif BOOK.fullmatch(job):
                row = c.db.execute(
                    "SELECT kind,state,updated_utc,payload,result,checkpoint FROM jobs WHERE job_id=? "
                    "AND kind IN ('living_book','living_patch','library_book','deep_book')", (job,)
                ).fetchone()
                if row:
                    kind, state, updated, payload, result, checkpoint = row
                    args = json.loads(payload)
                    items.append(dict(job=job, kind=kind, state=state, updated=updated,
                                      progress=json.loads(checkpoint) if kind == "deep_book" and checkpoint else None,
                                      policy=(args.get("spec") or {}).get("policy"),
                                      topic=args.get("topic"), base=args.get("base"), arxiv_id=args.get("arxiv_id"),
                                      result=json.loads(result) if result else None))
    finally:
        c.db.close()
    return sorted(items, key=lambda x: (x["updated"], x["job"]), reverse=True)


def _edition_visible(store: Store, user: str, edition: str) -> bool:
    seen = store.visible(user)
    if edition in seen:
        return True
    if CANDIDATE.fullmatch(edition):  # an update draft is visible to whoever can see the update job that made it
        c = controller()
        try:
            rows = c.db.execute(
                "SELECT job_id, result FROM jobs WHERE kind='living_patch' AND state='SUCCEEDED' AND result LIKE ?",
                (f'%"{edition}"%',),
            ).fetchall()
        finally:
            c.db.close()
        return any(r[0] in seen and json.loads(r[1]).get("job") == edition for r in rows)
    return False


def _netron_links(html: str, console: str) -> str:
    """Book pages link Netron as ``./netron/index.html?url=/models/...``. Point both at the Studio: a separate one
    (``http://127.0.0.1:<port>``) or the one mounted in this app (``/studio``), where the model URL needs the prefix."""
    html = re.sub(r'href="(?:\.)?/netron/', f'href="{console}/netron/', html)
    if console.startswith("/"):
        html = html.replace("url=%2Fmodels%2F", "url=" + console.replace("/", "%2F") + "%2Fmodels%2F")
    return html


def router(data: Path, store: Store, console: str) -> APIRouter:
    r = APIRouter()

    def me(request: Request) -> str:
        return request.state.user  # set by RIS Online's guard for every /api/ route

    @r.get("/workspace", include_in_schema=False)
    def page():
        return FileResponse(STATIC / "workspace.html")

    @r.get("/workspace/assets/{name}", include_in_schema=False)
    def assets(name: str):
        if name not in {"workspace.css", "workspace.js"}:
            raise HTTPException(404)
        return FileResponse(STATIC / name)

    @r.get("/api/workspace/home")
    def home(request: Request):
        return dict(
            user=me(request),
            fields=FIELDS,
            gemini=bool(store.roles(me(request)) & {"engineer", "gemini"}),
            profile=store.preferences(me(request)),
            studio=console if "engineer" in store.roles(me(request)) else None,  # the Studio, for engineers only
            papers={m: dict(title=SPECS[m]["label"], id=SPECS[m]["arxiv_id"]) for m in ORDER},
            selection=Selection(),
        )

    @r.put("/api/workspace/preferences")
    def save(p: Preferences, request: Request):
        return store.save_preferences(me(request), p)

    @r.patch("/api/workspace/preferences")
    def change(patch: PreferenceChanges, request: Request):
        return store.patch_preferences(me(request), patch)

    @r.get("/api/workspace/bookmarks")
    def bookmarks(request: Request):
        keys = set(store.preferences(me(request)).bookmarks)
        return {row["paper_key"]: row["title"] for row in snapshot(data) if row["paper_key"] in keys}

    @r.post("/api/workspace/refresh")
    def refresh(cadence: str):
        if cadence not in ("daily", "weekly"):
            raise HTTPException(422)
        from ris.living.refresh import refresh_listing

        result = refresh_listing(data, cadence, date.today())
        if result["state"] != "SUCCEEDED":
            raise HTTPException(503, "Feed provider unavailable. Saved listings are still available.")
        return result

    @r.get("/api/workspace/feed")
    def listing(request: Request, cadence: str = "weekly"):
        if cadence not in ("daily", "weekly"):
            raise HTTPException(422)
        return feed(
            [x for x in snapshot(data) if x["source"] == "hf_" + cadence],
            store.preferences(me(request)),
            cadence,
        )

    @r.post("/api/workspace/history-search")
    def lookup(args: dict[str, str]):
        if args.get("source") not in ("openalex", "arxiv") or not 1 <= len(args.get("query", "")) <= 160:
            raise HTTPException(422)
        try:
            return history(args["query"], args["source"])
        except Exception:
            raise HTTPException(502, "Historical service unavailable. Local snapshot is unchanged.") from None

    @r.post("/api/workspace/assistant")
    def answer(args: dict[str, str]):
        words = {w for w in norm(args.get("query", "")).split() if len(w) > 2}
        g = json.loads((data / "knowledge/detectors.json").read_text())
        passages = []
        for eid, ev in g["evidence"].items():
            for sent in re.split(r"(?<=[.?])\s+", ev["content"]):
                hits = len(words & set(norm(sent).split()))
                if hits and 30 < len(sent) < 550:
                    passages.append((hits, eid, sent, ev["source_uri"] + "#page=" + str(ev["locator"]["page"])))
        return sorted(passages, reverse=True)[:5]

    def chapters_for(user, spec):
        if spec.policy == "HYBRID" and not store.roles(user) & {"engineer", "gemini"}:
            raise HTTPException(403, "Gemini analysis requires an engineer account.")
        rows = store.reader_sources(user, spec.papers)
        if [r["paper_id"] for r in rows] != spec.papers:
            raise HTTPException(404, "A selected paper is unavailable. Refresh your library.")
        return [chapter(row, spec) for row in rows]

    @r.post("/api/workspace/reader/plan")
    def preview_reader(spec: ReaderSpec, request: Request):
        return [dict(title=ch["title"], abstract=bool(ch["abstract"]), notes=len(ch["notes"]),
                     figures=sum(not im["architecture"] for im in ch["images"]),
                     architecture=sum(im["architecture"] for im in ch["images"]))
                for ch in chapters_for(me(request), spec)]

    def queue_reader(spec, user, bg, previous=None):
        payload = dict(topic=spec.topic, spec=spec.model_dump(), chapters=chapters_for(user, spec))
        if spec.deep:
            payload.update(requested_by=user, previous=previous)
        c = controller()
        try:
            jid = c.submit("deep_book" if spec.deep else "library_book", payload,
                           max_attempts=1 if spec.deep else 2)
        finally:
            c.db.close()
        store.grant(user, jid, "living_book")
        if spec.deep:
            bg.add_task(run_jobs, store)
        else:
            bg.add_task(run_jobs)
        return {"job": jid}

    @r.post("/api/workspace/reader/books")
    def submit_reader(spec: ReaderSpec, request: Request, bg: BackgroundTasks):
        return queue_reader(spec, me(request), bg)

    @r.post("/api/workspace/reader/{job}/retry")
    def retry_reader(job: str, request: Request, bg: BackgroundTasks):
        user = me(request)
        if job not in store.visible(user):
            raise HTTPException(404)
        c = controller()
        try:
            row = c.db.execute("SELECT state,payload FROM jobs WHERE job_id=? AND kind='deep_book'", (job,)).fetchone()
        finally:
            c.db.close()
        if not row:
            raise HTTPException(404)
        if row[0] in {"PENDING", "RUNNING"}:
            raise HTTPException(409, "This draft is still building.")
        return queue_reader(ReaderSpec.model_validate(json.loads(row[1])["spec"]), user, bg, job)

    @r.post("/api/workspace/plan")
    def preview(selection: Selection):
        return plan(selection)

    @r.post("/api/workspace/books")
    def submit(selection: Selection, request: Request, bg: BackgroundTasks):
        c = controller()
        try:
            jid = c.submit("living_book", selection.model_dump(), max_attempts=2)
        finally:
            c.db.close()
        store.grant(me(request), jid, "living_book")
        bg.add_task(run_jobs)
        return {"job": jid}

    @r.post("/api/workspace/updates")
    def request_update(args: dict[str, str], request: Request, bg: BackgroundTasks):
        from ris.living.updates import digest

        base, aid = args.get("base", ""), args.get("arxiv_id", "")
        if not BOOK.fullmatch(base) or not re.fullmatch(r"\d{4}\.\d{4,5}", aid):
            raise HTTPException(422)
        path = data / "editions" / base / "manifest.json"
        if base not in store.visible(me(request)) or not path.exists():
            raise HTTPException(404)
        manifest = json.loads(path.read_text())
        if "papers" in manifest:
            raise HTTPException(422, "Use the library generator to revise a reading collection.")
        payload = dict(base=base, arxiv_id=aid, base_digest=digest(manifest))
        c = controller()
        try:
            jid = c.submit("living_patch", payload, max_attempts=2)
        finally:
            c.db.close()
        store.grant(me(request), jid, "living_patch", base=base)
        bg.add_task(run_jobs)
        return {"job": jid}

    @r.get("/api/workspace/books")
    def editions(request: Request):
        return book_history(data, store.visible(me(request)))

    @r.post("/api/workspace/books/{job}/rebuild")
    def rebuild(job: str, request: Request, bg: BackgroundTasks):
        user = me(request)
        if not BOOK.fullmatch(job) or job not in store.visible(user):
            raise HTTPException(404)
        c = controller()
        try:
            row = c.db.execute("SELECT state,payload FROM jobs WHERE job_id=? AND kind='living_book'",
                               (job,)).fetchone()
            if not row:
                raise HTTPException(404)
            if row[0] in {"PENDING", "RUNNING"}:
                raise HTTPException(409, "This draft is still building.")
            args = json.loads(row[1])
            args.pop("compiler_version", None)
            try:
                spec = Selection.model_validate(args)
            except ValueError:
                raise HTTPException(422, "Please review these settings in Custom Book Generator.") from None
            # Repeated clicks on the same edition share one successor. Keep the original immutable.
            jid = c.submit("living_book", spec.model_dump(), idempotency_key=f"rebuild:{job}", max_attempts=2)
        finally:
            c.db.close()
        store.grant(user, jid, "living_book")
        bg.add_task(run_jobs)
        return {"job": jid}

    @r.get("/workspace/edition/{job}/{path:path}", include_in_schema=False)
    def read_edition(job: str, path: str, request: Request):
        user = store.session_user(request)
        if not (BOOK.fullmatch(job) or CANDIDATE.fullmatch(job) or REFERENCE.fullmatch(job)):
            raise HTTPException(404)
        if user is None or not _edition_visible(store, user, job):
            raise HTTPException(404)  # the same answer for "absent" and "not yours"
        folder = data / "editions" / job
        if job.startswith("reference-"):
            file = _reference_file(folder, path)
            if file is None:
                raise HTTPException(404)
            if file.suffix == ".html":
                return HTMLResponse(_netron_links(file.read_text(), console))
            return FileResponse(file)
        if not (folder / "manifest.json").is_file():
            raise HTTPException(404)
        manifest = json.loads((folder / "manifest.json").read_text())
        file = (folder / path).resolve()
        if not file.is_file() or not file.is_relative_to(folder.resolve()):
            raise HTTPException(404)
        if file.is_relative_to((folder / "source/_book").resolve()):
            if file.suffix == ".html":
                return HTMLResponse(_netron_links(file.read_text(), console))
            return FileResponse(file)
        if path in [m["file"] for m in manifest["outputs"].values()]:
            return FileResponse(file, filename=file.name)
        raise HTTPException(404)

    return r


def main():
    raise SystemExit(
        "The Research Workspace is part of RIS Online now, behind its login:\n"
        "  python -m ris.online.app serve        # then open http://127.0.0.1:8770/workspace\n"
        "Import the earlier single-user preferences and books once with:\n"
        "  python -m ris.online.app import-workspace <user>"
    )


if __name__ == "__main__":
    main()
