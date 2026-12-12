"""Task state machine for the engineering Task Ledger."""

from __future__ import annotations

from enum import StrEnum


class TaskState(StrEnum):
    PENDING = "PENDING"
    READY = "READY"
    IN_PROGRESS = "IN_PROGRESS"
    IMPLEMENTED = "IMPLEMENTED"
    VALIDATING = "VALIDATING"
    PASSED = "PASSED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    DEFERRED = "DEFERRED"


S = TaskState

ALLOWED_TRANSITIONS: dict[TaskState, frozenset[TaskState]] = {
    S.PENDING: frozenset({S.READY, S.BLOCKED, S.DEFERRED}),
    S.READY: frozenset({S.IN_PROGRESS, S.PENDING, S.BLOCKED, S.DEFERRED}),
    S.IN_PROGRESS: frozenset({S.IMPLEMENTED, S.FAILED, S.BLOCKED, S.REVIEW_REQUIRED}),
    S.IMPLEMENTED: frozenset({S.VALIDATING, S.IN_PROGRESS, S.REVIEW_REQUIRED}),
    S.VALIDATING: frozenset({S.PASSED, S.FAILED, S.IN_PROGRESS, S.REVIEW_REQUIRED}),
    # A PASSED task can only be re-opened for review (e.g. its watched inputs changed).
    S.PASSED: frozenset({S.REVIEW_REQUIRED}),
    S.FAILED: frozenset({S.IN_PROGRESS, S.READY, S.BLOCKED, S.DEFERRED}),
    S.BLOCKED: frozenset({S.PENDING, S.READY, S.DEFERRED}),
    S.REVIEW_REQUIRED: frozenset({S.IN_PROGRESS, S.VALIDATING, S.FAILED, S.BLOCKED}),
    S.DEFERRED: frozenset({S.PENDING}),
}

# States in which a task holds (or should hold) an execution lease.
LEASED_STATES = frozenset({S.IN_PROGRESS, S.VALIDATING})

# Entering one of these states starts a new evidence epoch: evidence recorded
# earlier no longer counts toward PASSED.
EPOCH_STATES = frozenset({S.IN_PROGRESS, S.REVIEW_REQUIRED})

# Evidence kinds whose recorded command must have exited 0 to count.
COMMAND_KINDS = frozenset({"test", "build", "benchmark", "qualification", "probe", "environment"})

EVIDENCE_KINDS = frozenset(
    {"test", "build", "benchmark", "qualification", "probe", "environment", "report", "approval", "review"}
)

EVIDENCE_DIRS = {
    "test": "tests",
    "build": "qualification",
    "benchmark": "benchmarks",
    "qualification": "qualification",
    "probe": "probes",
    "environment": "environment",
    "report": "reports",
    "approval": "qualification",
    "review": "qualification",
}


class TransitionError(RuntimeError):
    """Raised when a requested transition violates the state machine or a gate."""


def check_transition(prev: TaskState, new: TaskState) -> None:
    if new not in ALLOWED_TRANSITIONS[prev]:
        allowed = ", ".join(sorted(ALLOWED_TRANSITIONS[prev]))
        raise TransitionError(f"illegal transition {prev} -> {new}; allowed from {prev}: {allowed}")
