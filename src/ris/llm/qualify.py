"""Plan L qualification (L12, L13) for one local model on the three acceptance papers.

Run: python -m ris.llm.qualify [qwen3.5-4b]     # writes docs/qualification/plan-l-<model>.{json,md}

Steps, all measured in the run:
1. start the engine (separate process, loopback) and record readiness time and idle memory footprint;
2. Plan L through the normal analysis job for each paper: units, tokens, time to first token, prefill and decode
   throughput, peak engine memory, JSON validity, unsupported numbers removed;
3. a second user retrieves every Plan L artifact: cache hits, no new job, no inference call;
4. two concurrent requests through the bounded adapter: the second waits for the first (queue, not overload);
5. engine unavailability is simulated and a Plan L request falls back to Plan C, saying so;
6. quality proxies of the Plan L explanations against the Plan C summary (E00): the evaluation's automatic measures,
   named as such. Scientific correctness needs the human-reviewed set (P0.18, P2.06), which does not exist yet.
"""
from __future__ import annotations

import json
import statistics
import sys
import threading
import time

from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.common.paths import repo_root

PAPERS = {"vision": "arxiv:2207.07039", "llm": "arxiv:2310.02743", "non_ai": "arxiv:2502.05465"}


def _units(conn, pid: str, model: str) -> list[dict]:
    return [r["content"] for r in conn.execute(
        """SELECT content FROM artifacts WHERE kind='explanation.unit' AND paper_id=%s AND invalidated_utc IS NULL
           AND cache_identity->>'provider'='local-llm' AND cache_identity->>'model'=%s""", (pid, model))]


def _med(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.median(xs), 2) if xs else None


def run(model_key: str = "qwen3.5-4b") -> dict:
    from ris.blog.post import parse_json  # noqa: F401  (same parser the units used)
    from ris.llm import engine
    from ris.llm.local import _footprint
    from ris.online import evaluate, sections as sec, representation
    from ris.online.jobs import AnalysisService, JOB_KIND
    from ris.scimem import db

    out: dict = {"model": model_key, "spec": engine.CANDIDATES[model_key], "papers": {}}
    t0 = time.monotonic()
    st = engine.start(model_key)
    out["engine"] = {"ready_s": st.get("ready_s"), "start_s": round(time.monotonic() - t0, 1),
                     "idle_footprint_bytes": _footprint(st["pid"]), "port": st["port"]}
    svc, conn = AnalysisService(), db.connect(autocommit=True)
    for label, pid in PAPERS.items():
        t1 = time.monotonic()
        r = svc.request(conn, "avinash", pid, "blog.v3", plan="l")
        job = None
        if r.get("job_id"):
            while svc.controller().run_once([JOB_KIND]):
                pass
            job = svc.job(r["job_id"])
        units = _units(conn, pid, model_key)
        tel = [u.get("telemetry") or {} for u in units]
        parsed, raw = sec.parse_arxiv(pid.split(":", 1)[1])
        rep = representation.build(parsed, title=pid)
        paper_text = " ".join(s.text for s in parsed.sections)
        contributions = [c["text"] for c in rep["contributions"]]
        merged = {f"{u['unit']}.{k}": v for u in units for k, v in (u.get("content") or {}).items()}
        e00 = evaluate.plan_c_summary(conn, pid) or {}
        ctx_text = "\n".join((u.get("context") or {}).get("task", "") for u in units)
        out["papers"][label] = {
            "paper_id": pid, "seconds": round(time.monotonic() - t1, 1), "cache": r.get("cache"),
            "job_state": job and job["state"], "plan_l": job and (job.get("result") or {}).get("plan_a"),
            "units": len(units), "units_expected": 6,
            "json_valid": sum(1 for t in tel if t.get("json_valid")),
            "json_invalid": sum(1 for f in ((job and (job.get("result") or {}).get("plan_a")) or {}).get("failed", [])
                                if "INVALID_JSON" in f),
            "numbers_removed": sum(len(u.get("numbers_unsupported", [])) for u in units),
            "input_tokens": sum(u.get("input_tokens", 0) for u in units), "output_tokens": sum(u.get("output_tokens", 0) for u in units),
            "ttft_s_median": _med([t.get("ttft_s") for t in tel]), "prefill_tok_s_median": _med([t.get("prefill_tok_s") for t in tel]),
            "decode_tok_s_median": _med([t.get("decode_tok_s") for t in tel]),
            "peak_memory_bytes": max([t.get("peak_memory_bytes") or 0 for t in tel] or [0]) or None,
            "unit_seconds_total": round(sum(u.get("seconds", 0) for u in units), 1),
            "quality_plan_l": evaluate.metrics(merged, input_text=paper_text, paper_text=paper_text, contributions=contributions),
            "quality_plan_c_E00": evaluate.metrics(e00, input_text=paper_text, paper_text=paper_text,
                                                    contributions=contributions) if e00 else None,
            "explained_sections": None, "_ctx": bool(ctx_text)}
        blog = conn.execute("""SELECT content FROM artifacts WHERE kind='blog.v3' AND paper_id=%s AND invalidated_utc IS NULL
                               AND cache_identity->>'provider'='local-llm' ORDER BY created_utc DESC LIMIT 1""", (pid,)).fetchone()
        out["papers"][label]["explained_sections"] = blog and sum(1 for b in blog["content"]["blocks"] if b.get("ris"))
        out["papers"][label].pop("_ctx")
    # 3. a second user: no new job, no inference call
    units_before = conn.execute("SELECT count(*) n FROM artifacts WHERE kind='explanation.unit' AND cache_identity->>'provider'='local-llm'").fetchone()["n"]
    jobs_before = conn.execute("SELECT count(DISTINCT job_id) n FROM job_requests").fetchone()["n"]
    hits = [svc.request(conn, "user_b", pid, k, plan="l")["cache"] for pid in PAPERS.values()
            for k in ("summary.s1", "summary.s2", "summary.s3", "blog.v3")]
    out["reuse"] = {"requests": len(hits), "cache_hits": hits.count("hit"),
                    "new_jobs": conn.execute("SELECT count(DISTINCT job_id) n FROM job_requests").fetchone()["n"] - jobs_before,
                    "new_inference_units": conn.execute("SELECT count(*) n FROM artifacts WHERE kind='explanation.unit' AND cache_identity->>'provider'='local-llm'").fetchone()["n"] - units_before}
    # 4. two concurrent requests through the bounded adapter
    p = engine.provider(model_key)
    times: list[tuple[float, float]] = []

    def one():
        a = time.monotonic()
        p.generate("Answer in one sentence.", "What is a residual connection?", max_output_tokens=60)
        times.append((a, time.monotonic()))

    ths = [threading.Thread(target=one) for _ in range(2)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    (a1, e1), (a2, e2) = sorted(times, key=lambda x: x[1])
    out["concurrency"] = {"limit": 1, "first_s": round(e1 - a1, 2), "second_s": round(e2 - a2, 2),
                          "second_waited": (e2 - a2) > (e1 - a1) * 1.4}
    # Model startup is automatic. Simulate unavailability without stopping the live service.
    from unittest.mock import patch
    with patch.object(engine, "ensure_running", return_value=False):
        fb = svc.request(conn, "user_b", PAPERS["vision"], "blog.v3", plan="l")
    out["fallback"] = {"plan": fb.get("plan"), "fallback": fb.get("fallback"), "cache": fb.get("cache")}
    checks = {
        "1 engine ready on loopback": bool(out["engine"]["ready_s"]),
        "2 Plan L explanations for all three papers": all((v["explained_sections"] or 0) > 0 for v in out["papers"].values()),
        "3 second user: cache hits, no job, no inference": out["reuse"]["cache_hits"] == out["reuse"]["requests"]
            and out["reuse"]["new_jobs"] == 0 and out["reuse"]["new_inference_units"] == 0,
        "4 concurrent requests queue within the bound": out["concurrency"]["second_waited"],
        "5 Plan C selected on simulated Plan L unavailability": fb.get("plan") == "c" and fb.get("fallback") == "plan_l_unavailable",
    }
    measured = {"peak_memory_gib": round(max((v["peak_memory_bytes"] or 0) for v in out["papers"].values()) / 2**30, 2),
                "ttft_s_median": _med([v["ttft_s_median"] for v in out["papers"].values()]),
                "decode_tok_s_median": _med([v["decode_tok_s_median"] for v in out["papers"].values()]),
                "json_valid": f"{sum(v['json_valid'] for v in out['papers'].values())}/"
                              f"{sum(v['units'] + v['json_invalid'] for v in out['papers'].values())}",
                "measured_utc": utc_now()}
    engine.record(model_key, status="tested", measured=measured)
    return {"schema": "ris.plan-l-qualification/1", "generated_utc": utc_now(), **out, "measured": measured,
            "checks": checks, "passed": all(checks.values())}


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    key = argv[0] if argv else "qwen3.5-4b"
    rep = run(key)
    out_dir = repo_root() / "docs" / "qualification"
    atomic_write_json(out_dir / f"plan-l-{key}.json", rep)  # not with_suffix: "qwen3.5-4b" has a dot
    rows = ["| Paper | Units (JSON valid) | Explained sections | Tokens in / out | TTFT s | Prefill tok/s | Decode tok/s | "
            "Peak GiB | Numbers removed | Lexical support L / C | Contribution coverage L / C |", "|" + "---|" * 11]
    for label, v in rep["papers"].items():
        ql, qc = v["quality_plan_l"], v["quality_plan_c_E00"] or {}
        rows.append(f"| {label} {v['paper_id']} | {v['units']} ({v['json_valid']}) | {v['explained_sections']} | "
                    f"{v['input_tokens']} / {v['output_tokens']} | {v['ttft_s_median']} | {v['prefill_tok_s_median']} | "
                    f"{v['decode_tok_s_median']} | {round((v['peak_memory_bytes'] or 0) / 2**30, 2)} | {v['numbers_removed']} | "
                    f"{ql.get('lexical_support_mean')} / {qc.get('lexical_support_mean')} | "
                    f"{ql.get('contribution_coverage')} / {qc.get('contribution_coverage')} |")
    md = [f"# Plan L qualification: {key}\n", f"Generated {rep['generated_utc']} by `python -m ris.llm.qualify {key}`. "
          f"Model {rep['spec']['hf']} @ {rep['spec']['revision']}, {rep['spec']['quantization']}, {rep['spec']['runtime']}. "
          "Quality measures are automatic proxies; no human-reviewed set exists yet.\n",
          "| Check | Result |", "|---|---|", *[f"| {k} | {'pass' if ok else 'FAIL'} |" for k, ok in rep["checks"].items()],
          "", *rows, "", f"Engine: {rep['engine']}", f"Reuse: {rep['reuse']}", f"Concurrency: {rep['concurrency']}",
          f"Fallback: {rep['fallback']}", f"Registry: {rep['measured']}"]
    atomic_write_text(out_dir / f"plan-l-{key}.md", "\n".join(md) + "\n")
    print("\n".join(md))
    raise SystemExit(0 if rep["passed"] else 1)


if __name__ == "__main__":
    main()
