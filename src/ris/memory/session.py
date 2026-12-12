"""Session startup and termination protocols (master prompt sections 11 and 25)."""

from __future__ import annotations

from pathlib import Path

from ris.common.gitinfo import git_state
from ris.common.io import atomic_write_json, utc_now
from ris.memory.ledger import Ledger
from ris.memory.progress import current_phase, next_ready
from ris.memory.projections import write_checkpoint, write_projections
from ris.memory.states import TaskState

ACTIVE_FILE = "sessions/ACTIVE.json"


def active_session_id(ledger: Ledger) -> str | None:
    path = ledger.agent_dir / ACTIVE_FILE
    if not path.exists():
        return None
    import json

    sid = json.loads(path.read_text())["session_id"]
    rows = [s for s in ledger.sessions() if s["session_id"] == sid and s["status"] == "active"]
    return sid if rows else None


def startup(ledger: Ledger, *, agent: str, plan: str) -> dict:
    """Run the startup protocol and return a report.

    1. Repair the JSONL mirror. 2. Close sessions that never ended (their tasks'
    leases are reconciled below). 3. Inspect Git. 4. Expired leases make
    execution uncertain. 5. Watched-input drift reopens PASSED tasks.
    6. Readiness refresh. 7. Record the session and plan.
    """
    repaired = ledger.flush_jsonl()
    stale = [s for s in ledger.sessions() if s["status"] == "active"]
    session_id = ledger.start_session(agent, plan)
    for s in stale:
        with ledger._tx() as c:  # noqa: SLF001 - protocol-level repair inside the ledger package
            c.execute("UPDATE sessions SET status='abandoned', ended_utc=? WHERE session_id=?", (utc_now(), s["session_id"]))
            ledger._append_event(c, "session_abandoned", session_id=session_id,  # noqa: SLF001
                                 reason=f"{s['session_id']} never ran the termination protocol")
    ledger.flush_jsonl()
    uncertain = ledger.reconcile_leases(session_id=session_id)
    drifted = ledger.detect_drift(session_id=session_id)
    readiness = ledger.refresh_readiness(session_id=session_id)
    gs = git_state(ledger.git_root)
    atomic_write_json(ledger.agent_dir / ACTIVE_FILE, {"session_id": session_id, "agent": agent, "started_utc": utc_now()})
    report = {
        "session_id": session_id,
        "jsonl_events_repaired": repaired,
        "abandoned_sessions": [s["session_id"] for s in stale],
        "execution_uncertain": uncertain,
        "revalidation_required": drifted,
        "readiness": readiness,
        "git": gs.to_dict(),
        "current_phase": current_phase(ledger),
        "review_required": [t["task_id"] for t in ledger.tasks(state=TaskState.REVIEW_REQUIRED)],
        "failed": [t["task_id"] for t in ledger.tasks(state=TaskState.FAILED)],
        "blocked": [t["task_id"] for t in ledger.tasks(state=TaskState.BLOCKED)],
        "next_ready": [t["task_id"] for t in next_ready(ledger)[:8]],
        "integrity": ledger.verify(),
    }
    atomic_write_json(ledger.agent_dir / "sessions" / f"{session_id}.json", {"startup": report, "plan": plan})
    write_projections(ledger)
    return report


def terminate(ledger: Ledger, session_id: str, *, summary: str, next_action: str) -> dict:
    """Persist everything needed for another agent to resume without this conversation."""
    integrity = ledger.verify()
    ledger.end_session(session_id, summary=summary, next_action=next_action)
    checkpoint = write_checkpoint(ledger, session_id, note=summary)
    projections = write_projections(ledger)
    session_file = ledger.agent_dir / "sessions" / f"{session_id}.json"
    import json

    data = json.loads(session_file.read_text()) if session_file.exists() else {}
    data["termination"] = {
        "ended_utc": utc_now(), "summary": summary, "next_action": next_action,
        "checkpoint": str(checkpoint.relative_to(ledger.root)), "integrity": integrity,
        "git": git_state(ledger.git_root).to_dict(),
    }
    atomic_write_json(session_file, data)
    active = ledger.agent_dir / ACTIVE_FILE
    if active.exists():
        active.unlink()
    return {"checkpoint": str(checkpoint), "projections": [str(Path(p).name) for p in projections], "integrity": integrity}
