"""Exact shared artifact cache with dependency-aware invalidation (P4.14).

* The cache identity is a JSON object (kind, paper, revision, source hash, parser, extractor, pipeline, prompt,
  provider, model, language, depth). Its canonical SHA-256 is the cache key; the scope is stored beside it, so the
  same analysis in two scopes is two artifacts.
* :func:`lookup` returns the live artifact visible to the user (exact key, or the request identity contained in a
  stored identity when the source hash is not known yet) and logs a hit or a miss: reuse is measured, not assumed.
* :func:`publish` is atomic and race-safe: a unique index on (cache key, scope) among live rows means the first
  writer wins and later writers get the existing artifact back.
* :func:`invalidate` marks every live artifact that depends, directly or through other artifacts, on a changed
  revision or source. Rows are never deleted: history stays readable.
Semantic matches are retrieval (``ris.online.retrieval``), never a substitute for an exact cache hit.
"""
from __future__ import annotations

import hashlib
import json
import uuid

from ris.scimem.db import check_scope


def key_of(identity: dict) -> str:
    return hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def lookup(conn, identity: dict, scopes: list[str], *, user_id: str | None = None, partial: bool = False) -> dict | None:
    if partial:
        row = conn.execute("""SELECT * FROM artifacts WHERE invalidated_utc IS NULL AND scope = ANY(%s)
                              AND cache_identity @> %s::jsonb ORDER BY created_utc DESC LIMIT 1""",
                           (scopes, json.dumps(identity))).fetchone()
    else:
        row = conn.execute("""SELECT * FROM artifacts WHERE invalidated_utc IS NULL AND scope = ANY(%s)
                              AND cache_key = %s ORDER BY created_utc DESC LIMIT 1""",
                           (scopes, key_of(identity))).fetchone()
    conn.execute("INSERT INTO artifact_access(artifact_id, cache_key, user_id, hit) VALUES (%s,%s,%s,%s)",
                 (row["artifact_id"] if row else None, row["cache_key"] if row else key_of(identity), user_id,
                  row is not None))
    return dict(row) if row else None


def publish(conn, identity: dict, content: dict, *, scope: str, paper_id: str | None, created_by: str | None,
            deps: list[tuple[str, str]] = (), generation: dict | None = None) -> tuple[dict, bool]:
    """Store one artifact. Returns (artifact row, created). Call inside a transaction."""
    check_scope(scope)
    body = json.dumps(content, sort_keys=True, default=str)
    aid = f"A-{uuid.uuid4().hex[:16]}"
    row = conn.execute(
        """INSERT INTO artifacts(artifact_id, kind, cache_key, cache_identity, paper_id, scope, content, content_sha256,
                                 created_by, generation)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (cache_key, scope) WHERE invalidated_utc IS NULL DO NOTHING RETURNING *""",
        (aid, identity["kind"], key_of(identity), json.dumps(identity, sort_keys=True), paper_id, scope, body,
         hashlib.sha256(body.encode()).hexdigest(), created_by, json.dumps(generation or {}))).fetchone()
    if row is None:  # another worker published the same artifact first
        existing = conn.execute("SELECT * FROM artifacts WHERE cache_key=%s AND scope=%s AND invalidated_utc IS NULL",
                                (key_of(identity), scope)).fetchone()
        return dict(existing), False
    for kind, ref in deps:
        conn.execute("INSERT INTO artifact_deps VALUES (%s,%s,%s) ON CONFLICT DO NOTHING", (aid, kind, ref))
    return dict(row), True


def invalidate(conn, dep_kind: str, dep_ref: str) -> list[str]:
    """Invalidate live artifacts depending on (dep_kind, dep_ref), transitively. Returns their ids."""
    hit = [r["artifact_id"] for r in conn.execute(
        """WITH RECURSIVE affected(artifact_id) AS (
               SELECT artifact_id FROM artifact_deps WHERE dep_kind=%s AND dep_ref=%s
             UNION
               SELECT d.artifact_id FROM artifact_deps d JOIN affected a ON d.dep_kind='artifact' AND d.dep_ref=a.artifact_id)
           UPDATE artifacts SET invalidated_utc=now() WHERE artifact_id IN (SELECT artifact_id FROM affected)
             AND invalidated_utc IS NULL RETURNING artifact_id""", (dep_kind, dep_ref))]
    return hit


def reuse_stats(conn, since_sql: str = "1970-01-01") -> dict:
    r = conn.execute("""SELECT count(*) FILTER (WHERE hit) AS hits, count(*) FILTER (WHERE NOT hit) AS misses
                        FROM artifact_access WHERE at_utc >= %s""", (since_sql,)).fetchone()
    return {"hits": r["hits"], "misses": r["misses"]}
