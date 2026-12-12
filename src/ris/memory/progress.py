"""Weighted progress and phase qualification computed only from the ledger."""

from __future__ import annotations

from ris.memory.ledger import Ledger
from ris.memory.states import TaskState

V1_PHASES = ("P0", "P1", "P2", "P3", "P4", "P5", "P6", "P7")
IMPLEMENTED_OR_BETTER = {TaskState.IMPLEMENTED, TaskState.VALIDATING, TaskState.PASSED}


def is_gate(task: dict) -> bool:
    return task["task_id"].endswith(".G")


def applicable(task: dict, profile: str) -> bool:
    return profile in task["profiles"]


def progress(ledger: Ledger, profile: str | None = None) -> dict:
    profile = profile or ledger.meta("active_profile", "C")
    tasks = [t for t in ledger.tasks() if t["phase_id"] in V1_PHASES and applicable(t, profile)]
    tasks = [t for t in tasks if t["state"] != TaskState.DEFERRED]
    total = sum(t["weight"] for t in tasks) or 1.0
    passed = sum(t["weight"] for t in tasks if t["state"] == TaskState.PASSED)
    implemented = sum(t["weight"] for t in tasks if t["state"] in IMPLEMENTED_OR_BETTER)
    by_state: dict[str, int] = {}
    for t in tasks:
        by_state[t["state"]] = by_state.get(t["state"], 0) + 1
    phases = {}
    for ph in V1_PHASES:
        pts = [t for t in tasks if t["phase_id"] == ph]
        if not pts:
            continue
        w = sum(t["weight"] for t in pts) or 1.0
        phases[ph] = {
            "tasks": len(pts),
            "passed": sum(1 for t in pts if t["state"] == TaskState.PASSED),
            "verified_weighted_pct": round(100 * sum(t["weight"] for t in pts if t["state"] == TaskState.PASSED) / w, 1),
            "gate": gate_status(ledger, ph, profile),
        }
    release = ledger.tasks(phase="P7")
    release_gate = next((t for t in release if is_gate(t)), None)
    return {
        "profile": profile,
        "basis": "weighted tasks in the Task Ledger, phases P0-P7, excluding DEFERRED and tasks not applicable to the profile",
        "total_weight": total,
        "verification_completion_pct": round(100 * passed / total, 1),
        "implementation_completion_pct": round(100 * implemented / total, 1),
        "production_ready": bool(release_gate and release_gate["state"] == TaskState.PASSED),
        "tasks_by_state": dict(sorted(by_state.items())),
        "phases": phases,
    }


def gate_status(ledger: Ledger, phase: str, profile: str | None = None) -> dict:
    """A phase qualifies when every mandatory, applicable, non-gate task is PASSED."""
    profile = profile or ledger.meta("active_profile", "C")
    tasks = [t for t in ledger.tasks(phase=phase) if not is_gate(t)]
    required = [t for t in tasks if t["mandatory"] and applicable(t, profile)]
    not_passed = [t["task_id"] for t in required if t["state"] != TaskState.PASSED]
    other_profile_blocked = [
        t["task_id"] for t in tasks if not applicable(t, profile) and t["state"] in (TaskState.BLOCKED, TaskState.FAILED)
    ]
    gate = next((t for t in ledger.tasks(phase=phase) if is_gate(t)), None)
    return {
        "phase": phase,
        "profile": profile,
        "qualifies": not not_passed and bool(required),
        "required": len(required),
        "not_passed": not_passed,
        "other_profile_blocked_or_failed": other_profile_blocked,
        "gate_task_state": gate["state"] if gate else None,
    }


def current_phase(ledger: Ledger) -> str:
    """The earliest V1 phase whose gate task has not PASSED."""
    for ph in V1_PHASES:
        gate = next((t for t in ledger.tasks(phase=ph) if is_gate(t)), None)
        if gate is None or gate["state"] != TaskState.PASSED:
            return ph
    return "V1-COMPLETE"


def next_ready(ledger: Ledger, profile: str | None = None) -> list[dict]:
    """READY tasks applicable to the profile, earliest phase first, heaviest first."""
    profile = profile or ledger.meta("active_profile", "C")
    ready = [t for t in ledger.tasks(state=TaskState.READY) if applicable(t, profile)]
    order = {p: i for i, p in enumerate(V1_PHASES)}
    return sorted(ready, key=lambda t: (order.get(t["phase_id"], 99), is_gate(t), -t["weight"], t["task_id"]))
