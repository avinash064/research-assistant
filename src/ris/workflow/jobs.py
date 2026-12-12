"""Durable workflow controller (P1.03): the single authoritative runtime controller.

Jobs live in SQLite. Guarantees:
* Idempotent submission: one job per ``idempotency_key``. Resubmitting returns the existing job.
* At most one live executor per job (lease with expiry). Expired leases are recovered to PENDING, so
  handlers must be idempotent (content-addressed writes, upserts) and may resume from their checkpoint.
* Bounded retries with exponential backoff for retryable errors; terminal FAILED otherwise.
* Deadlines: a job past its deadline is never started again (DEADLINE_EXCEEDED).
* Circuit breaker per ``breaker_key`` (e.g. a host): after N consecutive retryable failures the breaker opens
  and jobs on that key are deferred until the cooldown ends.
* Every state change is an append-only job event.
External frameworks (ADK, AI-Q, NeMo, MCP servers) only ever run *inside* a handler, as bounded operations.
"""

from __future__ import annotations

import json
import socket
import sqlite3
import traceback
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any, Callable

from ris.common.io import canonical_json
from ris.common.redact import redact


class JobState(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    DEADLINE_EXCEEDED = "DEADLINE_EXCEEDED"
    CANCELLED = "CANCELLED"


TERMINAL = {JobState.SUCCEEDED, JobState.FAILED, JobState.DEADLINE_EXCEEDED, JobState.CANCELLED}


class RetryableError(RuntimeError):
    """Transient failure: the job is retried with backoff (bounded)."""


SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY, kind TEXT NOT NULL, idempotency_key TEXT NOT NULL UNIQUE, payload TEXT NOT NULL,
    state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, max_attempts INTEGER NOT NULL,
    not_before_utc TEXT NOT NULL, deadline_utc TEXT, breaker_key TEXT, lease_owner TEXT, lease_expires_utc TEXT,
    checkpoint TEXT, result TEXT, error TEXT, created_utc TEXT NOT NULL, updated_utc TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS jobs_due ON jobs(state, not_before_utc);
CREATE TABLE IF NOT EXISTS job_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL, from_state TEXT, to_state TEXT NOT NULL,
    ts_utc TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS breakers (
    breaker_key TEXT PRIMARY KEY, consecutive_failures INTEGER NOT NULL DEFAULT 0, open_until_utc TEXT);
"""

FMT = "%Y-%m-%dT%H:%M:%S.%fZ"


def _ts(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime(FMT)


def _parse(ts: str) -> datetime:
    return datetime.strptime(ts, FMT).replace(tzinfo=UTC)


@dataclass
class JobContext:
    job_id: str
    kind: str
    payload: dict
    attempt: int
    _controller: "Controller"
    checkpoint: dict | None

    def save_checkpoint(self, state: dict) -> None:
        """Persist resumable progress (atomic, survives crashes)."""
        self._controller._save_checkpoint(self.job_id, state)
        self.checkpoint = state

    def heartbeat(self) -> None:
        self._controller._extend_lease(self.job_id)


class Controller:
    def __init__(self, db_path: str | Path, *, lease_s: int = 600, backoff_base_s: float = 30.0,
                 backoff_cap_s: float = 3600.0, breaker_threshold: int = 5, breaker_cooldown_s: int = 900,
                 clock: Callable[[], datetime] | None = None):
        self.db = sqlite3.connect(db_path, isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.handlers: dict[str, Callable[[JobContext], Any]] = {}
        self.lease_s = lease_s
        self.backoff_base_s = backoff_base_s
        self.backoff_cap_s = backoff_cap_s
        self.breaker_threshold = breaker_threshold
        self.breaker_cooldown_s = breaker_cooldown_s
        self.clock = clock or (lambda: datetime.now(UTC))
        self.worker_id = f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"

    # ---------------------------------------------------------------- plumbing
    def _tx(self):
        ctl = self

        class _Tx:
            def __enter__(self):
                ctl.db.execute("BEGIN IMMEDIATE")
                return ctl.db

            def __exit__(self, exc_type, exc, tb):
                ctl.db.execute("ROLLBACK" if exc_type else "COMMIT")
                return False

        return _Tx()

    def _event(self, c, job_id: str, from_state: str | None, to_state: str, detail: str = "") -> None:
        c.execute("INSERT INTO job_events(job_id, from_state, to_state, ts_utc, detail) VALUES (?,?,?,?,?)",
                  (job_id, from_state, to_state, _ts(self.clock()), redact(detail)[:2000]))

    def register(self, kind: str, handler: Callable[[JobContext], Any]) -> None:
        self.handlers[kind] = handler

    # -------------------------------------------------------------- submission
    def submit(self, kind: str, payload: dict, *, idempotency_key: str | None = None, max_attempts: int = 5,
               deadline_s: float | None = None, breaker_key: str | None = None) -> str:
        key = idempotency_key or f"{kind}:{canonical_json(payload)}"
        now = self.clock()
        with self._tx() as c:
            row = c.execute("SELECT job_id FROM jobs WHERE idempotency_key=?", (key,)).fetchone()
            if row:
                return row["job_id"]
            job_id = f"J-{uuid.uuid4().hex[:16]}"
            c.execute(
                """INSERT INTO jobs(job_id, kind, idempotency_key, payload, state, max_attempts, not_before_utc,
                       deadline_utc, breaker_key, created_utc, updated_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (job_id, kind, key, canonical_json(payload), JobState.PENDING, max_attempts, _ts(now),
                 _ts(now + timedelta(seconds=deadline_s)) if deadline_s else None, breaker_key, _ts(now), _ts(now)),
            )
            self._event(c, job_id, None, JobState.PENDING, "submitted")
        return job_id

    def cancel(self, job_id: str, reason: str) -> None:
        with self._tx() as c:
            row = c.execute("SELECT state FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row and row["state"] not in TERMINAL:
                c.execute("UPDATE jobs SET state=?, lease_owner=NULL, updated_utc=? WHERE job_id=?",
                          (JobState.CANCELLED, _ts(self.clock()), job_id))
                self._event(c, job_id, row["state"], JobState.CANCELLED, reason)

    # ---------------------------------------------------------------- leasing
    def recover(self) -> list[str]:
        """Crash recovery: RUNNING jobs whose lease expired go back to PENDING (attempt already counted)."""
        now = self.clock()
        recovered = []
        with self._tx() as c:
            for row in c.execute("SELECT job_id, lease_owner FROM jobs WHERE state=? AND lease_expires_utc<=?",
                                 (JobState.RUNNING, _ts(now))).fetchall():
                c.execute("UPDATE jobs SET state=?, lease_owner=NULL, lease_expires_utc=NULL, updated_utc=? "
                          "WHERE job_id=?", (JobState.PENDING, _ts(now), row["job_id"]))
                self._event(c, row["job_id"], JobState.RUNNING, JobState.PENDING,
                            f"lease of {row['lease_owner']} expired; recovered")
                recovered.append(row["job_id"])
        return recovered

    def _lease_next(self, kinds: list[str] | None) -> sqlite3.Row | None:
        now = self.clock()
        with self._tx() as c:
            q = "SELECT * FROM jobs WHERE state=? AND not_before_utc<=?"
            args: list = [JobState.PENDING, _ts(now)]
            if kinds:
                q += f" AND kind IN ({','.join('?' * len(kinds))})"
                args += kinds
            for row in c.execute(q + " ORDER BY not_before_utc, created_utc", args).fetchall():
                if row["deadline_utc"] and _parse(row["deadline_utc"]) <= now:
                    c.execute("UPDATE jobs SET state=?, updated_utc=? WHERE job_id=?",
                              (JobState.DEADLINE_EXCEEDED, _ts(now), row["job_id"]))
                    self._event(c, row["job_id"], JobState.PENDING, JobState.DEADLINE_EXCEEDED, "deadline passed")
                    continue
                if row["breaker_key"]:
                    br = c.execute("SELECT open_until_utc FROM breakers WHERE breaker_key=?",
                                   (row["breaker_key"],)).fetchone()
                    if br and br["open_until_utc"] and _parse(br["open_until_utc"]) > now:
                        c.execute("UPDATE jobs SET not_before_utc=? WHERE job_id=?", (br["open_until_utc"], row["job_id"]))
                        continue
                c.execute(
                    "UPDATE jobs SET state=?, attempts=attempts+1, lease_owner=?, lease_expires_utc=?, updated_utc=? "
                    "WHERE job_id=? AND state=?",
                    (JobState.RUNNING, self.worker_id, _ts(now + timedelta(seconds=self.lease_s)), _ts(now),
                     row["job_id"], JobState.PENDING),
                )
                self._event(c, row["job_id"], JobState.PENDING, JobState.RUNNING,
                            f"leased by {self.worker_id}, attempt {row['attempts'] + 1}")
                return c.execute("SELECT * FROM jobs WHERE job_id=?", (row["job_id"],)).fetchone()
        return None

    def _extend_lease(self, job_id: str) -> None:
        now = self.clock()
        with self._tx() as c:
            c.execute("UPDATE jobs SET lease_expires_utc=? WHERE job_id=? AND lease_owner=? AND state=?",
                      (_ts(now + timedelta(seconds=self.lease_s)), job_id, self.worker_id, JobState.RUNNING))

    def _save_checkpoint(self, job_id: str, state: dict) -> None:
        with self._tx() as c:
            cur = c.execute("UPDATE jobs SET checkpoint=?, updated_utc=? WHERE job_id=? AND lease_owner=?",
                            (canonical_json(state), _ts(self.clock()), job_id, self.worker_id))
            if cur.rowcount != 1:
                raise RuntimeError(f"lost lease on {job_id}; refusing to write checkpoint")

    def _breaker(self, c, key: str | None, success: bool) -> None:
        if not key:
            return
        if success:
            c.execute("INSERT INTO breakers(breaker_key, consecutive_failures) VALUES (?,0) "
                      "ON CONFLICT(breaker_key) DO UPDATE SET consecutive_failures=0, open_until_utc=NULL", (key,))
            return
        c.execute("INSERT INTO breakers(breaker_key, consecutive_failures) VALUES (?,1) "
                  "ON CONFLICT(breaker_key) DO UPDATE SET consecutive_failures=consecutive_failures+1", (key,))
        n = c.execute("SELECT consecutive_failures FROM breakers WHERE breaker_key=?", (key,)).fetchone()[0]
        if n >= self.breaker_threshold:
            until = _ts(self.clock() + timedelta(seconds=self.breaker_cooldown_s))
            c.execute("UPDATE breakers SET open_until_utc=? WHERE breaker_key=?", (until, key))

    # -------------------------------------------------------------- execution
    def run_once(self, kinds: list[str] | None = None) -> str | None:
        """Lease and execute one due job. Returns its job_id, or None if nothing is due."""
        row = self._lease_next(kinds)
        if row is None:
            return None
        job_id = row["job_id"]
        handler = self.handlers.get(row["kind"])
        ctx = JobContext(job_id, row["kind"], json.loads(row["payload"]), row["attempts"], self,
                         json.loads(row["checkpoint"]) if row["checkpoint"] else None)
        try:
            if handler is None:
                raise LookupError(f"no handler registered for kind {row['kind']!r}")
            result = handler(ctx)
        except Exception as exc:  # classify and record every failure explicitly
            retryable = isinstance(exc, RetryableError) or bool(getattr(exc, "retryable", False))
            detail = f"{type(exc).__name__}: {exc}"
            now = self.clock()
            with self._tx() as c:
                still_ours = c.execute("SELECT lease_owner, attempts, max_attempts FROM jobs WHERE job_id=?",
                                       (job_id,)).fetchone()
                if still_ours["lease_owner"] != self.worker_id:
                    return job_id  # lease lost (recovered elsewhere); do not overwrite
                self._breaker(c, row["breaker_key"], success=False if retryable else True)
                if retryable and still_ours["attempts"] < still_ours["max_attempts"]:
                    delay = min(self.backoff_cap_s, self.backoff_base_s * 2 ** (still_ours["attempts"] - 1))
                    c.execute("UPDATE jobs SET state=?, lease_owner=NULL, lease_expires_utc=NULL, not_before_utc=?, "
                              "error=?, updated_utc=? WHERE job_id=?",
                              (JobState.PENDING, _ts(now + timedelta(seconds=delay)), redact(detail), _ts(now), job_id))
                    self._event(c, job_id, JobState.RUNNING, JobState.PENDING, f"retryable: {detail}; backoff {delay:.0f}s")
                else:
                    reason = "attempts exhausted" if retryable else "non-retryable"
                    c.execute("UPDATE jobs SET state=?, lease_owner=NULL, lease_expires_utc=NULL, error=?, updated_utc=? "
                              "WHERE job_id=?", (JobState.FAILED, redact(detail + "\n" + traceback.format_exc()[-1500:]),
                                                 _ts(now), job_id))
                    self._event(c, job_id, JobState.RUNNING, JobState.FAILED, f"{reason}: {detail}")
            return job_id
        with self._tx() as c:
            owner = c.execute("SELECT lease_owner FROM jobs WHERE job_id=?", (job_id,)).fetchone()["lease_owner"]
            if owner != self.worker_id:
                return job_id
            self._breaker(c, row["breaker_key"], success=True)
            c.execute("UPDATE jobs SET state=?, lease_owner=NULL, lease_expires_utc=NULL, result=?, error=NULL, "
                      "updated_utc=? WHERE job_id=?",
                      (JobState.SUCCEEDED, canonical_json(result) if result is not None else None,
                       _ts(self.clock()), job_id))
            self._event(c, job_id, JobState.RUNNING, JobState.SUCCEEDED, "completed")
        return job_id

    def run_until_idle(self, kinds: list[str] | None = None, max_jobs: int = 10_000) -> int:
        self.recover()
        n = 0
        while n < max_jobs and self.run_once(kinds):
            n += 1
        return n

    # ----------------------------------------------------------------- queries
    def job(self, job_id: str) -> dict:
        row = self.db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        if not row:
            raise KeyError(job_id)
        d = dict(row)
        for k in ("payload", "checkpoint", "result"):
            d[k] = json.loads(d[k]) if d[k] else None
        return d

    def events(self, job_id: str) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM job_events WHERE job_id=? ORDER BY seq", (job_id,))]

    def counts(self) -> dict[str, int]:
        return {r["state"]: r["n"] for r in self.db.execute("SELECT state, COUNT(*) n FROM jobs GROUP BY state")}
