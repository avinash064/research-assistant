"""Per-user Research Workspace data in shared scientific memory (P7.24, migration 0004).

Preferences live in ``user_preferences``. Book jobs live on the living-book controller, which turns identical
selections into one job; ``workspace_books`` grants each requester access in their own scope, so a book is private
to the people who asked for it (or a team it was granted to) and a shared job never shows who else requested it.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

import psycopg
from fastapi import Request
from psycopg.types.json import Jsonb

from ris.living.discovery import PreferenceChanges, Preferences
from ris.online import auth
from ris.scimem import db

COOKIE = "ris_session"


class PgStore:
    def __init__(self, conn: Callable[[], psycopg.Connection]):
        self.conn = conn  # returns an autocommit connection for the calling thread

    def enrich_reader(self, ctx):
        from ris.online.book_analysis import enrich

        enrich(self.conn(), ctx)

    def reader_sources(self, user: str, papers: list[str]) -> list[dict]:
        c = self.conn()
        scopes = db.visible_scopes(c, user)
        return c.execute("""
            SELECT p.paper_id,p.title,p.authors,p.published,
                   CASE WHEN p.abstract_scope=ANY(%(scopes)s) THEN p.abstract END AS abstract,
                   blog.blocks,blog.revision
            FROM unnest(%(papers)s::text[]) WITH ORDINALITY AS chosen(id,ord)
            JOIN papers p ON p.paper_id=chosen.id
            LEFT JOIN LATERAL (
              SELECT content->'blocks' AS blocks, cache_identity->>'revision' AS revision
              FROM artifacts WHERE paper_id=p.paper_id AND scope=ANY(%(scopes)s)
                AND invalidated_utc IS NULL AND kind IN ('blog','blog.v3')
              ORDER BY substring(cache_identity->>'revision' from '^v([0-9]{1,9})$')::int DESC NULLS LAST,
                       (kind='blog.v3') DESC,created_utc DESC,artifact_id LIMIT 1
            ) blog ON true
            WHERE EXISTS (SELECT FROM provider_records WHERE paper_id=p.paper_id AND scope=ANY(%(scopes)s))
               OR EXISTS (SELECT FROM artifacts WHERE paper_id=p.paper_id AND scope=ANY(%(scopes)s)
                          AND invalidated_utc IS NULL)
            ORDER BY chosen.ord
        """, {"scopes": scopes, "papers": papers}).fetchall()

    def preferences(self, user: str) -> Preferences:
        row = self.conn().execute("SELECT profile FROM user_preferences WHERE user_id=%s", (user,)).fetchone()
        return Preferences.model_validate(row["profile"]) if row else Preferences()

    def save_preferences(self, user: str, p: Preferences) -> Preferences:
        p = Preferences.model_validate(p.model_dump())  # re-run the model's own checks
        self.conn().execute(
            """INSERT INTO user_preferences (user_id, schema_version, profile) VALUES (%s, %s, %s)
               ON CONFLICT (user_id) DO UPDATE SET schema_version=EXCLUDED.schema_version, profile=EXCLUDED.profile,
                                                   updated_utc=now()""",
            (user, p.schema_version, Jsonb(p.model_dump())),
        )
        return p

    def patch_preferences(self, user: str, patch: PreferenceChanges) -> Preferences:
        conn = self.conn()
        with conn.transaction():
            # Serialize even the first two edits when there is no preferences row yet.
            conn.execute("SELECT 1 FROM users WHERE user_id=%s FOR UPDATE", (user,))
            return self.save_preferences(user, patch.apply(self.preferences(user)))

    def grant(self, user: str, job: str, kind: str, *, base: str | None = None, origin: str = "request",
              scope: str | None = None) -> None:
        scope = db.writable_scope(self.conn(), user, scope or f"user:{user}")
        self.conn().execute(
            """INSERT INTO workspace_books (job_id, scope, kind, granted_by, base_job, origin)
               VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (job_id, scope) DO NOTHING""",
            (job, scope, kind, user, base, origin),
        )

    def visible(self, user: str) -> set[str]:
        scopes = db.visible_scopes(self.conn(), user)
        rows = self.conn().execute("SELECT job_id FROM workspace_books WHERE scope = ANY(%s)", (scopes,))
        return {r["job_id"] for r in rows}

    def roles(self, user: str) -> set[str]:
        return auth.roles(self.conn(), user)

    def session_user(self, request: Request) -> str | None:
        return auth.authenticate(self.conn(), request.cookies.get(COOKIE))

    def subscribers(self) -> list[tuple[str, Preferences]]:
        rows = self.conn().execute(
            """SELECT p.user_id, p.profile FROM user_preferences p JOIN users u USING (user_id)
               WHERE NOT u.disabled AND jsonb_array_length(p.profile->'subscriptions') > 0 ORDER BY p.user_id""")
        return [(r["user_id"], Preferences.model_validate(r["profile"])) for r in rows]


def import_legacy(conn: psycopg.Connection, data: Path, user: str) -> dict:
    """Give a named account the single-user workspace's preferences and books, once. Nothing becomes shared:
    every grant is in ``user:<user>``. The legacy preferences file is left in place, unchanged."""
    from ris.living.compiler import controller
    from ris.living.workspace import REFERENCE

    store = PgStore(lambda: conn)
    if conn.execute("SELECT 1 FROM users WHERE user_id=%s", (user,)).fetchone() is None:
        raise SystemExit(f"no such user: {user}")
    out = {"user": user, "preferences": "none found", "books": 0, "updates": 0, "reference_editions": 0}
    legacy = data / "private" / "preferences.json"
    if legacy.is_file():
        have = conn.execute("SELECT 1 FROM user_preferences WHERE user_id=%s", (user,)).fetchone()
        if have:
            out["preferences"] = "kept: the account already has preferences"
        else:
            store.save_preferences(user, Preferences.model_validate_json(legacy.read_text()))
            out["preferences"] = "imported"
    c = controller()
    try:
        rows = c.db.execute(
            "SELECT job_id, kind, payload FROM jobs WHERE kind IN ('living_book','living_patch') ORDER BY created_utc"
        ).fetchall()
    finally:
        c.db.close()
    for job, kind, payload in (tuple(r) for r in rows):
        base = json.loads(payload).get("base") if kind == "living_patch" else None
        store.grant(user, job, kind, base=base, origin="import")
        out["books" if kind == "living_book" else "updates"] += 1
    for folder in sorted((data / "editions").glob("reference-*")):
        if REFERENCE.fullmatch(folder.name):
            store.grant(user, folder.name, "reference", origin="import")
            out["reference_editions"] += 1
    return out
