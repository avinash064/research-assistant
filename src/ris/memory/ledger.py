"""Authoritative engineering Task Ledger (SQLite) with an append-only event log.

Invariants enforced here:

* Every mutation appends an event row in the same SQLite transaction.
* Events are mirrored to ``events.jsonl`` after commit; a crash between the
  commit and the mirror write is repaired on the next open (``flush_jsonl``).
* A task reaches PASSED only when (a) all dependencies are PASSED and (b) every
  required evidence kind is backed by an evidence record from the task's
  current epoch whose file still exists with a matching SHA-256 and, for
  command evidence, exit code 0.
* Command evidence is produced by the ledger itself running the command, so an
  agent cannot mark a task complete by assertion.
* Leases: IN_PROGRESS/VALIDATING tasks carry a lease; expired leases make the
  execution state uncertain and force REVIEW_REQUIRED.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shlex
import sqlite3
import subprocess
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

from ris.common.gitinfo import git_state
from ris.common.io import append_line_durable, canonical_json, sha256_file, utc_now
from ris.common.redact import redact, redact_obj
from ris.memory.states import (
    COMMAND_KINDS,
    EPOCH_STATES,
    EVIDENCE_DIRS,
    EVIDENCE_KINDS,
    LEASED_STATES,
    TaskState,
    TransitionError,
    check_transition,
)

SCHEMA_VERSION = 1
SYSTEM_SESSION = "system"

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    phase_id TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    owner_role TEXT NOT NULL DEFAULT '',
    weight REAL NOT NULL DEFAULT 1.0,
    profiles TEXT NOT NULL DEFAULT '["A","B","C"]',
    mandatory INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL,
    acceptance TEXT NOT NULL DEFAULT '[]',
    required_evidence TEXT NOT NULL DEFAULT '[]',
    depends_on TEXT NOT NULL DEFAULT '[]',
    watch_paths TEXT NOT NULL DEFAULT '[]',
    lease_owner TEXT,
    lease_expires_utc TEXT,
    execution_uncertain INTEGER NOT NULL DEFAULT 0,
    epoch_seq INTEGER NOT NULL DEFAULT 0,
    validated_fingerprint TEXT,
    blocked_reason TEXT,
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL,
    task_id TEXT,
    phase_id TEXT,
    prev_state TEXT,
    new_state TEXT,
    session_id TEXT NOT NULL,
    ts_utc TEXT NOT NULL,
    git_commit TEXT,
    evidence_refs TEXT NOT NULL DEFAULT '[]',
    reason TEXT NOT NULL DEFAULT '',
    remaining_deps TEXT NOT NULL DEFAULT '[]',
    payload TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS evidence (
    evidence_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(task_id),
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    command TEXT,
    exit_code INTEGER,
    duration_s REAL,
    approver TEXT,
    ledger_seq INTEGER NOT NULL,
    git_commit TEXT,
    session_id TEXT NOT NULL,
    recorded_utc TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS evidence_task ON evidence(task_id, kind);

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    agent TEXT NOT NULL,
    started_utc TEXT NOT NULL,
    ended_utc TEXT,
    git_branch TEXT,
    git_commit_start TEXT,
    git_commit_end TEXT,
    dirty_files TEXT NOT NULL DEFAULT '[]',
    plan TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    next_action TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS failures (
    failure_id TEXT PRIMARY KEY,
    task_id TEXT,
    categories TEXT NOT NULL,
    title TEXT NOT NULL,
    repro_command TEXT NOT NULL DEFAULT '',
    expected TEXT NOT NULL DEFAULT '',
    actual TEXT NOT NULL DEFAULT '',
    error_excerpt TEXT NOT NULL DEFAULT '',
    environment TEXT NOT NULL DEFAULT '{}',
    root_cause_hypothesis TEXT NOT NULL DEFAULT '',
    attempted TEXT NOT NULL DEFAULT '[]',
    fallback TEXT NOT NULL DEFAULT '',
    regression_test TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS issues (
    issue_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    task_id TEXT,
    status TEXT NOT NULL,
    created_utc TEXT NOT NULL,
    resolved_utc TEXT,
    resolution TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS decisions (
    adr_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    path TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    recorded_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS facts (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    updated_utc TEXT NOT NULL
);
"""

FAILURE_CATEGORIES = frozenset(
    {
        "architecture", "provider", "network", "dependency", "hardware", "data_quality",
        "scientific_reasoning", "citation", "code_execution", "workflow_consistency",
        "publication", "security",
    }
)


@dataclass
class EvidenceCheck:
    kind: str
    ok: bool
    detail: str
    evidence_id: str | None = None


class LedgerError(RuntimeError):
    pass


def _loads(value: str | None, default: Any) -> Any:
    if value is None:
        return default
    return json.loads(value)


def _parse_utc(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)


class Ledger:
    """Task Ledger bound to a repository root (``<root>/.agent``)."""

    read_only = False

    @classmethod
    def open_readonly(cls, root: str | Path) -> "Ledger":
        """Open an existing ledger for reading only (dashboards, reports).

        Creates nothing, repairs nothing and never writes. The SQLite connection is opened with ``mode=ro``,
        so every mutating method fails with ``sqlite3.OperationalError``.
        """
        self = cls.__new__(cls)
        self.root = Path(root).resolve()
        self.git_root = self.root
        self.agent_dir = self.root / ".agent"
        self.ledger_dir = self.agent_dir / "ledger"
        self.db_path = self.ledger_dir / "tasks.sqlite"
        self.jsonl_path = self.ledger_dir / "events.jsonl"
        if not self.db_path.exists():
            raise LedgerError(f"no ledger at {self.db_path}")
        self.conn = sqlite3.connect(f"{self.db_path.as_uri()}?mode=ro", uri=True, isolation_level=None, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.read_only = True
        return self

    def __init__(self, root: str | Path, *, git_root: str | Path | None = None):
        self.root = Path(root).resolve()
        self.git_root = Path(git_root).resolve() if git_root else self.root
        self.agent_dir = self.root / ".agent"
        self.ledger_dir = self.agent_dir / "ledger"
        self.ledger_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.ledger_dir / "tasks.sqlite"
        self.jsonl_path = self.ledger_dir / "events.jsonl"
        self.conn = sqlite3.connect(self.db_path, isolation_level=None, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=DELETE")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.executescript(SCHEMA)
        with self._tx() as c:
            c.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
            c.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('jsonl_seq', '0')")
            c.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('active_profile', 'C')")
        self.flush_jsonl()

    # ------------------------------------------------------------------ infra
    def close(self) -> None:
        self.conn.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            yield self.conn
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise
        else:
            self.conn.execute("COMMIT")

    def _commit_sha(self) -> str | None:
        try:
            return git_state(self.git_root).commit
        except Exception:  # git missing or timed out: record unknown rather than fail
            return None

    def meta(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def _set_meta(self, c: sqlite3.Connection, key: str, value: str) -> None:
        c.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )

    def _append_event(
        self,
        c: sqlite3.Connection,
        event_type: str,
        *,
        session_id: str,
        task_id: str | None = None,
        prev_state: str | None = None,
        new_state: str | None = None,
        reason: str = "",
        evidence_refs: list[str] | None = None,
        payload: dict | None = None,
    ) -> int:
        phase_id = None
        remaining: list[str] = []
        if task_id:
            row = c.execute("SELECT phase_id, depends_on FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            if row:
                phase_id = row["phase_id"]
                remaining = self._unmet_deps(c, _loads(row["depends_on"], []))
        cur = c.execute(
            """INSERT INTO events(event_id, event_type, task_id, phase_id, prev_state, new_state,
                                  session_id, ts_utc, git_commit, evidence_refs, reason,
                                  remaining_deps, payload)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                str(uuid.uuid4()),
                event_type,
                task_id,
                phase_id,
                prev_state,
                new_state,
                session_id,
                utc_now(),
                self._commit_sha(),
                canonical_json(evidence_refs or []),
                redact(reason),
                canonical_json(remaining),
                canonical_json(redact_obj(payload or {})),
            ),
        )
        return int(cur.lastrowid)

    def flush_jsonl(self) -> int:
        """Mirror committed events not yet in events.jsonl. Returns lines written."""
        last = int(self.meta("jsonl_seq", "0"))
        rows = self.conn.execute("SELECT * FROM events WHERE seq > ? ORDER BY seq", (last,)).fetchall()
        for row in rows:
            record = dict(row)
            for key in ("evidence_refs", "remaining_deps", "payload"):
                record[key] = json.loads(record[key])
            append_line_durable(self.jsonl_path, canonical_json(record))
            with self._tx() as c:
                self._set_meta(c, "jsonl_seq", str(row["seq"]))
        return len(rows)

    # ------------------------------------------------------------------ tasks
    @staticmethod
    def _unmet_deps(c: sqlite3.Connection, deps: list[str]) -> list[str]:
        if not deps:
            return []
        q = f"SELECT task_id, state FROM tasks WHERE task_id IN ({','.join('?' * len(deps))})"
        states = {r["task_id"]: r["state"] for r in c.execute(q, deps).fetchall()}
        return [d for d in deps if states.get(d) != TaskState.PASSED]

    def task(self, task_id: str) -> dict:
        row = self.conn.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if not row:
            raise LedgerError(f"unknown task {task_id}")
        return self._task_dict(row)

    @staticmethod
    def _task_dict(row: sqlite3.Row) -> dict:
        d = dict(row)
        for key in ("profiles", "acceptance", "required_evidence", "depends_on", "watch_paths"):
            d[key] = json.loads(d[key])
        d["mandatory"] = bool(d["mandatory"])
        d["execution_uncertain"] = bool(d["execution_uncertain"])
        return d

    def tasks(self, *, phase: str | None = None, state: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM tasks WHERE 1=1", []
        if phase:
            q += " AND phase_id=?"
            args.append(phase)
        if state:
            q += " AND state=?"
            args.append(state)
        q += " ORDER BY phase_id, task_id"
        return [self._task_dict(r) for r in self.conn.execute(q, args).fetchall()]

    def seed(self, graph: dict, *, session_id: str = SYSTEM_SESSION) -> list[str]:
        """Idempotently add tasks from a task-graph document. Existing tasks are untouched."""
        added: list[str] = []
        known = {t["task_id"] for t in graph["tasks"]}
        for t in graph["tasks"]:
            for dep in t.get("depends_on", []):
                if dep not in known and not self.conn.execute(
                    "SELECT 1 FROM tasks WHERE task_id=?", (dep,)
                ).fetchone():
                    raise LedgerError(f"{t['task_id']} depends on unknown task {dep}")
        self._check_acyclic(graph["tasks"])
        with self._tx() as c:
            for t in graph["tasks"]:
                if c.execute("SELECT 1 FROM tasks WHERE task_id=?", (t["task_id"],)).fetchone():
                    continue
                for kind in t.get("required_evidence", []):
                    if kind not in EVIDENCE_KINDS:
                        raise LedgerError(f"{t['task_id']}: unknown evidence kind {kind}")
                initial = t.get("initial_state", TaskState.PENDING)
                now = utc_now()
                c.execute(
                    """INSERT INTO tasks(task_id, phase_id, title, description, owner_role, weight,
                           profiles, mandatory, state, acceptance, required_evidence, depends_on,
                           watch_paths, created_utc, updated_utc)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        t["task_id"], t["phase_id"], t["title"], t.get("description", ""),
                        t.get("owner_role", ""), float(t.get("weight", 1.0)),
                        canonical_json(t.get("profiles", ["A", "B", "C"])),
                        int(t.get("mandatory", True)), str(initial),
                        canonical_json(t.get("acceptance", [])),
                        canonical_json(t.get("required_evidence", [])),
                        canonical_json(t.get("depends_on", [])),
                        canonical_json(t.get("watch_paths", [])), now, now,
                    ),
                )
                self._append_event(
                    c, "task_created", session_id=session_id, task_id=t["task_id"],
                    new_state=str(initial), reason=f"seeded from task graph {graph.get('graph_id', '?')}",
                )
                added.append(t["task_id"])
            self._set_meta(c, "task_graph_id", graph.get("graph_id", "unknown"))
        self.flush_jsonl()
        return added

    @staticmethod
    def _check_acyclic(tasks: list[dict]) -> None:
        deps = {t["task_id"]: list(t.get("depends_on", [])) for t in tasks}
        state: dict[str, int] = {}

        def visit(node: str, stack: list[str]) -> None:
            mark = state.get(node, 0)
            if mark == 1:
                raise LedgerError("dependency cycle: " + " -> ".join(stack + [node]))
            if mark == 2:
                return
            state[node] = 1
            for d in deps.get(node, []):
                visit(d, stack + [node])
            state[node] = 2

        for node in deps:
            visit(node, [])

    def transition(
        self,
        task_id: str,
        new_state: TaskState | str,
        *,
        session_id: str,
        reason: str,
        blocked_reason: str | None = None,
    ) -> dict:
        new_state = TaskState(new_state)
        if not reason.strip():
            raise TransitionError("a transition reason is required")
        with self._tx() as c:
            row = c.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            if not row:
                raise LedgerError(f"unknown task {task_id}")
            task = self._task_dict(row)
            prev = TaskState(task["state"])
            check_transition(prev, new_state)
            owner, expires = task["lease_owner"], task["lease_expires_utc"]
            if (
                owner and owner != session_id and session_id != SYSTEM_SESSION
                and expires and _parse_utc(expires) > datetime.now(UTC)
            ):
                raise TransitionError(f"{task_id} is leased by {owner} until {expires}")
            evidence_refs: list[str] = []
            fingerprint = task["validated_fingerprint"]
            if new_state == TaskState.PASSED:
                unmet = self._unmet_deps(c, task["depends_on"])
                if unmet:
                    raise TransitionError(f"{task_id}: dependencies not PASSED: {', '.join(unmet)}")
                checks = self._evidence_checks(c, task)
                failed = [ch for ch in checks if not ch.ok]
                if failed:
                    detail = "; ".join(f"{ch.kind}: {ch.detail}" for ch in failed)
                    raise TransitionError(f"{task_id}: evidence gate not satisfied: {detail}")
                evidence_refs = [ch.evidence_id for ch in checks if ch.evidence_id]
                fingerprint = self.fingerprint(task["watch_paths"])
            if new_state == TaskState.IN_PROGRESS and session_id == SYSTEM_SESSION:
                raise TransitionError("IN_PROGRESS requires a real session (use claim)")
            if new_state == TaskState.BLOCKED and not (blocked_reason or reason):
                raise TransitionError("BLOCKED requires a reason")
            seq = self._append_event(
                c, "transition", session_id=session_id, task_id=task_id,
                prev_state=prev, new_state=new_state, reason=reason, evidence_refs=evidence_refs,
            )
            sets = {"state": str(new_state), "updated_utc": utc_now()}
            if new_state in EPOCH_STATES:
                sets["epoch_seq"] = seq
            if new_state not in LEASED_STATES | {TaskState.IMPLEMENTED}:
                sets["lease_owner"] = None
                sets["lease_expires_utc"] = None
            if new_state == TaskState.PASSED:
                sets["validated_fingerprint"] = fingerprint
                sets["execution_uncertain"] = 0
            if new_state == TaskState.BLOCKED:
                sets["blocked_reason"] = redact(blocked_reason or reason)
            elif prev == TaskState.BLOCKED:
                sets["blocked_reason"] = None
            assignments = ", ".join(f"{k}=?" for k in sets)
            c.execute(f"UPDATE tasks SET {assignments} WHERE task_id=?", (*sets.values(), task_id))
        self.flush_jsonl()
        return self.task(task_id)

    # ----------------------------------------------------------------- leases
    def claim(self, task_id: str, *, session_id: str, ttl_s: int = 4 * 3600, reason: str = "") -> dict:
        """Acquire an execution lease and move the task to IN_PROGRESS."""
        if session_id == SYSTEM_SESSION:
            raise TransitionError("claims require a real session")
        task = self.task(task_id)
        now = datetime.now(UTC)
        if task["lease_owner"] and task["lease_owner"] != session_id and task["lease_expires_utc"]:
            if _parse_utc(task["lease_expires_utc"]) > now:
                raise TransitionError(f"{task_id} is leased by {task['lease_owner']} until {task['lease_expires_utc']}")
        state = TaskState(task["state"])
        if state not in LEASED_STATES:
            unmet = self._unmet_deps(self.conn, task["depends_on"])
            if unmet:
                raise TransitionError(f"{task_id}: cannot start, unmet dependencies: {', '.join(unmet)}")
            if state not in (TaskState.READY, TaskState.FAILED, TaskState.REVIEW_REQUIRED, TaskState.IMPLEMENTED):
                raise TransitionError(f"{task_id} in state {state} cannot be claimed")
            self.transition(task_id, TaskState.IN_PROGRESS, session_id=session_id,
                            reason=reason or "claimed for execution")
        expires = (now + timedelta(seconds=ttl_s)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        with self._tx() as c:
            c.execute(
                "UPDATE tasks SET lease_owner=?, lease_expires_utc=?, execution_uncertain=0, updated_utc=? WHERE task_id=?",
                (session_id, expires, utc_now(), task_id),
            )
            self._append_event(c, "lease_acquired", session_id=session_id, task_id=task_id,
                               reason=f"lease until {expires}", payload={"ttl_s": ttl_s})
        self.flush_jsonl()
        return self.task(task_id)

    def reconcile_leases(self, *, session_id: str, now: datetime | None = None) -> list[str]:
        """Expired leases => execution state uncertain => REVIEW_REQUIRED."""
        now = now or datetime.now(UTC)
        flagged: list[str] = []
        for task in self.tasks():
            if TaskState(task["state"]) not in LEASED_STATES:
                continue
            expired = (not task["lease_expires_utc"]) or _parse_utc(task["lease_expires_utc"]) <= now
            if not expired:
                continue
            with self._tx() as c:
                # Release the lease judged expired so the reviewing session can act on the task.
                c.execute(
                    "UPDATE tasks SET execution_uncertain=1, lease_owner=NULL, lease_expires_utc=NULL WHERE task_id=?",
                    (task["task_id"],),
                )
                self._append_event(c, "lease_expired", session_id=session_id, task_id=task["task_id"],
                                   reason=f"lease of {task['lease_owner']} expired at {task['lease_expires_utc']}")
            self.transition(
                task["task_id"], TaskState.REVIEW_REQUIRED, session_id=session_id,
                reason=(f"lease held by {task['lease_owner']} expired at {task['lease_expires_utc']}; "
                        "execution state uncertain: reconcile repository and evidence before resuming"),
            )
            flagged.append(task["task_id"])
        return flagged

    # -------------------------------------------------------- readiness/drift
    def refresh_readiness(self, *, session_id: str = SYSTEM_SESSION) -> dict[str, list[str]]:
        promoted, demoted = [], []
        for task in self.tasks():
            state = TaskState(task["state"])
            unmet = self._unmet_deps(self.conn, task["depends_on"])
            if state == TaskState.PENDING and not unmet:
                self.transition(task["task_id"], TaskState.READY, session_id=session_id,
                                reason="all dependencies PASSED")
                promoted.append(task["task_id"])
            elif state == TaskState.READY and unmet:
                self.transition(task["task_id"], TaskState.PENDING, session_id=session_id,
                                reason=f"dependencies no longer PASSED: {', '.join(unmet)}")
                demoted.append(task["task_id"])
        return {"promoted": promoted, "demoted": demoted}

    def fingerprint(self, patterns: list[str]) -> str | None:
        """Content fingerprint of the files matched by the task's watch globs."""
        if not patterns:
            return None
        files: list[str] = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [d for d in dirnames if d not in {".git", ".venv", "var", "__pycache__", ".pytest_cache", ".agent"}]
            for name in filenames:
                rel = os.path.relpath(os.path.join(dirpath, name), self.root)
                if any(fnmatch.fnmatch(rel, p) for p in patterns):
                    files.append(rel)
        h = hashlib.sha256()
        for rel in sorted(files):
            h.update(rel.encode())
            h.update(b"\0")
            h.update(sha256_file(self.root / rel).encode())
            h.update(b"\n")
        return h.hexdigest()

    def detect_drift(self, *, session_id: str) -> list[str]:
        """PASSED tasks whose watched files changed since validation => REVIEW_REQUIRED."""
        drifted = []
        for task in self.tasks(state=TaskState.PASSED):
            if not task["watch_paths"] or not task["validated_fingerprint"]:
                continue
            current = self.fingerprint(task["watch_paths"])
            if current != task["validated_fingerprint"]:
                self.transition(task["task_id"], TaskState.REVIEW_REQUIRED, session_id=session_id,
                                reason="watched inputs changed since validation; acceptance gate must be re-verified")
                drifted.append(task["task_id"])
        return drifted

    # --------------------------------------------------------------- evidence
    def _evidence_path(self, kind: str, task_id: str, suffix: str) -> Path:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        safe_task = task_id.replace("/", "_")
        return self.agent_dir / "evidence" / EVIDENCE_DIRS[kind] / f"{safe_task}__{kind}__{stamp}{suffix}"

    def _insert_evidence(
        self, *, task_id: str, kind: str, path: Path, summary: str, session_id: str,
        command: str | None = None, exit_code: int | None = None, duration_s: float | None = None,
        approver: str | None = None,
    ) -> str:
        if kind not in EVIDENCE_KINDS:
            raise LedgerError(f"unknown evidence kind {kind}")
        self.task(task_id)  # existence check
        evidence_id = f"EV-{uuid.uuid4().hex[:12]}"
        rel = os.path.relpath(path, self.root)
        digest = sha256_file(path)
        size = path.stat().st_size
        with self._tx() as c:
            seq = self._append_event(
                c, "evidence_recorded", session_id=session_id, task_id=task_id,
                reason=f"{kind}: {summary}"[:500], evidence_refs=[evidence_id],
                payload={"path": rel, "sha256": digest, "exit_code": exit_code, "command": command},
            )
            c.execute(
                """INSERT INTO evidence(evidence_id, task_id, kind, path, sha256, bytes, summary, command,
                       exit_code, duration_s, approver, ledger_seq, git_commit, session_id, recorded_utc)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (evidence_id, task_id, kind, rel, digest, size, redact(summary),
                 redact(command) if command else None, exit_code, duration_s, approver, seq,
                 self._commit_sha(), session_id, utc_now()),
            )
        self.flush_jsonl()
        return evidence_id

    def record_command(
        self, task_id: str, kind: str, argv: list[str], *, session_id: str, summary: str = "",
        cwd: str | Path | None = None, timeout_s: int = 3600, env: dict[str, str] | None = None,
    ) -> dict:
        """Run a command, capture redacted output as an evidence file and record it."""
        if kind not in COMMAND_KINDS:
            raise LedgerError(f"{kind} is not a command evidence kind")
        cwd = Path(cwd or self.root)
        path = self._evidence_path(kind, task_id, ".log")
        path.parent.mkdir(parents=True, exist_ok=True)
        cmd_str = shlex.join(argv)
        started = time.monotonic()
        try:
            proc = subprocess.run(
                argv, cwd=cwd, capture_output=True, text=True, timeout=timeout_s,
                env={**os.environ, **(env or {})},
            )
            exit_code, out, err = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as exc:
            exit_code = 124
            out = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            err = (exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or "")) + f"\nTIMEOUT after {timeout_s}s"
        except FileNotFoundError as exc:
            exit_code, out, err = 127, "", str(exc)
        duration = time.monotonic() - started
        header = {
            "task_id": task_id, "kind": kind, "command": cmd_str,
            "cwd": os.path.relpath(cwd, self.root) if cwd.is_relative_to(self.root) else str(cwd),
            "exit_code": exit_code, "duration_s": round(duration, 3), "git_commit": self._commit_sha(),
            "recorded_utc": utc_now(), "session_id": session_id,
        }
        body = (
            "# RIS evidence record (generated by the Task Ledger; do not edit)\n"
            + json.dumps(header, indent=2) + "\n\n## stdout\n" + out + "\n## stderr\n" + err + "\n"
        )
        path.write_text(redact(body), encoding="utf-8")
        evidence_id = self._insert_evidence(
            task_id=task_id, kind=kind, path=path, session_id=session_id,
            summary=summary or f"{cmd_str} -> exit {exit_code}", command=cmd_str,
            exit_code=exit_code, duration_s=round(duration, 3),
        )
        return {"evidence_id": evidence_id, "path": str(path), "exit_code": exit_code, "duration_s": duration,
                "stdout_tail": redact(out[-3000:]), "stderr_tail": redact(err[-2000:])}

    def record_file(self, task_id: str, kind: str, path: str | Path, *, session_id: str, summary: str,
                    approver: str | None = None) -> str:
        """Register an existing artifact (report, manifest, snapshot) as evidence."""
        path = Path(path).resolve()
        if not path.is_file():
            raise LedgerError(f"evidence file not found: {path}")
        if not path.is_relative_to(self.root):
            raise LedgerError("evidence files must live inside the repository")
        if kind in COMMAND_KINDS:
            raise LedgerError(f"{kind} evidence must be produced by record_command")
        if kind == "approval" and not approver:
            raise LedgerError("approval evidence requires a named human approver")
        return self._insert_evidence(task_id=task_id, kind=kind, path=path, session_id=session_id,
                                     summary=summary, approver=approver)

    def _evidence_checks(self, c: sqlite3.Connection, task: dict) -> list[EvidenceCheck]:
        checks = []
        for kind in task["required_evidence"]:
            rows = c.execute(
                "SELECT * FROM evidence WHERE task_id=? AND kind=? AND ledger_seq>? ORDER BY ledger_seq DESC",
                (task["task_id"], kind, task["epoch_seq"]),
            ).fetchall()
            if not rows:
                checks.append(EvidenceCheck(kind, False, "no evidence recorded in the current epoch"))
                continue
            ev = rows[0]  # most recent evidence of this kind decides
            path = self.root / ev["path"]
            if not path.is_file():
                checks.append(EvidenceCheck(kind, False, f"evidence file missing: {ev['path']}", ev["evidence_id"]))
            elif sha256_file(path) != ev["sha256"]:
                checks.append(EvidenceCheck(kind, False, f"evidence file modified: {ev['path']}", ev["evidence_id"]))
            elif kind in COMMAND_KINDS and ev["exit_code"] != 0:
                checks.append(EvidenceCheck(kind, False, f"latest command exited {ev['exit_code']}", ev["evidence_id"]))
            elif kind == "approval" and not ev["approver"]:
                checks.append(EvidenceCheck(kind, False, "approval lacks approver", ev["evidence_id"]))
            else:
                checks.append(EvidenceCheck(kind, True, f"{ev['evidence_id']} ok", ev["evidence_id"]))
        return checks

    def evidence_status(self, task_id: str) -> list[EvidenceCheck]:
        return self._evidence_checks(self.conn, self.task(task_id))

    def evidence(self, task_id: str | None = None) -> list[dict]:
        q = "SELECT * FROM evidence" + (" WHERE task_id=?" if task_id else "") + " ORDER BY ledger_seq"
        return [dict(r) for r in self.conn.execute(q, (task_id,) if task_id else ()).fetchall()]

    # --------------------------------------------------------------- sessions
    def start_session(self, agent: str, plan: str = "") -> str:
        session_id = f"S-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
        gs = git_state(self.git_root)
        with self._tx() as c:
            c.execute(
                """INSERT INTO sessions(session_id, agent, started_utc, git_branch, git_commit_start,
                       dirty_files, plan, status) VALUES (?,?,?,?,?,?,?,?)""",
                (session_id, agent, utc_now(), gs.branch, gs.commit,
                 canonical_json(gs.modified + gs.untracked), redact(plan), "active"),
            )
            self._append_event(c, "session_started", session_id=session_id, reason=f"agent={agent}",
                               payload={"git": gs.to_dict(), "plan": plan})
        self.flush_jsonl()
        return session_id

    def end_session(self, session_id: str, *, summary: str, next_action: str) -> None:
        gs = git_state(self.git_root)
        with self._tx() as c:
            c.execute(
                "UPDATE sessions SET ended_utc=?, git_commit_end=?, summary=?, next_action=?, status='ended' WHERE session_id=?",
                (utc_now(), gs.commit, redact(summary), redact(next_action), session_id),
            )
            self._append_event(c, "session_ended", session_id=session_id, reason=summary[:500],
                               payload={"next_action": next_action, "git": gs.to_dict()})
        self.flush_jsonl()

    def sessions(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM sessions ORDER BY started_utc").fetchall()]

    # ---------------------------------------------------- failures and issues
    def record_failure(self, *, session_id: str, title: str, categories: list[str], task_id: str | None = None,
                       repro_command: str = "", expected: str = "", actual: str = "", error_excerpt: str = "",
                       environment: dict | None = None, root_cause_hypothesis: str = "",
                       attempted: list[str] | None = None, fallback: str = "", regression_test: str = "",
                       status: str = "open") -> str:
        bad = set(categories) - FAILURE_CATEGORIES
        if bad or not categories:
            raise LedgerError(f"invalid failure categories {sorted(bad) or categories}; allowed: {sorted(FAILURE_CATEGORIES)}")
        failure_id = f"F-{uuid.uuid4().hex[:8]}"
        now = utc_now()
        with self._tx() as c:
            c.execute(
                """INSERT INTO failures(failure_id, task_id, categories, title, repro_command, expected, actual,
                       error_excerpt, environment, root_cause_hypothesis, attempted, fallback, regression_test,
                       status, created_utc, updated_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (failure_id, task_id, canonical_json(sorted(categories)), redact(title), redact(repro_command),
                 redact(expected), redact(actual), redact(error_excerpt[-4000:]),
                 canonical_json(redact_obj(environment or {})), redact(root_cause_hypothesis),
                 canonical_json(redact_obj(attempted or [])), redact(fallback), redact(regression_test),
                 status, now, now),
            )
            self._append_event(c, "failure_recorded", session_id=session_id, task_id=task_id,
                               reason=title, payload={"failure_id": failure_id, "categories": categories})
        self.flush_jsonl()
        return failure_id

    def update_failure(self, failure_id: str, *, session_id: str, **fields: Any) -> None:
        allowed = {"status", "root_cause_hypothesis", "fallback", "regression_test", "attempted", "actual"}
        if set(fields) - allowed:
            raise LedgerError(f"cannot update {set(fields) - allowed}")
        sets = {k: (canonical_json(redact_obj(v)) if k == "attempted" else redact(str(v))) for k, v in fields.items()}
        sets["updated_utc"] = utc_now()
        with self._tx() as c:
            assignments = ", ".join(f"{k}=?" for k in sets)
            cur = c.execute(f"UPDATE failures SET {assignments} WHERE failure_id=?", (*sets.values(), failure_id))
            if cur.rowcount != 1:
                raise LedgerError(f"unknown failure {failure_id}")
            self._append_event(c, "failure_updated", session_id=session_id, reason=f"{failure_id} updated",
                               payload={"failure_id": failure_id, "fields": sorted(fields)})
        self.flush_jsonl()

    def failures(self, status: str | None = None) -> list[dict]:
        q = "SELECT * FROM failures" + (" WHERE status=?" if status else "") + " ORDER BY created_utc"
        rows = self.conn.execute(q, (status,) if status else ()).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for k in ("categories", "attempted", "environment"):
                d[k] = json.loads(d[k])
            out.append(d)
        return out

    def add_issue(self, *, session_id: str, kind: str, title: str, detail: str = "", task_id: str | None = None) -> str:
        if kind not in {"bug", "tech_debt", "blocker", "risk", "discrepancy"}:
            raise LedgerError(f"unknown issue kind {kind}")
        issue_id = f"I-{uuid.uuid4().hex[:8]}"
        with self._tx() as c:
            c.execute(
                "INSERT INTO issues(issue_id, kind, title, detail, task_id, status, created_utc) VALUES (?,?,?,?,?,?,?)",
                (issue_id, kind, redact(title), redact(detail), task_id, "open", utc_now()),
            )
            self._append_event(c, "issue_opened", session_id=session_id, task_id=task_id, reason=title,
                               payload={"issue_id": issue_id, "kind": kind})
        self.flush_jsonl()
        return issue_id

    def resolve_issue(self, issue_id: str, *, session_id: str, resolution: str) -> None:
        with self._tx() as c:
            cur = c.execute(
                "UPDATE issues SET status='resolved', resolved_utc=?, resolution=? WHERE issue_id=? AND status='open'",
                (utc_now(), redact(resolution), issue_id),
            )
            if cur.rowcount != 1:
                raise LedgerError(f"no open issue {issue_id}")
            self._append_event(c, "issue_resolved", session_id=session_id, reason=resolution[:500],
                               payload={"issue_id": issue_id})
        self.flush_jsonl()

    def issues(self, status: str | None = "open") -> list[dict]:
        q = "SELECT * FROM issues" + (" WHERE status=?" if status else "") + " ORDER BY created_utc"
        return [dict(r) for r in self.conn.execute(q, (status,) if status else ()).fetchall()]

    # ------------------------------------------------------ decisions & facts
    def record_decision(self, *, session_id: str, adr_id: str, title: str, status: str, path: str, summary: str = "") -> None:
        if not (self.root / path).is_file():
            raise LedgerError(f"ADR file not found: {path}")
        with self._tx() as c:
            c.execute(
                """INSERT INTO decisions(adr_id, title, status, path, summary, recorded_utc) VALUES (?,?,?,?,?,?)
                   ON CONFLICT(adr_id) DO UPDATE SET title=excluded.title, status=excluded.status,
                   path=excluded.path, summary=excluded.summary, recorded_utc=excluded.recorded_utc""",
                (adr_id, title, status, path, redact(summary), utc_now()),
            )
            self._append_event(c, "decision_recorded", session_id=session_id, reason=f"{adr_id} {status}: {title}",
                               payload={"adr_id": adr_id, "path": path})
        self.flush_jsonl()

    def decisions(self) -> list[dict]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM decisions ORDER BY adr_id").fetchall()]

    def set_fact(self, key: str, value: Any, *, session_id: str, source: str = "") -> None:
        """Small structured facts: active profile, environment summary, dependency pins..."""
        encoded = canonical_json(redact_obj(value))
        with self._tx() as c:
            c.execute(
                """INSERT INTO facts(key, value, source, updated_utc) VALUES (?,?,?,?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value, source=excluded.source,
                   updated_utc=excluded.updated_utc""",
                (key, encoded, source, utc_now()),
            )
            if key == "active_profile":
                self._set_meta(c, "active_profile", str(value))
            self._append_event(c, "fact_set", session_id=session_id, reason=f"{key} updated",
                               payload={"key": key, "source": source})
        self.flush_jsonl()

    def facts(self) -> dict[str, Any]:
        return {r["key"]: json.loads(r["value"]) for r in self.conn.execute("SELECT * FROM facts ORDER BY key")}

    # -------------------------------------------------------------- integrity
    def verify(self) -> dict:
        """Cross-check the ledger, the JSONL mirror and evidence files."""
        problems: list[str] = []
        db_events = self.conn.execute("SELECT seq, event_id FROM events ORDER BY seq").fetchall()
        jsonl_ids: list[tuple[int, str]] = []
        if self.jsonl_path.exists():
            with open(self.jsonl_path, encoding="utf-8") as fh:
                for n, line in enumerate(fh, 1):
                    try:
                        rec = json.loads(line)
                        jsonl_ids.append((rec["seq"], rec["event_id"]))
                    except (json.JSONDecodeError, KeyError):
                        problems.append(f"events.jsonl line {n} is not a valid event")
        if [(r["seq"], r["event_id"]) for r in db_events] != jsonl_ids:
            problems.append(f"events.jsonl ({len(jsonl_ids)}) diverges from ledger events ({len(db_events)})")
        # Command logs live under .agent/evidence and are immutable: any change is tampering. A registered file
        # (report, manifest) lives in the working tree and may legitimately evolve once its task moves to a new
        # epoch; such superseded records keep their recorded hash for audit and are reported, not failed.
        # Evidence that still decides a PASSED task is checked strictly below.
        epochs = {t["task_id"]: t["epoch_seq"] for t in self.tasks()}
        superseded: list[str] = []
        for ev in self.evidence():
            p = self.root / ev["path"]
            is_log = ev["kind"] in COMMAND_KINDS
            current = ev["ledger_seq"] > (epochs.get(ev["task_id"]) or 0)
            if not p.is_file():
                (problems if is_log or current else superseded).append(f"{ev['evidence_id']}: missing file {ev['path']}")
            elif sha256_file(p) != ev["sha256"]:
                (problems if is_log or current else superseded).append(f"{ev['evidence_id']}: hash mismatch {ev['path']}")
        for t in self.tasks(state=TaskState.PASSED):
            for ch in self._evidence_checks(self.conn, t):
                if not ch.ok:
                    problems.append(f"{t['task_id']} PASSED but evidence now invalid: {ch.detail}")
        return {"ok": not problems, "events": len(db_events), "evidence": len(self.evidence()), "problems": problems,
                "superseded_file_evidence_changed": superseded}
