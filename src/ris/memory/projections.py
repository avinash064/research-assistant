"""Human-readable Markdown and JSON projections of the Task Ledger.

These files are regenerated from the ledger and must never be edited by hand;
the ledger (``.agent/ledger/tasks.sqlite``) is the only source of truth.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from ris.common.gitinfo import git_state, short
from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.memory.ledger import Ledger
from ris.memory.progress import current_phase, gate_status, next_ready, progress
from ris.memory.states import TaskState

BANNER = "<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->\n"


def _active_session(ledger: Ledger) -> dict | None:
    active = [s for s in ledger.sessions() if s["status"] == "active"]
    return active[-1] if active else None


def _last_ended_session(ledger: Ledger) -> dict | None:
    ended = [s for s in ledger.sessions() if s["status"] == "ended"]
    return ended[-1] if ended else None


def current_state(ledger: Ledger) -> dict:
    gs = git_state(ledger.git_root)
    prog = progress(ledger)
    tasks = ledger.tasks()
    ready = next_ready(ledger)
    last = _last_ended_session(ledger)
    return {
        "generated_utc": utc_now(),
        "ledger_event_seq": int(ledger.meta("jsonl_seq", "0")),
        "task_graph_id": ledger.meta("task_graph_id"),
        "active_profile": ledger.meta("active_profile"),
        "current_phase": current_phase(ledger),
        "git": gs.to_dict(),
        "progress": prog,
        "active_session": _active_session(ledger),
        "last_session": last,
        "next_ready_tasks": [t["task_id"] for t in ready[:10]],
        "in_flight": [
            {"task_id": t["task_id"], "state": t["state"], "lease_owner": t["lease_owner"],
             "execution_uncertain": t["execution_uncertain"]}
            for t in tasks
            if t["state"] in (TaskState.IN_PROGRESS, TaskState.IMPLEMENTED, TaskState.VALIDATING, TaskState.REVIEW_REQUIRED)
        ],
        "blocked": [{"task_id": t["task_id"], "reason": t["blocked_reason"]} for t in tasks if t["state"] == TaskState.BLOCKED],
        "failed": [t["task_id"] for t in tasks if t["state"] == TaskState.FAILED],
        "open_failures": [f["failure_id"] for f in ledger.failures() if f["status"] != "resolved"],
        "open_issues": [i["issue_id"] for i in ledger.issues()],
        "facts": ledger.facts(),
    }


def task_graph(ledger: Ledger) -> dict:
    return {
        "generated_utc": utc_now(),
        "task_graph_id": ledger.meta("task_graph_id"),
        "nodes": [
            {k: t[k] for k in ("task_id", "phase_id", "title", "state", "weight", "profiles", "mandatory",
                               "depends_on", "required_evidence", "acceptance", "owner_role")}
            for t in ledger.tasks()
        ],
        "edges": [{"from": d, "to": t["task_id"]} for t in ledger.tasks() for d in t["depends_on"]],
    }


def _progress_md(ledger: Ledger) -> str:
    prog = progress(ledger)
    lines = [BANNER, "# RIS engineering progress\n"]
    lines.append(f"- Active profile: **Plan {prog['profile']}**")
    lines.append(f"- Current phase: **{current_phase(ledger)}**")
    lines.append(f"- Verification completion (weighted PASSED): **{prog['verification_completion_pct']}%**")
    lines.append(f"- Implementation completion (weighted IMPLEMENTED/VALIDATING/PASSED): **{prog['implementation_completion_pct']}%**")
    lines.append(f"- Production ready (P7 release gate PASSED): **{'yes' if prog['production_ready'] else 'no'}**")
    lines.append(f"- Basis: {prog['basis']}\n")
    lines.append("## Phase qualification\n")
    lines.append("| Phase | Tasks | Passed | Verified (weighted) | Gate qualifies | Gate task |")
    lines.append("|---|---|---|---|---|---|")
    for ph, info in prog["phases"].items():
        g = info["gate"]
        lines.append(f"| {ph} | {info['tasks']} | {info['passed']} | {info['verified_weighted_pct']}% | "
                     f"{'yes' if g['qualifies'] else 'no'} | {g['gate_task_state']} |")
    lines.append("\n## Tasks\n")
    lines.append("| Task | Title | State | Weight | Profiles | Depends on |")
    lines.append("|---|---|---|---|---|---|")
    for t in ledger.tasks():
        flag = " ⚠ uncertain" if t["execution_uncertain"] else ""
        lines.append(f"| {t['task_id']} | {t['title']} | {t['state']}{flag} | {t['weight']:g} | "
                     f"{''.join(t['profiles'])} | {', '.join(t['depends_on']) or '-'} |")
    return "\n".join(lines) + "\n"


def _blockers_md(ledger: Ledger) -> str:
    lines = [BANNER, "# Blockers\n"]
    blocked = ledger.tasks(state=TaskState.BLOCKED)
    if not blocked:
        lines.append("No BLOCKED tasks.\n")
    for t in blocked:
        lines.append(f"## {t['task_id']} — {t['title']}\n\n- Profiles: {', '.join(t['profiles'])}\n- Reason: {t['blocked_reason']}\n")
    blockers = [i for i in ledger.issues() if i["kind"] == "blocker"]
    if blockers:
        lines.append("## Open blocker issues\n")
        for i in blockers:
            lines.append(f"- **{i['issue_id']}** ({i['task_id'] or 'project'}): {i['title']} — {i['detail']}")
    return "\n".join(lines) + "\n"


def _issues_md(ledger: Ledger) -> str:
    lines = [BANNER, "# Known issues, technical debt and discrepancies\n"]
    issues = ledger.issues(status=None)
    if not issues:
        lines.append("None recorded.\n")
    for kind in ("discrepancy", "bug", "tech_debt", "risk", "blocker"):
        sel = [i for i in issues if i["kind"] == kind]
        if not sel:
            continue
        lines.append(f"## {kind}\n")
        for i in sel:
            res = f" — resolved {i['resolved_utc']}: {i['resolution']}" if i["status"] == "resolved" else ""
            lines.append(f"- **{i['issue_id']}** [{i['status']}] ({i['task_id'] or 'project'}) {i['title']}. {i['detail']}{res}")
        lines.append("")
    return "\n".join(lines) + "\n"


def _failures_md(ledger: Ledger) -> str:
    lines = [BANNER, "# Failures and failed approaches\n",
             "Do not repeat an approach listed here without addressing its recorded root cause.\n"]
    failures = ledger.failures()
    if not failures:
        lines.append("None recorded.\n")
    for f in failures:
        lines.append(f"## {f['failure_id']} [{f['status']}] {f['title']}\n")
        lines.append(f"- Task: {f['task_id'] or '-'}; categories: {', '.join(f['categories'])}")
        for label, key in (("Reproduce", "repro_command"), ("Expected", "expected"), ("Actual", "actual"),
                           ("Root-cause hypothesis", "root_cause_hypothesis"), ("Fallback", "fallback"),
                           ("Regression test", "regression_test")):
            if f[key]:
                lines.append(f"- {label}: {f[key]}")
        if f["attempted"]:
            lines.append("- Attempted: " + "; ".join(f["attempted"]))
        if f["error_excerpt"]:
            lines.append("\n```text\n" + f["error_excerpt"][-1500:] + "\n```")
        lines.append("")
    return "\n".join(lines) + "\n"


def _memory_md(ledger: Ledger) -> str:
    facts = ledger.facts()
    lines = [BANNER, "# RIS engineering memory (index)\n",
             "Authoritative state: `.agent/ledger/tasks.sqlite` (append-only mirror `events.jsonl`).",
             "Policy: `.agent/AGENTS.md`, `.agent/ARCHITECTURE_INVARIANTS.md`. Resume: `.agent/HANDOFF.md`.\n",
             f"- Active profile: Plan {ledger.meta('active_profile')}",
             f"- Current phase: {current_phase(ledger)}", ""]
    lines.append("## Architecture decisions\n")
    for d in ledger.decisions():
        lines.append(f"- **{d['adr_id']}** [{d['status']}] {d['title']} — `{d['path']}`. {d['summary']}")
    lines.append("\n## Recorded facts\n")
    for k, v in facts.items():
        text = v if isinstance(v, str) else __import__("json").dumps(v, sort_keys=True)
        if len(text) > 400:
            text = text[:400] + " …"
        lines.append(f"- `{k}`: {text}")
    return "\n".join(lines) + "\n"


def _handoff_md(ledger: Ledger) -> str:
    gs = git_state(ledger.git_root)
    prog = progress(ledger)
    last = _last_ended_session(ledger)
    active = _active_session(ledger)
    ready = next_ready(ledger)
    tasks = ledger.tasks()
    inflight = [t for t in tasks if t["state"] in (TaskState.IN_PROGRESS, TaskState.IMPLEMENTED,
                                                    TaskState.VALIDATING, TaskState.REVIEW_REQUIRED)]
    lines = [BANNER, "# Handoff\n"]
    lines.append(f"Generated {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}. "
                 f"Phase **{current_phase(ledger)}**, profile **Plan {prog['profile']}**, "
                 f"verified {prog['verification_completion_pct']}% / implemented {prog['implementation_completion_pct']}% (weighted).\n")
    lines.append(f"- Git: `{gs.branch}` @ `{short(gs.commit)}`; dirty files: {len(gs.modified) + len(gs.untracked)}")
    if active:
        lines.append(f"- Active session: `{active['session_id']}` ({active['agent']}) — not yet ended")
    if last:
        lines.append(f"- Last session `{last['session_id']}` summary: {last['summary']}")
        lines.append(f"- **Recorded next action:** {last['next_action']}")
    lines.append("\n## In flight (reconcile before resuming)\n")
    lines.extend([f"- {t['task_id']} {t['state']}{' (execution uncertain)' if t['execution_uncertain'] else ''} — {t['title']}"
                  for t in inflight] or ["- none"])
    lines.append("\n## Next READY tasks\n")
    lines.extend([f"- {t['task_id']} — {t['title']} (needs evidence: {', '.join(t['required_evidence'])})" for t in ready[:8]]
                 or ["- none (check BLOCKED/REVIEW_REQUIRED)"])
    blocked = ledger.tasks(state=TaskState.BLOCKED)
    lines.append("\n## Blocked\n")
    lines.extend([f"- {t['task_id']}: {t['blocked_reason']}" for t in blocked] or ["- none"])
    open_f = [f for f in ledger.failures() if f["status"] != "resolved"]
    lines.append("\n## Open failures\n")
    lines.extend([f"- {f['failure_id']} ({', '.join(f['categories'])}): {f['title']}" for f in open_f] or ["- none"])
    lines.append("\n## Resume\n")
    lines.append("```bash\ncd \"<repo>\"   # the 'research assistant' directory\n"
                 "uv sync --all-extras\n"
                 "uv run ris-mem session start --agent <name> --plan \"<plan>\"   # runs the startup protocol\n"
                 "uv run ris-mem ready\n"
                 "uv run ris-mem claim <TASK>\n```")
    return "\n".join(lines) + "\n"


def write_projections(ledger: Ledger) -> list[Path]:
    a = ledger.agent_dir
    outputs = {
        a / "CURRENT_STATE.json": current_state(ledger),
        a / "TASK_GRAPH.json": task_graph(ledger),
    }
    texts = {
        a / "PROGRESS.md": _progress_md(ledger),
        a / "BLOCKERS.md": _blockers_md(ledger),
        a / "KNOWN_ISSUES.md": _issues_md(ledger),
        a / "FAILED_APPROACHES.md": _failures_md(ledger),
        a / "MEMORY.md": _memory_md(ledger),
        a / "HANDOFF.md": _handoff_md(ledger),
    }
    for path, obj in outputs.items():
        atomic_write_json(path, obj)
    for path, text in texts.items():
        atomic_write_text(path, text)
    return list(outputs) + list(texts)


def write_checkpoint(ledger: Ledger, session_id: str, note: str = "") -> Path:
    gs = git_state(ledger.git_root)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = ledger.agent_dir / "checkpoints" / f"{stamp}_{session_id}.json"
    atomic_write_json(path, {
        "checkpoint_utc": utc_now(),
        "session_id": session_id,
        "note": note,
        "git": gs.to_dict(),
        "ledger_event_seq": int(ledger.meta("jsonl_seq", "0")),
        "task_states": {t["task_id"]: t["state"] for t in ledger.tasks()},
        "evidence_count": len(ledger.evidence()),
        "phase_gates": {ph: gate_status(ledger, ph) for ph in ("P0", "P1", "P2", "P3", "P4", "P5", "P6", "P7")},
    })
    return path
