"""RIS Studio: a read-only local dashboard over the Task Ledger, discovery stores and qualification records.

Safety properties (tested in tests/test_studio.py):

* **Read-only.** The ledger opens through ``Ledger.open_readonly`` and every SQLite store opens with ``mode=ro``,
  so the dashboard cannot change state. No endpoint accepts a write method.
* **No arbitrary file access.** Documents are served only from a whitelist built at request time from fixed
  directories. Clients pass opaque ids, never paths. The Quarto book is served by Starlette ``StaticFiles``, which
  rejects path traversal.
* **No secrets.** Provider facts pass through ``redact_obj``; ``.env`` and ``config/local`` are never read.
* **Local only.** ``ris studio`` binds to 127.0.0.1 unless told otherwise.

Blueprint mapping: an early, user-directed slice of P7.03 (FastAPI backend) and P7.04 (dashboard). Publishing,
approvals and job submission stay in the CLI, where they are gated.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ris.common.gitinfo import git_state
from ris.common.redact import redact_obj
from ris.memory.ledger import Ledger, LedgerError
from ris.memory.progress import V1_PHASES, current_phase, gate_status, next_ready, progress

STATIC = Path(__file__).parent / "static"
BLUEPRINT = Path("docs/blueprint/RIS_Engineering_Blueprint_Illustrated.pdf")
DOC_DIRS = {"adr": "docs/adr", "architecture": "docs/architecture", "experiments": "docs/experiments",
            "qualification": "docs/qualification"}
SAMPLE_BOOK = Path("books/sample/_book")
ARCH_BOOK = Path("books/architectures/_book")
NETRON_SOURCE = Path("vendor/src/netron/source")  # pinned clone (ris.qualify.netron_probe), under the data dir
NETRON_CSP = ("default-src 'self'; script-src 'self'; connect-src 'self'; img-src 'self' data: blob:; "
              "style-src 'self' 'unsafe-inline'; worker-src 'self' blob:; frame-ancestors 'self'; base-uri 'none'; "
              "form-action 'none'")
PLAN_TASKS = {
    "A": [("Gemini API", "P0.07", "gemini_api"), ("Gemini Notebook MCP", "P0.14", "notebook_mcp"),
          ("Google Cloud CLI / ADC", None, "gcloud"), ("Gemini docs MCP + skill", None, "gemini_dev_tooling")],
    "B": [("NVIDIA hosted Nemotron", "P0.08", "nvidia_api"), ("AI-Q / NeMo audit", "P0.15", None)],
    "C": [("Hardware and runtime", "P0.04", None), ("Parser baseline (native + Docling)", "P0.10", None),
          ("Quarto sample book", "P0.11", None)],
}


def _ro(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _json(path: Path) -> Any:
    return json.loads(path.read_text()) if path.exists() else None


def _title(md_path: Path) -> str:
    for line in md_path.read_text(errors="replace").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return md_path.stem


def create_app(repo_root: str | Path, data_dir: str | Path | None = None) -> FastAPI:
    root = Path(repo_root).resolve()
    data = Path(data_dir).resolve() if data_dir else root / "var"
    app = FastAPI(title="RIS Studio", version="0.1", docs_url="/api/docs-ui", redoc_url=None)

    def ledger() -> Ledger:
        return Ledger.open_readonly(root)

    def task_brief(t: dict) -> dict:
        return {k: t.get(k) for k in ("task_id", "phase_id", "title", "state", "profiles", "mandatory", "weight",
                                      "blocked_reason", "depends_on", "required_evidence", "owner_role",
                                      "updated_utc")}

    @app.middleware("http")
    async def _headers(request, call_next):
        # Standalone the Studio is served at "/"; inside RIS Online it is mounted at "/studio" (root_path). Read
        # both before routing: entering the /netron mount rewrites root_path in the scope.
        root, full = request.scope.get("root_path", ""), request.scope["path"]
        path = full[len(root):] if root and full.startswith(root) else full
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers.setdefault("Cache-Control", "no-store")
        if path.startswith("/netron/"):
            # docs/architecture/netron-audit.md §4: the browser may fetch only from this origin (no telemetry,
            # ipinfo, GitHub or Hugging Face), and the page may be framed only by RIS Studio.
            resp.headers["Content-Security-Policy"] = NETRON_CSP
            resp.headers["X-Frame-Options"] = "SAMEORIGIN"
            if path in ("/netron/", "/netron/index.html"):
                # A pre-set consent cookie skips the ipinfo.io lookup and the blocking cookie dialog.
                resp.headers.append("Set-Cookie", f"consent=ris-local; Path={root}/netron; SameSite=Strict")
        return resp

    # ------------------------------------------------------------------ ledger
    @app.get("/api/overview")
    def overview() -> dict:
        L = ledger()
        profile = L.meta("active_profile", "C")
        prog = progress(L, profile)
        phases = []
        for ph in V1_PHASES:
            p = prog["phases"].get(ph, {})
            g = gate_status(L, ph, profile)
            phases.append({"phase": ph, "tasks": p.get("tasks", 0), "passed": p.get("passed", 0),
                           "verified_weighted_pct": p.get("verified_weighted_pct", 0.0),
                           "required": g["required"], "not_passed": g["not_passed"],
                           "qualifies": g["qualifies"], "gate_state": g["gate_task_state"]})
        tasks = L.tasks()
        needs_you = [task_brief(t) for t in tasks
                     if "approval" in (t.get("required_evidence") or [])
                     and t["state"] in ("IMPLEMENTED", "VALIDATING", "REVIEW_REQUIRED")]
        blocked = [task_brief(t) for t in tasks if t["state"] == "BLOCKED"]
        active = _json(root / ".agent/sessions/ACTIVE.json")
        gs = git_state(root)
        return {
            "profile": profile,
            "progress": {k: prog[k] for k in ("verification_completion_pct", "implementation_completion_pct",
                                              "production_ready", "tasks_by_state", "basis")},
            "phases": phases, "current_phase": current_phase(L),
            "next_ready": [task_brief(t) for t in next_ready(L, profile)][:8],
            "blocked": blocked, "needs_you": needs_you,
            "proposed_adrs": _proposed_adrs(root),
            "session": {k: active.get(k) for k in ("session_id", "agent", "started_utc")} if active else None,
            "git": {"branch": gs.branch, "commit": (gs.commit or "")[:10], "dirty": gs.dirty} if gs.available else None,
            "open_issues": len(L.issues("open")),
        }

    @app.get("/api/tasks")
    def tasks(phase: str | None = None, state: str | None = None) -> list[dict]:
        return [task_brief(t) for t in ledger().tasks(phase=phase, state=state)]

    @app.get("/api/tasks/{task_id}")
    def task(task_id: str) -> dict:
        L = ledger()
        try:
            t = L.task(task_id)
        except LedgerError:
            raise HTTPException(404, "unknown task") from None
        ev = [{k: e.get(k) for k in ("evidence_id", "kind", "summary", "exit_code", "recorded_utc", "sha256",
                                     "command", "approver", "git_commit")} for e in L.evidence(task_id)]
        events = [dict(r) for r in L.conn.execute(
            "SELECT seq, event_type, prev_state, new_state, ts_utc, reason, session_id FROM events "
            "WHERE task_id=? ORDER BY seq DESC LIMIT 40", (task_id,))]
        return {**t, "evidence": redact_obj(ev), "events": events}

    @app.get("/api/events")
    def events(limit: int = Query(60, ge=1, le=500)) -> list[dict]:
        rows = ledger().conn.execute(
            "SELECT seq, event_type, task_id, prev_state, new_state, ts_utc, reason, session_id FROM events "
            "ORDER BY seq DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]

    @app.get("/api/memory")
    def memory() -> dict:
        L = ledger()
        return redact_obj({"issues": L.issues(None), "failures": L.failures(), "decisions": L.decisions()})

    @app.get("/api/providers")
    def providers() -> dict:
        L = ledger()
        facts = L.facts()
        out = {}
        for plan, rows in PLAN_TASKS.items():
            cards = []
            for name, tid, fact in rows:
                try:
                    t = L.task(tid) if tid else None
                except LedgerError:  # a ledger seeded from another graph
                    t, tid = None, None
                cards.append({"name": name, "task_id": tid, "state": t["state"] if t else None,
                              "blocked_reason": t.get("blocked_reason") if t else None,
                              "fact": facts.get(fact) if fact else None})
            out[plan] = cards
        return redact_obj({"active_profile": L.meta("active_profile", "C"), "plans": out})

    # ------------------------------------------------------------------ discovery
    def discovery_dbs() -> list[Path]:
        found = [data / "ingest.sqlite", *sorted((data / "qualification").glob("*/ingest.sqlite"))]
        return [p for p in found if p.exists()]

    @app.get("/api/discovery/sources")
    def discovery_sources() -> list[dict]:
        out = []
        for i, p in enumerate(discovery_dbs()):
            try:
                with _ro(p) as c:
                    groups = [dict(r) for r in c.execute(
                        "SELECT source, period, COUNT(*) AS n, MAX(observed_utc) AS observed_utc "
                        "FROM discovery_records GROUP BY source, period ORDER BY period DESC")]
            except sqlite3.Error:
                groups = []
            label = "main store" if p.parent == data else f"qualification run {p.parent.name}"
            out.append({"db": i, "label": label, "groups": groups, "records": sum(g["n"] for g in groups)})
        return out

    @app.get("/api/discovery/records")
    def discovery_records(db: int = Query(..., ge=0), source: str | None = None, period: str | None = None,
                          q: str | None = Query(None, max_length=200), limit: int = Query(500, ge=1, le=2000)):
        dbs = discovery_dbs()
        if db >= len(dbs):
            raise HTTPException(404, "unknown discovery store")
        sql = ("SELECT r.source, r.period, r.paper_key, r.title, r.rank, r.upvotes, r.github_repo, r.observed_utc, "
               "p.arxiv_id, p.hf_paper_id FROM discovery_records r LEFT JOIN papers p USING(paper_key) WHERE 1=1")
        args: list[Any] = []
        if source:
            sql += " AND r.source=?"
            args.append(source)
        if period:
            sql += " AND r.period=?"
            args.append(period)
        if q:
            sql += " AND (r.title LIKE ? OR r.paper_key LIKE ?)"
            args += [f"%{q}%", f"%{q}%"]
        sql += " ORDER BY r.period DESC, r.rank IS NULL, r.rank LIMIT ?"
        args.append(limit)
        with _ro(dbs[db]) as c:
            return [dict(r) for r in c.execute(sql, args)]

    # ------------------------------------------------------------------ qualification records
    @app.get("/api/corpus")
    def corpus():
        return _json(root / "docs/qualification/corpus-v1.json") or {}

    @app.get("/api/parser")
    def parser():
        return _json(root / "docs/experiments/parser-baseline-v1.json") or {}

    @app.get("/api/vendor")
    def vendor():
        m = _json(root / "vendor/manifest.json") or {"repositories": []}
        keep = ("url", "role", "status", "license_spdx", "pinned_commit", "latest_release", "profiles", "stars")
        return {"generated_utc": m.get("generated_utc"),
                "repositories": [{k: r.get(k) for k in keep} for r in m.get("repositories", [])]}

    # ------------------------------------------------------------------ paper blog (AI-written, read-only)
    blog_dir = data / "blog" / "posts"

    def blog_index() -> dict[str, Path]:
        return {p.stem: p for p in sorted(blog_dir.glob("*.json"))} if blog_dir.is_dir() else {}

    @app.get("/api/blog")
    def blog() -> dict:
        posts = []
        for pid, p in blog_index().items():
            try:
                r = json.loads(p.read_text())
                posts.append({
                    "id": pid, "headline": r["post"]["headline"], "dek": r["post"]["dek"], "tldr": r["post"]["tldr"],
                    "paper": {k: r["paper"].get(k) for k in ("title", "first_author", "published", "arxiv_id",
                                                              "chapter_hint", "set")},
                    "reading_minutes": r.get("reading_minutes"), "status": r["checks"]["status"],
                    "generated_utc": r["generation"]["generated_utc"]})
            except (ValueError, KeyError, TypeError):
                continue  # a malformed post is skipped, not served
        posts.sort(key=lambda x: x["paper"].get("published") or "", reverse=True)
        return {"posts": posts, "label": "AI-written summaries; numbers checked against the PDF text"}

    @app.get("/api/blog/{post_id}")
    def blog_post(post_id: str) -> dict:
        p = blog_index().get(post_id)
        if p is None:
            raise HTTPException(404, "unknown post")
        return redact_obj(json.loads(p.read_text()))

    # ------------------------------------------------------------------ documents
    def doc_index() -> dict[str, Path]:
        idx = {}
        for group, rel in DOC_DIRS.items():
            for p in sorted((root / rel).glob("*.md")):
                idx[f"{group}:{p.stem}"] = p
        return idx

    @app.get("/api/docs")
    def docs() -> dict:
        items = [{"id": k, "group": k.split(":")[0], "title": _title(p)} for k, p in doc_index().items()]
        return {"docs": items, "blueprint": (root / BLUEPRINT).exists(),
                "book": (root / SAMPLE_BOOK / "index.html").exists()}

    @app.get("/api/docs/{doc_id}")
    def doc(doc_id: str) -> dict:
        p = doc_index().get(doc_id)
        if p is None:
            raise HTTPException(404, "unknown document")
        return {"id": doc_id, "title": _title(p), "markdown": p.read_text(errors="replace")}

    @app.get("/files/blueprint.pdf")
    def blueprint():
        p = root / BLUEPRINT
        if not p.exists():
            raise HTTPException(404, "blueprint not stored")
        return FileResponse(p, media_type="application/pdf")

    # ------------------------------------------------------------------ model architectures (N04)
    def registry() -> dict:
        reg = _json(data / "models" / "registry.json") or {"models": {}}
        return reg if isinstance(reg.get("models"), dict) else {"models": {}}

    def artifact_index() -> dict[str, tuple[dict, Path]]:
        """Opaque artifact id -> (record, path). Only files listed in the registry and inside the data dir."""
        out = {}
        models_dir = (data / "models").resolve()
        for m in registry()["models"].values():
            for a in m.get("artifacts", []):
                p = (data / a["path"]).resolve() if not Path(a["path"]).is_absolute() else Path(a["path"]).resolve()
                if p.is_file() and p.is_relative_to(models_dir):
                    out[a["id"]] = (a, p)
        hf_index = data / "models" / "hf-graphs" / "index.json"   # graphs built from Hugging Face configs
        if hf_index.is_file():
            for g in json.loads(hf_index.read_text()).get("graphs", {}).values():
                p = (data / g["path"]).resolve()
                if p.is_file() and p.is_relative_to(models_dir):
                    out[g["id"]] = ({"name": g["name"]}, p)
                tr = g.get("trained_render") or {}
                for kind in ("svg", "png"):  # Netron's drawing of the trained model (served as a download)
                    f = tr.get(kind)
                    p = (data / f["path"]).resolve() if f else None
                    if p and p.is_file() and p.is_relative_to(models_dir):
                        out[f["id"]] = ({"name": f["name"]}, p)
        return out

    @app.get("/api/architectures")
    def architectures() -> dict:
        reg = registry()
        keep = ("id", "name", "format", "role", "provenance", "classification", "origin", "graph", "sha256",
                "size_bytes", "netron_ok", "netron", "label")
        models = []
        for mid, m in reg["models"].items():
            models.append({**{k: m.get(k) for k in ("paper", "arxiv_id", "label", "plan", "status", "status_reason",
                                                     "source", "ir_summary", "checks", "official_repository", "init",
                                                     "updated_utc", "alignment", "concepts_summary")},
                           "id": mid, "artifacts": [{k: a.get(k) for k in keep} for a in m.get("artifacts", [])]})
        return {"models": models, "generated_utc": reg.get("generated_utc"),
                "netron": (data / NETRON_SOURCE / "index.html").exists(),
                "book": (root / ARCH_BOOK / "index.html").exists()}

    @app.get("/api/architectures/{model_id}/ir")
    def architecture_ir(model_id: str) -> dict:
        m = registry()["models"].get(model_id)
        if not m or not m.get("ir"):
            raise HTTPException(404, "unknown model or no IR")
        p = (data / m["ir"]).resolve()
        if not p.is_file() or not p.is_relative_to((data / "models").resolve()):
            raise HTTPException(404, "IR not stored")
        return json.loads(p.read_text())

    @app.get("/api/architectures/{model_id}/summary")
    def architecture_summary(model_id: str) -> dict:
        """Compact view for the blog and the comparison page: alignments without operator lists, equations,
        stage-to-stage tensor flow, operator counts. Everything is read from the stored IR."""
        from ris.modelarch.diagram import stage_edges, stages

        m = registry()["models"].get(model_id)
        if not m or not m.get("ir"):
            raise HTTPException(404, "no IR for this model")
        p = (data / m["ir"]).resolve()
        if not p.is_file() or not p.is_relative_to((data / "models").resolve()):
            raise HTTPException(404, "IR not stored")
        ir = json.loads(p.read_text())
        st = stages(ir)
        edges, _ = stage_edges(ir, st)
        ops: dict[str, int] = {}
        for n in ir["graph"]["nodes"]:
            ops[n["op_type"]] = ops.get(n["op_type"], 0) + 1
        mods = {x["path"]: x for x in ir["graph"]["modules"]}
        return redact_obj({
            "model_id": model_id, "ir_id": ir.get("ir_id"), "summary": ir.get("summary"),
            "input": ir["graph"]["inputs"], "outputs": ir["graph"]["outputs"],
            "stages": [{"path": x["path"], "class": x.get("class"), "ops": x["ops"], "parameters": x["parameters"]}
                       for x in st],
            "flow": [{"from": a, "to": b, "shape": label} for a, b, label, _t in edges],
            "op_counts": dict(sorted(ops.items(), key=lambda kv: -kv[1])),
            "equations": [{"id": e["id"], "latex": e["latex"], "locator": e.get("locator")}
                          for e in ir.get("equations", [])],
            "alignments": [{k: a.get(k) for k in ("id", "concept", "name", "status", "reason", "note",
                                                  "operator_count", "op_types", "reviewer")} |
                           {"equations": a.get("paper", {}).get("equations", []),
                            "passages": a.get("paper", {}).get("passages", [])[:2],
                            "modules": [x | {"class": (mods.get(x["path"]) or {}).get("class") or x.get("class")}
                                        for x in a.get("modules", [])][:8],
                            "source": a.get("source", [])[:6]} for a in ir.get("alignments", [])],
            "official_repository": m.get("official_repository"), "label": m.get("label"),
            "input_shape": next((t["shape"] for t in ir["graph"]["tensors"] if t["kind"] == "input"), None),
        })

    @app.get("/api/architectures/{model_id}/concepts")
    def architecture_concepts(model_id: str) -> dict:
        m = registry()["models"].get(model_id)
        if not m or not m.get("concepts"):
            raise HTTPException(404, "no conceptual architecture")
        p = (data / m["concepts"]).resolve()
        if not p.is_file() or not p.is_relative_to((data / "models").resolve()):
            raise HTTPException(404, "concepts not stored")
        return json.loads(p.read_text())

    @app.get("/api/architectures/{model_id}/manifest")
    def architecture_manifest(model_id: str) -> dict:
        m = registry()["models"].get(model_id)
        if not m or not m.get("manifest"):
            raise HTTPException(404, "unknown model")
        p = (data / m["manifest"]).resolve()
        if not p.is_file() or not p.is_relative_to((data / "models").resolve()):
            raise HTTPException(404, "manifest not stored")
        return redact_obj(json.loads(p.read_text()))

    @app.get("/models/{artifact_id}/{filename}")
    def model_file(artifact_id: str, filename: str):
        hit = artifact_index().get(artifact_id)
        if hit is None or hit[0]["name"] != filename:
            raise HTTPException(404, "unknown artifact")
        return FileResponse(hit[1], media_type="application/octet-stream")

    # ------------------------------------------------------------------ original figures (F04, F05, F07)
    FIG_RE = re.compile(r"^[0-9a-f]{64}$")

    def figure_docs() -> dict[str, dict]:
        idx_path = data / "figures" / "index.json"
        if not idx_path.exists():
            return {}
        out = {}
        for aid in json.loads(idx_path.read_text()).get("papers", {}):
            p = data / "figures" / f"{aid}.json"
            if re.fullmatch(r"\d{4}\.\d{4,5}", aid) and p.is_file():
                out[aid] = json.loads(p.read_text())
        return out

    def figure_files() -> dict[str, tuple[str, str]]:
        """sha256 -> (media type, download name) for every artifact a figure record lists: the whitelist."""
        out = {}
        for aid, doc in figure_docs().items():
            for r in doc["records"]:
                arts = ([r["display"]] if r.get("display") else []) + r["original_artifacts"] + r["extracted_artifacts"]
                for a in arts:
                    if a.get("sha256"):
                        ext = {"image/png": "png", "image/jpeg": "jpg", "application/pdf": "pdf",
                               "application/postscript": "eps", "image/svg+xml": "svg"}.get(a.get("media_type"), "bin")
                        out[a["sha256"]] = (a["media_type"], f"{aid}-fig{r['printed_number']}-{a['method']}.{ext}")
        return out

    @app.get("/api/figures")
    def figures() -> dict:
        papers = []
        for aid, doc in figure_docs().items():
            recs = doc["records"]
            papers.append({"arxiv_id": aid, "version": recs[0].get("paper_version") if recs else None,
                           "summary": doc["summary"], "alignment": doc.get("alignment"),
                           "figures": [{k: r.get(k) for k in ("figure_id", "printed_number", "category", "caption",
                                                              "page", "verification_status", "extraction_method",
                                                              "multi_panel", "panels")} |
                                       {"display": (r.get("display") or {}).get("sha256"),
                                        "links": len(r.get("architecture_ir_refs") or [])} for r in recs]})
        return {"papers": redact_obj(papers),
                "label": "Original figures from the papers; captions are the authors'. Shown for local study; "
                         "publishing them needs the reuse check recorded per paper."}

    @app.get("/api/figures/{arxiv_id}")
    def figure_doc(arxiv_id: str) -> dict:
        doc = figure_docs().get(arxiv_id)
        if doc is None:
            raise HTTPException(404, "unknown paper")
        return redact_obj(doc)

    @app.get("/fig/{sha}")
    def figure_file(sha: str, download: int = 0):
        hit = figure_files().get(sha) if FIG_RE.fullmatch(sha) else None
        path = data / "artifacts" / "objects" / sha[:2] / sha[2:4] / sha
        if hit is None or not path.is_file() or path.resolve() != path.absolute():
            raise HTTPException(404, "unknown figure file")
        headers = {"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"}
        if download:
            return FileResponse(path, media_type=hit[0], filename=hit[1], headers=headers)
        if hit[0] not in ("image/png", "image/jpeg"):  # only images render inline; other originals download
            return FileResponse(path, media_type=hit[0], filename=hit[1], headers=headers)
        return FileResponse(path, media_type=hit[0], headers=headers)

    app.mount("/netron", StaticFiles(directory=data / NETRON_SOURCE, html=True, check_dir=False), name="netron")
    app.mount("/book", StaticFiles(directory=root / SAMPLE_BOOK, html=True, check_dir=False), name="book")
    app.mount("/arch-book", StaticFiles(directory=root / ARCH_BOOK, html=True, check_dir=False), name="arch-book")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return HTMLResponse((STATIC / "index.html").read_text())

    @app.exception_handler(sqlite3.OperationalError)
    async def _sqlite_error(request, exc):  # e.g. a store is locked mid-write
        return JSONResponse({"error": "store temporarily unavailable"}, status_code=503)

    return app


def _proposed_adrs(root: Path) -> list[dict]:
    out = []
    for p in sorted((root / "docs/adr").glob("ADR-*.md")):
        head = p.read_text(errors="replace")[:600]
        m = re.search(r"^- Status:\s*(.+)$", head, re.M)
        if m and m.group(1).strip("* ").lower().startswith("proposed"):
            out.append({"id": f"adr:{p.stem}", "title": _title(p), "status": m.group(1).strip("* ")})
    return out


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    import threading
    import webbrowser

    import uvicorn

    from ris.common.paths import data_dir, repo_root

    app = create_app(repo_root(), data_dir())
    url = f"http://{host}:{port}/"
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    print(f"RIS Studio (read-only) on {url}")
    uvicorn.run(app, host=host, port=port, log_level="warning")
