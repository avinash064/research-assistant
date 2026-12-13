"""Single-flight shared analysis jobs on the durable controller (P7.17, ADR-0007 §4).

``request()`` checks the exact cache first. On a miss it submits one ``v2.analyze`` job per (paper, revision,
pipeline, scope) to ``ris.workflow.Controller`` with the cache key as idempotency key: concurrent equivalent requests
from any number of users resolve to the same job (SQLite ``BEGIN IMMEDIATE`` + unique key), and each requester is
recorded in ``job_requests`` for progress. A worker thread runs the job; its stages are checkpoints (progress), and
artifacts are published atomically by ``ris.online.cache``. The controller's leases, retries and recovery apply.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from ris.artifacts.store import ArtifactStore
from ris.common.paths import data_dir
from ris.online import analysis, cache, representation, retrieval
from ris.online import sections as sec
from ris.scimem import db
from ris.workflow.jobs import Controller

JOB_KIND = "v2.analyze"
KINDS = ("summary.quick", "summary.extended", "blog")


def identity(kind: str, paper_id: str, revision: str) -> dict:
    return {"kind": kind, "paper_id": paper_id, "revision": revision, "pipeline": analysis.PIPELINE,
            "parser": sec.PARSER, "extractor": representation.EXTRACTOR, "provider": "local", "model": None,
            "prompt": None, "language": "en"}


class AnalysisService:
    def __init__(self, data: Path | None = None, dsn: str | None = None):
        self.data = data or data_dir()
        self.dsn = dsn
        self.jobs_db = self.data / "online" / "jobs.sqlite"
        self.jobs_db.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._revisions: dict[str, str] = {}

    def controller(self) -> Controller:
        if getattr(self._local, "ctl", None) is None:
            ctl = Controller(self.jobs_db, lease_s=900, backoff_base_s=10.0)
            ctl.register(JOB_KIND, self._run)
            self._local.ctl = ctl
        return self._local.ctl

    def revision(self, paper_id: str) -> str:
        if paper_id not in self._revisions:
            from ris.sources.arxiv import ArxivClient

            if not paper_id.startswith("arxiv:"):
                raise ValueError("V2 milestone 1 analyses arXiv papers; other sources come with P2.16 extensions")
            (entry,), _ = ArxivClient().metadata([paper_id.split(":", 1)[1]], snapshot=False)
            self._revisions[paper_id] = f"v{entry.latest_version}"
        return self._revisions[paper_id]

    # ---------------------------------------------------------------- requests (any user, any thread)
    def request(self, conn, user_id: str, paper_id: str, kind: str = "summary.quick") -> dict:
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}")
        if not conn.autocommit:  # psycopg: a transaction block inside an implicit transaction is only a savepoint
            raise RuntimeError("request() needs an autocommit connection (db.connect(autocommit=True))")
        scopes = db.visible_scopes(conn, user_id)
        rev = self.revision(paper_id)
        ident = identity(kind, paper_id, rev)
        with conn.transaction():
            hit = cache.lookup(conn, ident, scopes, user_id=user_id, partial=True)
        if hit:
            return {"status": "ready", "cache": "hit", "artifact_id": hit["artifact_id"], "generation_calls": 0}
        job_key = cache.key_of({"job": JOB_KIND, "paper_id": paper_id, "revision": rev, "pipeline": analysis.PIPELINE,
                                "scope": "global"})
        job_id = self.controller().submit(JOB_KIND, {"paper_id": paper_id, "revision": rev, "scope": "global",
                                                     "requested_by": user_id}, idempotency_key=job_key, max_attempts=3)
        with conn.transaction():
            conn.execute("INSERT INTO job_requests(job_id, cache_key, user_id, scope) VALUES (%s,%s,%s,%s)",
                         (job_id, job_key, user_id, "global"))
        return {"status": self.controller().job(job_id)["state"].lower(), "cache": "miss", "job_id": job_id}

    def job(self, job_id: str) -> dict:
        j = self.controller().job(job_id)
        return {k: j.get(k) for k in ("job_id", "state", "attempts", "checkpoint", "result", "error", "created_utc",
                                      "updated_utc")}

    # ---------------------------------------------------------------- worker
    def work(self, stop: threading.Event, idle_s: float = 0.5) -> None:
        ctl = self.controller()
        ctl.recover()
        while not stop.is_set():
            if ctl.run_once([JOB_KIND]) is None:
                stop.wait(idle_s)

    def _run(self, ctx) -> dict:
        from ris.figures.engine import license_for

        p = ctx.payload
        paper_id, rev, scope = p["paper_id"], p["revision"], p["scope"]
        arxiv_id = paper_id.split(":", 1)[1]
        t0 = time.monotonic()
        store = ArtifactStore(self.data / "artifacts")
        conn = db.connect(self.dsn, autocommit=True)  # every `with conn.transaction()` below really commits
        try:
            ctx.save_checkpoint({"stage": "license"})
            lic = license_for(arxiv_id, store).model_dump()
            ctx.save_checkpoint({"stage": "parse"})
            parsed, raw = sec.parse_arxiv(arxiv_id, license_url=lic.get("url"))
            if parsed.revision != rev:
                rev = parsed.revision
            ctx.save_checkpoint({"stage": "index", "sections": len(parsed.sections)})
            with conn.transaction():
                sec.store(conn, parsed, scope=scope, artifact_store=store, raw=raw)
                emb = retrieval.index_paper(conn, paper_id, [(f"{paper_id}{rev}#s{s.ord}", f"{s.title}. {s.text}")
                                                             for s in parsed.sections])
            paper = dict(conn.execute("SELECT * FROM papers WHERE paper_id=%s", (paper_id,)).fetchone())
            rep = representation.build(parsed, title=paper["title"], abstract=paper.get("abstract"))
            ctx.save_checkpoint({"stage": "figures"})
            figs = self._figures(parsed, raw, lic, paper, store)
            related = retrieval.related(conn, paper_id, ["global"])
            gen = {"provider": "local", "model": None, "generation_calls": 0, "input_tokens": 0, "output_tokens": 0,
                   "embedding_model": emb["model"], "embedding_revision": emb["revision"],
                   "embedding_vectors": emb["vectors"]}
            ctx.save_checkpoint({"stage": "publish"})
            out = {}
            with conn.transaction():
                rep_ident = {**identity("representation", paper_id, rev), "source_sha256": parsed.source_sha256}
                rep_row, _ = cache.publish(conn, rep_ident, rep, scope=scope, paper_id=paper_id, created_by=p["requested_by"],
                                           deps=[("paper_revision", f"{paper_id}{rev}"), ("source", parsed.source_sha256)],
                                           generation=gen)
                out["representation"] = rep_row["artifact_id"]
                contents = {"summary.quick": analysis.summary(rep, paper, depth="quick"),
                            "summary.extended": analysis.summary(rep, paper, depth="extended"),
                            "blog": analysis.blog(rep, paper, figures=figs, related=related, license_info=lic)}
                for kind, content in contents.items():
                    row, _ = cache.publish(conn, {**identity(kind, paper_id, rev), "source_sha256": parsed.source_sha256},
                                           content, scope=scope, paper_id=paper_id, created_by=p["requested_by"],
                                           deps=[("artifact", rep_row["artifact_id"]),
                                                 ("paper_revision", f"{paper_id}{rev}")], generation=gen)
                    out[kind] = row["artifact_id"]
            return {"artifacts": out, "seconds": round(time.monotonic() - t0, 1), "sections": len(parsed.sections),
                    "retained": parsed.retained, "license": lic.get("name"), "figures": len(figs), **gen}
        finally:
            conn.close()

    def _figures(self, parsed, raw, lic: dict, paper: dict, store: ArtifactStore) -> list[dict]:
        """Original figures: images only when the license permits keeping and showing them; else captions."""
        if not lic.get("publication_allowed") or parsed.source_kind != "latex":
            return [{"caption": f["caption"][:500], "image": None, "page_url": None} for f in parsed.figures[:12]]
        from ris.figures import engine
        from ris.sources.arxiv import ArxivClient

        aid, v = parsed.paper_id.split(":", 1)[1], int(parsed.revision[1:])
        pdf_bytes = raw.get("pdf") or ArxivClient().fetch(f"https://arxiv.org/pdf/{aid}v{v}", "application/pdf")[0]
        pdf_ref = store.put(pdf_bytes, media_type="application/pdf", source_uri=f"https://arxiv.org/pdf/{aid}v{v}")
        eprint_ref = store.put(raw["eprint"], media_type="application/x-eprint",
                               source_uri=f"https://arxiv.org/e-print/{aid}v{v}")
        authors = paper.get("authors") or []
        records, _ = engine.process({"arxiv_id": aid, "paper_key": f"arxiv:{aid}", "title": paper["title"],
                                     "first_author": authors[0] if authors else None,
                                     "pdf": {"sha256": pdf_ref.sha256, "version": v}}, store, self.data, eprint_ref.sha256)
        return [{"number": r.printed_number, "caption": r.caption, "category": r.category.value, "page": r.page,
                 "image": r.display.sha256 if r.display else None,
                 "media_type": r.display.media_type if r.display else None, "attribution": r.attribution,
                 "page_url": f"https://arxiv.org/pdf/{aid}v{v}#page={r.page}"} for r in records]


def main(argv: list[str] | None = None) -> None:
    """Live probe (P5.11, P5.12): python -m ris.online.jobs <paper_id> -- analyse once, then confirm a cache hit."""
    import sys

    argv = sys.argv[1:] if argv is None else argv
    pid = argv[0] if argv else "arxiv:2506.06406"
    svc = AnalysisService()
    conn = db.connect(autocommit=True)
    db.migrate(db.connect())
    with conn.transaction():
        conn.execute("INSERT INTO users(user_id, display_name, password_hash) VALUES ('probe','Probe','!') "
                     "ON CONFLICT DO NOTHING")
    first = svc.request(conn, "probe", pid, "blog")
    if first.get("job_id"):
        svc.controller().run_once([JOB_KIND])
        job = svc.job(first["job_id"])
        print("job:", job["state"], {k: (job["result"] or {}).get(k) for k in
                                     ("sections", "retained", "license", "figures", "generation_calls", "input_tokens")})
    second = svc.request(conn, "probe", pid, "blog")
    art = conn.execute("SELECT content FROM artifacts WHERE artifact_id=%s", (second.get("artifact_id"),)).fetchone()
    blocks = (art or {}).get("content", {}).get("blocks", [])
    filled = [b["heading"] for b in blocks if any(b.get(k) for k in ("quotes", "equations", "figures", "links"))]
    print("second request:", second.get("cache"), "| blog blocks with content:", len(filled), "of", len(blocks))
    figs = next((b["figures"] for b in blocks if b["heading"] == "Original figures"), [])
    print("figures:", len(figs), "with images:", sum(1 for f in figs if f.get("image")))
    sys.exit(0 if second.get("cache") == "hit" and filled else 1)


if __name__ == "__main__":
    main()
