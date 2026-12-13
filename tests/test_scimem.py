"""P4.13 shared scientific memory: migrations, scope rule, constraints, full-text and vector search.

Each test session creates and drops its own database on the project-local server; skipped when it is not running.
"""
from __future__ import annotations

import os
import uuid

import pytest

psycopg = pytest.importorskip("psycopg")

from ris.scimem import db, server  # noqa: E402


def _admin():
    try:
        return db.connect(autocommit=True)
    except Exception:  # noqa: BLE001
        return None


@pytest.fixture(scope="module")
def conn():
    admin = _admin()
    if admin is None:
        pytest.skip("shared-memory PostgreSQL is not running (python -m ris.scimem.server start)")
    name = f"ris_test_{os.getpid()}_{uuid.uuid4().hex[:6]}"
    admin.execute(f'CREATE DATABASE "{name}"')
    c = db.connect(server.dsn().replace(f"dbname={server.DB_NAME}", f"dbname={name}"))
    try:
        assert db.migrate(c) == sorted(p.stem for p in db.MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql"))
        yield c
    finally:
        c.close()
        admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        admin.close()


def test_migrations_are_idempotent_committed_and_guarded(conn):
    assert db.migrate(conn) == []
    other = db.connect(conn.info.dsn + f" password={server.password()}")  # a second session sees committed tables
    assert other.execute("SELECT count(*) AS n FROM pg_tables WHERE tablename='papers'").fetchone()["n"] == 1
    other.close()
    with conn.transaction():
        real = conn.execute("SELECT sha256 FROM schema_migrations").fetchone()["sha256"]
        conn.execute("UPDATE schema_migrations SET sha256='edited' WHERE version='0001_shared_memory'")
    with pytest.raises(RuntimeError, match="edited after it was applied"):
        db.migrate(conn)
    with conn.transaction():
        conn.execute("UPDATE schema_migrations SET sha256=%s", (real,))
    conn.execute("SELECT 1")
    with pytest.raises(RuntimeError, match="idle connection"):
        db.migrate(conn)
    conn.rollback()


def test_scope_rule(conn):
    with conn.transaction():
        for u in ("alice", "bob", "carol"):
            conn.execute("INSERT INTO users(user_id, display_name, password_hash) VALUES (%s,%s,'x')", (u, u))
        conn.execute("INSERT INTO teams VALUES ('vision', 'Vision lab')")
        conn.execute("INSERT INTO team_members VALUES ('vision','alice'), ('vision','bob')")
    assert db.visible_scopes(conn, "alice") == ["global", "user:alice", "team:vision"]
    assert db.visible_scopes(conn, "carol") == ["global", "user:carol"]
    assert db.visible_scopes(conn, None) == []  # anonymous sees nothing
    assert db.writable_scope(conn, "bob", "team:vision") == "team:vision"
    with pytest.raises(PermissionError):
        db.writable_scope(conn, "carol", "user:alice")
    with pytest.raises(PermissionError):
        db.writable_scope(conn, "carol", "team:vision")
    with pytest.raises(ValueError):
        db.check_scope("everyone")


def test_constraints_reject_bad_rows(conn):
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute("INSERT INTO users(user_id, display_name, password_hash) VALUES ('Bad User!','x','x')")
    with conn.transaction():
        conn.execute("INSERT INTO papers(paper_id, title) VALUES ('arxiv:2005.12872', 'End-to-End Object Detection')")
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute("INSERT INTO paper_revisions VALUES ('arxiv:2005.12872','v3','pdf','not-a-hash',false)")


def test_full_text_and_vector_search_respect_scope(conn):
    with conn.transaction():
        conn.execute("INSERT INTO papers(paper_id, title, abstract) VALUES ('arxiv:1', 'Mixture of experts routing', "
                     "'Sparse gating selects experts per token.')")
        for i, (body, scope, vec) in enumerate([
                ("Sparse gating routes each token to two experts.", "global", [1, 0] + [0] * 382),
                ("Private note on expert load balancing.", "user:alice", [0.9, 0.1] + [0] * 382),
                ("Unrelated text about protein folding.", "global", [0, 1] + [0] * 382)]):
            # since migration 0003 the application writes the full-text vector (sections.store does the same)
            conn.execute("INSERT INTO sections(section_id, paper_id, revision, parser, ord, kind, title, body, locator, "
                         "scope, embedding, tsv) VALUES (%s,'arxiv:1','v1','t',%s,'method','s',%s,'{}',%s,%s::vector, "
                         "to_tsvector('english', %s))", (f"s{i}", i, body, scope, str(vec), body))
    q = "SELECT section_id FROM sections WHERE scope = ANY(%s) AND tsv @@ websearch_to_tsquery('english', %s)"
    assert {r["section_id"] for r in conn.execute(q, (db.visible_scopes(conn, "carol"), "expert"))} == {"s0"}
    assert {r["section_id"] for r in conn.execute(q, (db.visible_scopes(conn, "alice"), "expert"))} == {"s0", "s1"}
    near = conn.execute("SELECT section_id FROM sections WHERE scope = ANY(%s) ORDER BY embedding <=> %s::vector LIMIT 2",
                        (db.visible_scopes(conn, "carol"), str([1, 0] + [0] * 382))).fetchall()
    assert [r["section_id"] for r in near] == ["s0", "s2"]  # alice's private row never appears for carol
