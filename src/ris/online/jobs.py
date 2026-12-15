"""Single-flight shared analysis jobs on the durable controller (P7.17, ADR-0007 §4).

``request()`` checks the exact cache first. On a miss it submits one ``v2.analyze`` job per (paper, revision,
pipeline, scope) to ``ris.workflow.Controller`` with the cache key as idempotency key: concurrent equivalent requests
from any number of users resolve to the same job (SQLite ``BEGIN IMMEDIATE`` + unique key), and each requester is
recorded in ``job_requests`` for progress. A worker thread runs the job; its stages are checkpoints (progress), and
artifacts are published atomically by ``ris.online.cache``. The controller's leases, retries and recovery apply.
"""
from __future__ import annotations

import json
import re
import os
import threading
import time
from pathlib import Path

from ris.artifacts.store import ArtifactStore
from ris.common.paths import data_dir
from ris.online import analysis, blog_v3, cache, representation, retrieval
from ris.online import sections as sec
from ris.scimem import db
from ris.workflow.jobs import Controller

JOB_KIND = "v2.analyze"
V2_KINDS = ("summary.quick", "summary.extended", "blog")
V3_KINDS = ("summary.s1", "summary.s2", "summary.s3", "blog.v3")   # PB02, PB04
KINDS = V2_KINDS + V3_KINDS
# Plan A runs only for engineers (paid inference). The model is part of every cache key, so outputs of different
# models never mix; RIS_PLAN_A_MODEL overrides the default (the V1 blog's model) when it is overloaded.
PLAN_A_MODEL = os.environ.get("RIS_PLAN_A_MODEL", "gemini-3.8-flash")


def local_identity() -> dict | None:
    """Plan L's model identity from the running engine: model key, pinned revision, quantization, runtime."""
    from ris.llm import engine

    st = engine.running()
    if not st:
        return None
    spec = engine.spec_of(st)
    model = st["model_key"] + (f":{st['variant']}" if st.get("variant") and spec["runtime"] != "mlx-lm" else "")
    return {"model": model, "model_revision": spec["revision"], "quantization": spec["quantization"],
            "runtime": spec["runtime"], "runtime_version": engine.runtime_version(spec["runtime"])}


_RUNTIME_VERSIONS: dict[str, str] = {}


def _runtime_version(runtime: str) -> str:
    if runtime not in _RUNTIME_VERSIONS:
        import subprocess

        py = data_dir() / "engines" / "mlx-lm" / "bin" / "python"
        out = subprocess.run([str(py), "-c", "import mlx_lm;print(mlx_lm.__version__)"], capture_output=True,
                             text=True).stdout.strip() if runtime == "mlx-lm" else ""
        _RUNTIME_VERSIONS[runtime] = f"{runtime} {out}".strip()
    return _RUNTIME_VERSIONS[runtime]


def identity(kind: str, paper_id: str, revision: str, plan: str = "c", local: dict | None = None) -> dict:
    from ris.online import plan_a

    if plan == "l":
        return {"kind": kind, "paper_id": paper_id, "revision": revision, "pipeline": blog_v3.PIPELINE,
                "parser": sec.PARSER, "extractor": representation.EXTRACTOR, "provider": "local-llm",
                **(local or local_identity() or {}), "prompt": plan_a.PROMPT_VERSION, "language": "en"}
    a = plan == "a"
    return {"kind": kind, "paper_id": paper_id, "revision": revision,
            "pipeline": blog_v3.PIPELINE if kind in V3_KINDS or kind == "explanation" else analysis.PIPELINE,
            "parser": sec.PARSER, "extractor": representation.EXTRACTOR, "provider": "gemini" if a else "local",
            "model": PLAN_A_MODEL if a else None, "prompt": plan_a.PROMPT_VERSION if a else None, "language": "en"}


def unit_identity(paper_id: str, unit: str, input_sha256: str, model: str, local: dict | None = None) -> dict:
    """A Plan A or Plan L unit is keyed by its exact input, not the revision: unchanged input, no new call (PB11)."""
    from ris.online import plan_a

    return {"kind": "explanation.unit", "paper_id": paper_id, "unit": unit, "input_sha256": input_sha256,
            "provider": "local-llm" if local else "gemini", "model": model, **(local or {}),
            "prompt": plan_a.PROMPT_VERSION, "language": "en"}


class AnalysisService:
    def __init__(self, data: Path | None = None, dsn: str | None = None):
        self.data = data or data_dir()
        self.dsn = dsn
        self.jobs_db = self.data / "online" / "jobs.sqlite"
        self.jobs_db.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._revisions: dict[str, str] = {}   # newest revision known per paper
        self._checked: dict[str, float] = {}    # when arXiv was last asked (absent: set by hand, never re-asked)
        self._refreshing: set[str] = set()

    def controller(self) -> Controller:
        if getattr(self._local, "ctl", None) is None:
            ctl = Controller(self.jobs_db, lease_s=900, backoff_base_s=10.0)
            ctl.register(JOB_KIND, self._run)
            self._local.ctl = ctl
        return self._local.ctl

    REVISION_RECHECK_S = 6 * 3600

    def _fetch_revision(self, paper_id: str) -> str:
        from ris.sources.arxiv import ArxivClient

        import httpx

        aid = paper_id.split(":", 1)[1]
        (entry,), _ = ArxivClient().metadata([aid], snapshot=False)
        n = entry.latest_version
        # A withdrawal is a new version with no files (its comment holds the authors' reason, which need not say
        # "withdrawn"): the paper itself is the newest version that has files.
        while n > 1:
            try:
                r = httpx.head(f"https://arxiv.org/e-print/{aid}v{n}", follow_redirects=True, timeout=20.0,
                               headers={"User-Agent": "ris-research-assistant"})
            except httpx.HTTPError:
                break
            if r.status_code != 404:
                break
            n -= 1
        return f"v{n}"

    def _refresh_revision(self, paper_id: str) -> None:
        try:
            rev = self._fetch_revision(paper_id)
            if int(rev[1:]) >= int(self._revisions.get(paper_id, "v0")[1:]):
                self._revisions[paper_id] = rev
            self._checked[paper_id] = time.time()
        except Exception:  # noqa: BLE001 - arXiv unreachable: keep the known revision, ask again next time
            pass
        finally:
            self._refreshing.discard(paper_id)

    def revision(self, paper_id: str, conn=None) -> str:
        """The paper's newest revision. Answers at once from what is already known (this process, else the
        revisions stored in shared memory) and asks arXiv in the background, so a press of Analyse does not wait
        15 to 20 s for arXiv's API; a newer revision found that way is used from the next request on. Only a
        paper never seen before waits for arXiv."""
        if not paper_id.startswith("arxiv:"):
            raise ValueError("V2 milestone 1 analyses arXiv papers; other sources come with P2.16 extensions")
        known = self._revisions.get(paper_id)
        if known is None and conn is not None:
            row = conn.execute("""SELECT revision FROM paper_revisions WHERE paper_id=%s AND revision ~ '^v[0-9]+$'
                                  ORDER BY substring(revision from 2)::int DESC LIMIT 1""", (paper_id,)).fetchone()
            if row:
                known = self._revisions[paper_id] = row["revision"]
                self._checked[paper_id] = 0.0
        if known is None:
            self._revisions[paper_id] = self._fetch_revision(paper_id)
            self._checked[paper_id] = time.time()
            return self._revisions[paper_id]
        stale = paper_id in self._checked and time.time() - self._checked[paper_id] > self.REVISION_RECHECK_S
        if stale and paper_id not in self._refreshing:
            self._refreshing.add(paper_id)
            threading.Thread(target=self._refresh_revision, args=(paper_id,), daemon=True).start()
        return known

    # ---------------------------------------------------------------- requests (any user, any thread)
    def request(self, conn, user_id: str, paper_id: str, kind: str = "summary.quick", *, plan: str = "c",
                revision: str | None = None) -> dict:
        from ris.online import auth

        if kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}")
        if plan not in ("c", "a", "l") or (plan in ("a", "l") and kind not in V3_KINDS):
            raise ValueError("plan is 'c', or 'a' or 'l' for the V3 kinds")
        if plan == "a" and "engineer" not in auth.roles(conn, user_id):
            raise PermissionError("Plan A uses paid inference: it needs the engineer role")
        fallback = None
        if plan == "l":  # Plan L starts an installed local model on demand; without one, Plan C answers and says so
            from ris.llm import engine

            if not engine.ensure_running():
                plan, fallback = "c", "plan_l_unavailable"
        if not conn.autocommit:  # psycopg: a transaction block inside an implicit transaction is only a savepoint
            raise RuntimeError("request() needs an autocommit connection (db.connect(autocommit=True))")
        scopes = db.visible_scopes(conn, user_id)
        rev = revision or self.revision(paper_id, conn)
        ident = identity(kind, paper_id, rev, plan)
        with conn.transaction():
            hit = cache.lookup(conn, ident, scopes, user_id=user_id, partial=True)
        if hit:
            return {"status": "ready", "cache": "hit", "artifact_id": hit["artifact_id"], "generation_calls": 0,
                    "plan": plan, **({"fallback": fallback} if fallback else {})}
        # Budget before submission: over the daily limit only cache hits answer, and no job is started.
        limit = auth.daily_limit(conn, user_id)
        if auth.analyses_today(conn, user_id) >= limit:
            raise auth.BudgetExceeded(f"daily analysis budget of {limit} reached")
        job_key = cache.key_of({"job": JOB_KIND, "paper_id": paper_id, "revision": rev, "pipeline": blog_v3.PIPELINE,
                                "extractor": representation.EXTRACTOR, "parser": sec.PARSER, "plan": plan,
                                "scope": "global"})
        payload = {"paper_id": paper_id, "revision": rev, "scope": "global", "requested_by": user_id, "plan": plan}
        ctl = self.controller()
        job_id = ctl.submit(JOB_KIND, payload, idempotency_key=job_key, max_attempts=3)
        # The artifact is not in the cache, so a finished job under this key (failed, or succeeded without
        # publishing it, e.g. an explanation unit failed) cannot answer: start a fresh attempt under a numbered key,
        # still shared by concurrent requesters (single-flight), instead of returning that job forever.
        for n in range(2, 21):
            if ctl.job(job_id)["state"] not in ("FAILED", "DEADLINE_EXCEEDED", "CANCELLED", "SUCCEEDED"):
                break
            job_key = f"{job_key}#attempt{n}"
            job_id = ctl.submit(JOB_KIND, payload, idempotency_key=job_key, max_attempts=3)
        with conn.transaction():
            conn.execute("INSERT INTO job_requests(job_id, cache_key, user_id, scope) VALUES (%s,%s,%s,%s)",
                         (job_id, job_key, user_id, "global"))
        return {"status": self.controller().job(job_id)["state"].lower(), "cache": "miss", "job_id": job_id,
                "plan": plan, **({"fallback": fallback} if fallback else {})}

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
        store = ArtifactStore(self.data / "artifacts", paper=True)
        conn = db.connect(self.dsn, autocommit=True)  # every `with conn.transaction()` below really commits
        try:
            ctx.save_checkpoint({"stage": "license"})
            lic = license_for(arxiv_id, store).model_dump()
            ctx.save_checkpoint({"stage": "parse"})
            parsed, raw = sec.parse_arxiv(arxiv_id, license_url=lic.get("url"), revision=rev)
            if parsed.revision != rev:
                rev = parsed.revision
            ctx.save_checkpoint({"stage": "index", "sections": len(parsed.sections)})
            with conn.transaction():
                sec.store(conn, parsed, scope=scope, artifact_store=store, raw=raw)
                emb = retrieval.index_paper(conn, paper_id, [(f"{paper_id}{rev}#s{s.ord}", f"{s.title}. {s.text}")
                                                             for s in parsed.sections])
            paper = dict(conn.execute("SELECT * FROM papers WHERE paper_id=%s", (paper_id,)).fetchone())
            if paper.get("abstract_scope") != "global":
                paper["abstract"] = None
            macros = None
            if parsed.source_kind == "latex":
                from ris.modelarch import book as bk
                from ris.modelarch.align import tex_files

                macros = bk.macros(tex_files(raw["eprint"]))
            rep = representation.build(parsed, title=paper["title"], abstract=paper.get("abstract"), macros=macros)
            from ris.online import render

            rep["math_rendered"] = render.prepare_math(rep)
            rep["flags"] = list(parsed.flags)
            try:  # where the code is (no cloning or running): paper links, Hugging Face Papers, GitHub search
                from ris.online import repos

                rep["repositories"] = repos.discover(arxiv_id, rep.get("implementation", []))
            except Exception as exc:  # noqa: BLE001 - discovery never blocks an analysis
                rep["repositories"] = {"repositories": [], "searched": {"discovery": f"failed: {type(exc).__name__}"}}
            rep["hf_graph"] = self._hf_graph(arxiv_id)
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
            # V3 (PB02, PB04): the same representation, three summary levels and the 19-section blog (Plan C)
            v3 = self._publish_v3(conn, p, rep, paper, figs, related, lic, parsed, rep_row, gen, plan="c")
            out.update(v3["artifacts"])
            plan_a = None
            if p.get("plan") in ("a", "l"):  # explanation units by a model, reused per unit when their input is unchanged
                ctx.save_checkpoint({"stage": "plan_" + p["plan"]})
                actual = p["plan"]
                try:
                    explanation, plan_a = self._plan_a(conn, p, parsed, rep, scope, local=actual == "l")
                except (ValueError, RuntimeError, OSError):
                    explanation, plan_a = {"units": {}}, {"failed": ["Provider unavailable"]}
                if actual == "a" and plan_a["failed"]:
                    from ris.llm import engine
                    ctx.heartbeat()
                    ctx.save_checkpoint({"stage": "plan_l_fallback"})
                    if engine.ensure_running():
                        actual = "l"
                        explanation, plan_a = self._plan_a(conn, p, parsed, rep, scope, local=True)
                        plan_a["fallback"] = "gemini_unavailable"
                if plan_a["failed"]:
                    plan_a["fallback"] = "extractive"
                if not plan_a["failed"] and explanation["units"]:  # only complete explanations are published
                    a = self._publish_v3(conn, p, rep, paper, figs, related, lic, parsed, rep_row,
                                         {**gen, **plan_a["generation"]}, plan=actual, explanation=explanation)
                    out.update({f"{k}+{actual}": v for k, v in a["artifacts"].items()})
            return {"artifacts": out, "seconds": round(time.monotonic() - t0, 1), "sections": len(parsed.sections),
                    "retained": parsed.retained, "license": lic.get("name"), "figures": len(figs), **gen,
                    "revision": rev, "history": v3["history"], "plan_a": plan_a}
        finally:
            conn.close()

    def _publish_v3(self, conn, p, rep, paper, figs, related, lic, parsed, rep_row, gen, *, plan: str,
                    explanation: dict | None = None) -> dict:
        paper_id, rev, scope = p["paper_id"], rep["revision"], p["scope"]
        contents = blog_v3.summaries(rep, paper, explanation=explanation)
        contents = {f"summary.{k}": v for k, v in contents.items()}
        contents["blog.v3"] = blog_v3.blog(rep, paper, figures=figs, related=related, license_info=lic,
                                           explanation=explanation)
        history = self._history(conn, paper_id, rev, contents["blog.v3"], plan)
        contents["blog.v3"]["history"] = history
        for c in contents.values():
            c["flags"] = rep.get("flags", [])
        out = {}
        with conn.transaction():
            for kind, content in contents.items():
                row, _ = cache.publish(conn, {**identity(kind, paper_id, rev, plan), "source_sha256": parsed.source_sha256},
                                       content, scope=scope, paper_id=paper_id, created_by=p["requested_by"],
                                       deps=[("artifact", rep_row["artifact_id"]), ("paper_revision", f"{paper_id}{rev}")],
                                       generation=gen)
                out[kind] = row["artifact_id"]
        return {"artifacts": out, "history": history}

    @staticmethod
    def _history(conn, paper_id: str, rev: str, blog: dict, plan: str) -> dict:
        """PB11: compare with the newest blog of an earlier revision (never a later one). A block whose source sections are unchanged
        keeps its content; the rest are regenerated. The earlier version stays stored and readable."""
        prev = conn.execute(
            """SELECT artifact_id, content FROM artifacts WHERE kind='blog.v3' AND paper_id=%s AND invalidated_utc IS NULL
               AND (regexp_replace(content->>'revision', '\\D', '', 'g'))::int < %s AND cache_identity->>'provider' = %s
               ORDER BY (regexp_replace(content->>'revision', '\\D', '', 'g'))::int DESC, created_utc DESC, artifact_id LIMIT 1""",
            (paper_id, int(rev[1:]), {"a": "gemini", "l": "local-llm"}.get(plan, "local"))).fetchone()
        if not prev:
            return {"previous": None}
        old = {b["id"]: b for b in prev["content"]["blocks"]}
        unchanged, regenerated = [], []
        body = lambda b: json.dumps({k: v for k, v in b.items() if k != "revision_change"}, sort_keys=True)  # noqa: E731
        for b in blog["blocks"]:
            o = old.get(b["id"])
            # unchanged: built from the same section texts, or (no section sources, e.g. links) identical content
            same = o is not None and ((b.get("source_sha256") and o.get("source_sha256") == b.get("source_sha256"))
                                      or (not b.get("source_sha256") and body(o) == body(b)))
            (unchanged if same else regenerated).append(b["id"])
            b["revision_change"] = "unchanged" if same else "regenerated"
        return {"previous": prev["artifact_id"], "previous_revision": prev["content"]["revision"],
                "unchanged_blocks": unchanged, "regenerated_blocks": regenerated,
                "review_required": any(i in regenerated for i in ("results", "ablations", "limitations", "math"))}

    def _plan_a(self, conn, p, parsed, rep, scope, *, local: bool = False) -> tuple[dict, dict]:
        """Every unit: exact-cache hit on its input hash, else one call (budgeted for Plan A, free and bounded for
        Plan L). Returns the explanation and usage."""
        from ris.online import plan_a
        from ris.providers.budget import Budget

        if local:
            from ris.llm import engine

            provider, lid = engine.provider(), local_identity()
            if provider is None:
                return {"generator": None, "units": {}}, {"generation": {}, "calls": 0, "reused": 0,
                                                          "failed": ["no local engine ready: Plan C stands"],
                                                          "input_tokens": 0, "output_tokens": 0, "usd_estimate": 0.0}
        else:
            from ris.providers.gemini_text import GeminiText

            provider, lid = GeminiText(PLAN_A_MODEL, retries=0, timeout=100), None
        budget = Budget(self.data / "budget" / "usage.jsonl")
        units, usage = {}, {"calls": 0, "reused": 0, "failed": [], "input_tokens": 0, "output_tokens": 0,
                            "usd_estimate": 0.0}
        for unit in plan_a.UNITS:
            ctx = plan_a.C.select(parsed, plan_a.UNITS[unit]["task"], rep=rep)
            sha = plan_a.input_sha256(unit, provider.model, plan_a.unit_prompt(unit, ctx.text, rep["title"]))
            ident = unit_identity(p["paper_id"], unit, sha, lid["model"] if lid else provider.model, lid)
            with conn.transaction():
                hit = cache.lookup(conn, ident, ["global"], user_id=p["requested_by"])
            if hit:
                units[unit] = {**hit["content"], "reused": True}
                usage["reused"] += 1
                continue
            try:
                rec = plan_a.explain_unit(unit, parsed, rep, provider, budget)
            except (RuntimeError, ValueError, OSError) as exc:
                usage["failed"].append(f"{unit}: {type(exc).__name__}")
                if not local and ("429" in str(exc) or not isinstance(exc, plan_a.UnitFailed)):
                    break
                continue
            if lid:
                rec["generator"] = "local:" + lid["model"] + "@" + (lid.get("model_revision") or "")[:12]
            usage["calls"] += 1
            for k in ("input_tokens", "output_tokens", "usd_estimate"):
                usage[k] += rec[k]
            with conn.transaction():
                cache.publish(conn, ident, rec, scope=scope, paper_id=p["paper_id"], created_by=p["requested_by"],
                              deps=[("paper_revision", f"{p['paper_id']}{rep['revision']}")],
                              generation={"provider": "local-llm" if lid else "gemini", "model": ident["model"],
                                          "generation_calls": 1, "input_tokens": rec["input_tokens"],
                                          "output_tokens": rec["output_tokens"]})
            units[unit] = {**rec, "reused": False}
        gens = {u.get("generator") for u in units.values() if u.get("generator")}
        explanation = {"generator": sorted(gens)[0] if gens else f"{provider.name}:{provider.model}", "units": units}
        usage["usd_estimate"] = round(usage["usd_estimate"], 5)
        return explanation, {"generation": {"provider": "local-llm" if lid else "gemini",
                                            "model": lid["model"] if lid else provider.model,
                                            "generation_calls": usage["calls"], "input_tokens": usage["input_tokens"],
                                            "output_tokens": usage["output_tokens"]}, **usage}

    def _hf_graph(self, arxiv_id: str) -> dict | None:
        """A model graph from the paper's Hugging Face model, built once per paper in a separate process (library
        code only, configuration only, never the repository's code; ris.modelarch.hf_graph)."""
        import subprocess
        import sys

        from ris.modelarch import hf_graph

        if arxiv_id not in hf_graph.index()["papers"]:
            try:
                subprocess.run([sys.executable, "-m", "ris.modelarch.hf_graph", arxiv_id], capture_output=True,
                               timeout=600, check=False)
            except (OSError, subprocess.TimeoutExpired):
                return None
        g = hf_graph.for_arxiv(arxiv_id)
        if not g:
            return None
        return {k: g.get(k) for k in ("id", "name", "repo", "revision", "label", "note", "nodes", "parameters",
                                      "inputs", "outputs", "sha256", "netron", "trained_render")}

    def _figures(self, parsed, raw, lic: dict, paper: dict, store: ArtifactStore) -> list[dict]:
        """Original figures from the paper's own source. Under a license that permits redistribution the image is
        shared (``image``); otherwise it is kept for reading on this Mac only (``local_image``: /fig serves it to local
        clients, never to other computers, and nothing is published)."""
        if parsed.source_kind != "latex":
            return [{"caption": f["caption"][:500], "image": None, "page_url": None} for f in parsed.figures[:12]]
        key = "image" if lic.get("publication_allowed") else "local_image"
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
                 key: r.display.sha256 if r.display else None,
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
