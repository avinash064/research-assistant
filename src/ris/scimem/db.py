"""Shared scientific memory: connections, migrations and the one scope rule (P4.13, ADR-0007).

Scopes: a row is visible to a user when its ``scope`` is ``global``, ``user:<their id>`` or ``team:<a team they
belong to>``. :func:`visible_scopes` computes that list once per request and every query path (SQL, full text,
vector, graph, cache, downloads) filters with ``scope = ANY(%s)``. Being on the same network grants nothing.
"""
from __future__ import annotations

import hashlib
import re
from importlib import resources
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from ris.scimem import server

MIGRATIONS = Path(str(resources.files("ris.scimem") / "migrations"))
SCOPE_RE = re.compile(r"^(global|user:[a-z0-9][a-z0-9_.-]{1,62}|team:[a-z0-9][a-z0-9_.-]{1,62})$")


def connect(dsn: str | None = None, *, autocommit: bool = False) -> psycopg.Connection:
    """Online services use ``autocommit=True`` and explicit ``with conn.transaction()`` blocks. In psycopg's default
    mode any read opens an implicit transaction, and a later transaction block is only a savepoint inside it, which
    is lost when the connection closes."""
    return psycopg.connect(dsn or server.dsn(), row_factory=dict_row, autocommit=autocommit)


def migrate(conn: psycopg.Connection) -> list[str]:
    """Apply pending migrations in order, each committed in its own transaction. Idempotent; checksums guard edits.

    The connection must be idle: in psycopg a transaction block inside an open transaction is only a savepoint,
    and nothing would be committed.
    """
    if conn.info.transaction_status != psycopg.pq.TransactionStatus.IDLE:
        raise RuntimeError("migrate() needs an idle connection (commit or roll back first)")
    with conn.transaction():
        conn.execute("""CREATE TABLE IF NOT EXISTS schema_migrations (
                            version text PRIMARY KEY, sha256 text NOT NULL, applied_utc timestamptz DEFAULT now())""")
        applied = {r["version"]: r["sha256"] for r in conn.execute("SELECT version, sha256 FROM schema_migrations")}
    done = []
    for path in sorted(MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql")):
        sql = path.read_text()
        digest = hashlib.sha256(sql.encode()).hexdigest()
        version = path.stem
        if version in applied:
            if applied[version] != digest:
                raise RuntimeError(f"migration {version} was edited after it was applied")
            continue
        with conn.transaction():
            conn.execute(sql)
            conn.execute("INSERT INTO schema_migrations(version, sha256) VALUES (%s, %s)", (version, digest))
        done.append(version)
    return done


def check_scope(scope: str) -> str:
    if not SCOPE_RE.match(scope or ""):
        raise ValueError(f"invalid scope {scope!r}")
    return scope


def visible_scopes(conn: psycopg.Connection, user_id: str | None) -> list[str]:
    """Scopes a user may read. Anonymous callers see nothing (the online app requires authentication)."""
    if not user_id:
        return []
    teams = [r["team_id"] for r in conn.execute("SELECT team_id FROM team_members WHERE user_id=%s", (user_id,))]
    return ["global", f"user:{user_id}", *(f"team:{t}" for t in teams)]


def writable_scope(conn: psycopg.Connection, user_id: str, scope: str) -> str:
    """A user may write global (public-source content only, checked by the caller), their own or their teams'."""
    check_scope(scope)
    if scope not in visible_scopes(conn, user_id):
        raise PermissionError(f"{user_id} cannot write to {scope}")
    return scope
