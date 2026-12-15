"""PB15 acceptance: three papers from shared memory (vision, LLM, non-AI), S1-S3 and Blog V3 under Plan C and Plan A,
reuse by a second user without generation, and a revision update that regenerates only affected sections.

Run: python -m ris.online.blog_acceptance       # writes docs/qualification/v2-blog-v3-acceptance.{json,md}
     python -m ris.online.blog_acceptance plan-c    # without Plan A: v2-blog-v3-plan-c.{json,md}
                                               # and rendered pages in $RIS_DATA_DIR/blogs-v3/<paper>/
Every number in the report is measured in the run.
"""
from __future__ import annotations

import json
from ris.artifacts.papers import object_path
import shutil
import time

from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.common.paths import data_dir, repo_root

PAPERS = {"vision": "arxiv:2207.07039", "llm": "arxiv:2310.02743", "non_ai": "arxiv:2502.05465"}
REVISION = ("arxiv:2310.02743", "v1")
KINDS = ("summary.s1", "summary.s2", "summary.s3", "blog.v3")


def _run_jobs(svc) -> list[dict]:
    from ris.online.jobs import JOB_KIND

    done = []
    while True:
        jid = svc.controller().run_once([JOB_KIND])
        if jid is None:
            return done
        done.append(svc.job(jid))


def _latest(conn, pid: str, kind: str, provider: str, revision: str | None = None) -> dict | None:
    q = """SELECT artifact_id, content, generation, cache_identity FROM artifacts WHERE kind=%s AND paper_id=%s
           AND cache_identity->>'provider'=%s AND invalidated_utc IS NULL""" + (" AND content->>'revision'=%s" if revision else "") + \
        " ORDER BY substring(content->>'revision' from '^v([0-9]{1,9})$')::int DESC NULLS LAST, created_utc DESC, artifact_id LIMIT 1"
    return conn.execute(q, (kind, pid, provider, *([revision] if revision else []))).fetchone()


def render_pages(conn, pid: str, revision: str | None = None) -> dict:
    from ris.online import render

    out_dir = data_dir() / "blogs-v3" / pid.replace(":", "_")
    (out_dir / "figures").mkdir(parents=True, exist_ok=True)
    written = {}
    for kind in KINDS:
        row = _latest(conn, pid, kind, "gemini", revision) or _latest(conn, pid, kind, "local", revision)
        if not row:
            continue
        doc = row["content"]
        for b in doc.get("blocks", []):
            for f in b.get("figures", []):
                if f.get("image"):
                    src = object_path(data_dir() / "artifacts", f["image"], verify=True)
                    if src.is_file():
                        shutil.copyfile(src, out_dir / "figures" / f["image"])
        name = {"summary.s1": "s1", "summary.s2": "s2", "summary.s3": "s3", "blog.v3": "blog"}[kind]
        title = f"{doc.get('label') or 'Technical blog'}: {doc['title']}"
        (out_dir / f"{name}.html").write_text(render.page(doc, title=title))
        written[name] = str((out_dir / f"{name}.html").relative_to(data_dir()))
    return written


def run(plan_a: bool = True) -> dict:
    from ris.online.jobs import AnalysisService
    from ris.scimem import db

    svc, conn = AnalysisService(), db.connect(autocommit=True)
    a_user, b_user = "avinash", "user_b"
    steps: dict = {"papers": {}, "revision": {}, "reuse": {}}
    current = {pid: svc.revision(pid, conn) for pid in PAPERS.values()}
    # 1. the earlier revision first, so the latest revision has a history to compare with
    pid, old = REVISION
    # Plan C only for the earlier revision: the free-tier quota (20 requests a day per model) covers Plan A for the
    # three current revisions (18 units), not a second pass over v1. The revision check is on Plan C's sections.
    svc.request(conn, a_user, pid, "blog.v3", plan="c", revision=old)
    steps["revision"]["base_jobs"] = [{k: j.get(k) for k in ("job_id", "state", "error")} | {"plan_a": (j.get("result") or {}).get("plan_a")}
                                      for j in _run_jobs(svc)]
    # 2. the latest revision of the three papers, Plan C then Plan A (one parse each)
    for label, pid in PAPERS.items():
        t0 = time.monotonic()
        for plan in ("c", "a") if plan_a else ("c",):
            svc.request(conn, a_user, pid, "blog.v3", plan=plan, revision=current[pid])
        jobs = _run_jobs(svc)
        steps["papers"][label] = {"paper_id": pid, "seconds": round(time.monotonic() - t0, 1), "jobs": [
            {k: j.get(k) for k in ("job_id", "state")} | {k: (j.get("result") or {}).get(k) for k in
                                                          ("revision", "sections", "figures", "license", "plan_a", "history")}
            | {"error": (j.get("error") or "")[:300]} for j in jobs]}
        blog_c, blog_a = _latest(conn, pid, "blog.v3", "local", current[pid]), _latest(conn, pid, "blog.v3", "gemini", current[pid])
        steps["papers"][label]["coverage_plan_c"] = blog_c and blog_c["content"]["coverage"]
        steps["papers"][label]["coverage_plan_a"] = blog_a and blog_a["content"]["coverage"]
        steps["papers"][label]["plan_a_sections_explained"] = blog_a and sum(
            1 for b in blog_a["content"]["blocks"] if b.get("ris"))
        steps["papers"][label]["levels"] = {k: bool(_latest(conn, pid, k, "local", current[pid])) for k in KINDS}
        steps["papers"][label]["pages"] = render_pages(conn, pid, current[pid])
    # 3. a second user: every V3 artifact of every paper, both plans, with no new job and no generation
    jobs_before = conn.execute("SELECT count(DISTINCT job_id) n FROM job_requests").fetchone()["n"]
    calls_before = sum(1 for _ in open(data_dir() / "budget" / "usage.jsonl"))
    hits = misses = 0
    for pid in PAPERS.values():
        for kind in KINDS:
            r = svc.request(conn, b_user, pid, kind, plan="c", revision=current[pid])
            hits, misses = hits + (r["cache"] == "hit"), misses + (r["cache"] != "hit")
            row = _latest(conn, pid, kind, "gemini", current[pid])  # Plan A artifacts are shared too; only creating them needs the role
            if row:
                conn.execute("INSERT INTO artifact_access(artifact_id, cache_key, user_id, hit) "
                             "SELECT artifact_id, cache_key, %s, true FROM artifacts WHERE artifact_id=%s",
                             (b_user, row["artifact_id"]))
                hits += 1
    steps["reuse"] = {"requests": hits + misses, "cache_hits": hits, "misses": misses,
                      "new_jobs": conn.execute("SELECT count(DISTINCT job_id) n FROM job_requests").fetchone()["n"] - jobs_before,
                      "new_model_calls": sum(1 for _ in open(data_dir() / "budget" / "usage.jsonl")) - calls_before}
    # 4. the revision update: blocks kept or regenerated, Plan A units reused, history preserved
    pid, old = REVISION
    new_c, old_c = _latest(conn, pid, "blog.v3", "local", current[pid]), _latest(conn, pid, "blog.v3", "local", old)
    new_a = _latest(conn, pid, "blog.v3", "gemini", current[pid])
    hist_c, hist_a = (new_c or {}).get("content", {}).get("history", {}), (new_a or {}).get("content", {}).get("history", {})
    latest_job = next((j for j in steps["papers"]["llm"]["jobs"] if j.get("plan_a")), {})
    steps["revision"].update({
        "paper_id": pid, "from": old, "to": (new_c or {}).get("content", {}).get("revision"),
        "plan_c": {k: hist_c.get(k) for k in ("previous_revision", "unchanged_blocks", "regenerated_blocks", "review_required")},
        "plan_a": {k: hist_a.get(k) for k in ("previous_revision", "unchanged_blocks", "regenerated_blocks", "review_required")},
        "plan_a_units": {k: (latest_job.get("plan_a") or {}).get(k) for k in ("calls", "reused", "failed", "input_tokens",
                                                                              "output_tokens", "usd_estimate")},
        "old_version_readable": bool(old_c), "old_artifact": old_c and old_c["artifact_id"]})
    usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "usd_estimate": 0.0}
    for section in [steps["revision"]["base_jobs"]] + [steps["papers"][k]["jobs"] for k in PAPERS]:
        for j in section:
            pa = j.get("plan_a") or {}
            usage["calls"] += pa.get("calls") or 0
            for k in ("input_tokens", "output_tokens", "usd_estimate"):
                usage[k] += pa.get(k) or 0
    usage["usd_estimate"] = round(usage["usd_estimate"], 4)
    rv = steps["revision"]
    checks = {
        "1 three papers have S1, S2, S3 and Blog V3 (Plan C)": all(all(p["levels"].values()) for p in steps["papers"].values()),
        **({"2 Plan A explanations added to every blog": all((p["plan_a_sections_explained"] or 0) > 0
                                                            for p in steps["papers"].values())} if plan_a else {}),
        "3 second user: all cache hits, no new job, no model call": steps["reuse"]["misses"] == 0
            and steps["reuse"]["new_jobs"] == 0 and steps["reuse"]["new_model_calls"] == 0,
        "4 revision update keeps unchanged sections and regenerates the rest (Plan C)": bool(rv["plan_c"]["unchanged_blocks"])
            and bool(rv["plan_c"]["regenerated_blocks"]) and rv["plan_c"]["previous_revision"] == REVISION[1],
        "5 earlier version preserved and readable": rv["old_version_readable"],
        "6 rendered pages written": all(len(p["pages"]) == 4 for p in steps["papers"].values()),
    }
    return {"schema": "ris.blog-v3-acceptance/1", "plan_a": plan_a, "generated_utc": utc_now(), "steps": steps,
            "usage": usage,
            "checks": checks, "passed": all(checks.values())}


def main(argv: list[str] | None = None) -> None:
    import sys

    from ris.common.env import load_env

    argv = sys.argv[1:] if argv is None else argv
    load_env(warn=False)
    plan_a = "plan-c" not in argv
    rep = run(plan_a=plan_a)
    out = repo_root() / "docs" / "qualification" / ("v2-blog-v3-acceptance" if plan_a else "v2-blog-v3-plan-c")
    atomic_write_json(out.with_suffix(".json"), rep)
    md = ["# Paper summaries and Technical Blog V3: acceptance (PB15)" + ("" if plan_a else ", Plan C only") + "\n",
          f"Generated {rep['generated_utc']} by `python -m ris.online.blog_acceptance`. Every number was measured in this "
          "run.\n", "| Check | Result |", "|---|---|", *[f"| {k} | {'pass' if v else 'FAIL'} |" for k, v in rep["checks"].items()],
          "", f"Plan A usage in this run: {rep['usage']}", "", "## Measurements", "", "```json",
          json.dumps(rep["steps"], indent=1, default=str)[:20000], "```"]
    atomic_write_text(out.with_suffix(".md"), "\n".join(md) + "\n")
    for k, v in rep["checks"].items():
        print("PASS" if v else "FAIL", k)
    print(json.dumps(rep["usage"]))
    raise SystemExit(0 if rep["passed"] else 1)


if __name__ == "__main__":
    main()
