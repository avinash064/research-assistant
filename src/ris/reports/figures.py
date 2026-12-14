"""Progress figures for the maturity report, generated from the authoritative records. Read-only.

Run: python -m ris.reports.figures        # prints Markdown tables

Sources: the Task Ledger (progress exactly as ``ris-mem status`` computes it, plus task, evidence and failure
counts), shared scientific memory (PostgreSQL), ``docs/qualification/v2-retrieval-known-item.json`` and the ADR
folder. Nothing is estimated; a source that is unavailable is reported as such.
"""
from __future__ import annotations

import json
import re
import sqlite3

from ris.common.paths import repo_root
from ris.memory.ledger import Ledger
from ris.memory.progress import progress


def ledger_figures(root) -> dict:
    prog = progress(Ledger.open_readonly(root))  # the same computation as ``ris-mem status``
    c = sqlite3.connect(root / ".agent/ledger/tasks.sqlite")
    c.row_factory = sqlite3.Row
    tasks = [dict(r) for r in c.execute("SELECT task_id, title, state, mandatory, description FROM tasks")]
    real = [t for t in tasks if not t["task_id"].endswith(".G")]
    v2 = sorted((t for t in real if t["title"].startswith("V2 ")), key=lambda t: t["task_id"])
    runs = []
    for tid, code, cmd, when in c.execute("SELECT task_id, exit_code, command, recorded_utc FROM evidence "
                                          "WHERE command LIKE '%ris.online.acceptance%' ORDER BY ledger_seq"):
        topic = re.findall(r"acceptance\s*'([^']+)'", cmd)
        runs.append({"utc": when[:16], "task": tid, "exit": code, "topic": topic[0] if topic else "(default topic)"})
    return {
        "progress": prog,
        "tasks": len(tasks), "passed": sum(t["state"] == "PASSED" for t in tasks),
        "mandatory": (sum(t["state"] == "PASSED" and t["mandatory"] for t in real), sum(t["mandatory"] for t in real)),
        "optional_passed": sum(t["state"] == "PASSED" and not t["mandatory"] for t in real),
        "gates_passed": [t["task_id"] for t in tasks if t["task_id"].endswith(".G") and t["state"] == "PASSED"],
        "v2": [(t["task_id"], t["state"], t["title"][3:]) for t in v2],
        "evidence": dict(c.execute("SELECT kind, count(*) FROM evidence GROUP BY kind ORDER BY 2 DESC").fetchall()),
        "events": c.execute("SELECT count(*) FROM events").fetchone()[0],
        "failures": dict(c.execute("SELECT status, count(*) FROM failures GROUP BY status").fetchall()),
        "acceptance_runs": runs,
    }


def memory_figures() -> dict | None:
    try:
        from ris.scimem import db

        c = db.connect(autocommit=True)
    except Exception as exc:  # noqa: BLE001 - the database may simply not be running
        return {"unavailable": type(exc).__name__}
    n = lambda q: c.execute(q).fetchone()["n"]  # noqa: E731
    g = c.execute("""SELECT count(*) n, sum((generation->>'generation_calls')::int) calls,
                            sum((generation->>'input_tokens')::int) inp, sum((generation->>'output_tokens')::int) outp,
                            array_agg(DISTINCT generation->>'provider') providers FROM artifacts""").fetchone()
    return {
        "papers": n("SELECT count(*) n FROM papers"), "identifiers": n("SELECT count(*) n FROM paper_ids"),
        "searches": n("SELECT count(*) n FROM searches"), "queries": n("SELECT count(DISTINCT query) n FROM searches"),
        "analysed": n("SELECT count(DISTINCT paper_id) n FROM artifacts WHERE kind='blog' AND invalidated_utc IS NULL"),
        "artifacts": {r["kind"]: r["n"] for r in c.execute("SELECT kind, count(*) n FROM artifacts GROUP BY kind")},
        "sections": n("SELECT count(*) n FROM sections"), "retained": n("SELECT count(*) n FROM sections WHERE retained"),
        "embedded": n("SELECT count(*) n FROM papers WHERE embedding IS NOT NULL"),
        "requests": n("SELECT count(*) n FROM job_requests"), "jobs": n("SELECT count(DISTINCT job_id) n FROM job_requests"),
        "hits": n("SELECT count(*) n FROM artifact_access WHERE hit"),
        "generation": {"artifacts": g["n"], "calls": g["calls"], "input_tokens": g["inp"], "output_tokens": g["outp"],
                       "providers": g["providers"]},
    }


def render(root=None) -> str:
    root = root or repo_root()
    L, M = ledger_figures(root), memory_figures()
    p = L["progress"] or {}
    out = ["## Ledger", "",
           f"- Verified completion (weighted): **{p.get('verification_completion_pct')}%**; implementation "
           f"{p.get('implementation_completion_pct')}%; profile {p.get('profile')}",
           f"- Tasks passed: **{L['passed']} of {L['tasks']}** ({L['mandatory'][0]} of {L['mandatory'][1]} mandatory, "
           f"{L['optional_passed']} optional); phase gates passed: {len(L['gates_passed'])}",
           f"- Events {L['events']}; evidence {sum(L['evidence'].values())} ({', '.join(f'{v} {k}' for k, v in L['evidence'].items())}); "
           f"failures {', '.join(f'{v} {k}' for k, v in L['failures'].items())}", "",
           "| Phase | Passed / tasks | Mandatory still open | Gate |", "|---|---|---|---|"]
    for ph, v in (p.get("phases") or {}).items():
        out.append(f"| {ph} | {v['passed']} / {v['tasks']} | {len(v['gate'].get('not_passed', []))} of "
                   f"{v['gate'].get('required')} | {'passed' if v['gate'].get('qualifies') else 'not passed'} |")
    out += ["", f"V2 tasks: **{sum(s == 'PASSED' for _, s, _ in L['v2'])} of {len(L['v2'])} passed**", "",
            "| Task | State | Title |", "|---|---|---|", *[f"| {t} | {s} | {title} |" for t, s, title in L["v2"]],
            "", "| Acceptance run (UTC) | Task | Exit | Topic |", "|---|---|---|---|",
            *[f"| {r['utc']} | {r['task']} | {r['exit']} | {r['topic']} |" for r in L["acceptance_runs"]], "", "## Shared memory", ""]
    out += [f"- {k}: {v}" for k, v in (M or {}).items()]
    kb = root / "docs/qualification/v2-retrieval-known-item.json"
    if kb.is_file():
        k = json.loads(kb.read_text())
        out += ["", f"## Known-item retrieval ({k['sections']} queries, {k['papers']} papers; {k['caveat']})", "",
                "| Method | Recall@1 | Recall@5 | MRR |", "|---|---|---|---|",
                *[f"| {m} | {v['recall@1']} | {v['recall@5']} | {v['mrr']} |" for m, v in k["metrics"].items()]]
    out += ["", f"ADRs: {len(list((root / 'docs/adr').glob('ADR-*.md')))}"]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    print(render())
