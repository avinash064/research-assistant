"""Canonical paper registry (P1.14): one paper per work across providers.

* Identifiers are normalised (arXiv base id without version, lower-case DOI without resolver prefix, OpenAlex W id,
  Semantic Scholar paper id) and every one a provider used is kept in ``paper_ids``.
* The canonical ``paper_id`` prefers ``arxiv:`` then ``doi:`` then ``openalex:`` then ``s2:``.
* When a new record links identifiers already attached to two different papers (a preprint and its published
  version found separately), the two are merged into the higher-precedence id in one transaction.
* Abstracts go to shared (global) memory only from CC0 sources (arXiv, OpenAlex); others are not stored.
"""
from __future__ import annotations

import json
import re

import psycopg

from ris.online.providers import Record

PRECEDENCE = ("arxiv", "doi", "openalex", "s2")


def canonical_id(ids: dict[str, str]) -> str:
    for scheme in PRECEDENCE:
        if ids.get(scheme):
            return f"{scheme}:{ids[scheme]}"
    raise ValueError("record has no usable identifier")


def _rank(paper_id: str) -> int:
    return PRECEDENCE.index(paper_id.split(":", 1)[0])


def title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())


COLS = ("title, abstract, abstract_scope, authors, published, venue, license_url, retain_bytes, links, "
        "first_seen_utc, updated_utc, embedding")


def _merge(conn: psycopg.Connection, keep: str, drop: str) -> None:
    """Fold paper ``drop`` into ``keep``: fill keep's missing fields, re-point every reference, delete drop."""
    conn.execute("""UPDATE papers k SET abstract = COALESCE(k.abstract, d.abstract),
                        published = COALESCE(k.published, d.published), venue = COALESCE(k.venue, d.venue),
                        license_url = COALESCE(k.license_url, d.license_url), links = d.links || k.links,
                        first_seen_utc = LEAST(k.first_seen_utc, d.first_seen_utc)
                    FROM papers d WHERE k.paper_id = %s AND d.paper_id = %s""", (keep, drop))
    for table in ("paper_ids", "provider_records", "paper_revisions", "sections", "evidence", "artifacts",
                  "search_hits"):
        conn.execute(f"UPDATE {table} SET paper_id=%s WHERE paper_id=%s", (keep, drop))
    conn.execute("DELETE FROM papers WHERE paper_id=%s", (drop,))


def _rekey(conn: psycopg.Connection, old: str, new: str) -> None:
    """A better identifier arrived for an existing paper: copy it under the new key, then merge the old one in."""
    conn.execute(f"INSERT INTO papers(paper_id, {COLS}) SELECT %s, {COLS} FROM papers WHERE paper_id=%s", (new, old))
    _merge(conn, new, old)


def upsert(conn: psycopg.Connection, rec: Record, *, scope: str = "global",
           extra_ids: set[tuple[str, str]] = frozenset()) -> tuple[str, bool]:
    """Register one provider record. ``extra_ids`` are the other identifiers of the same work (a work can carry
    several DOIs, e.g. a preprint posted twice). Returns (canonical paper_id, created). Call inside a transaction."""
    pairs = sorted({(k, v) for k, v in rec.ids.items() if v} | set(extra_ids))
    if not pairs:
        raise ValueError(f"{rec.provider} record without identifiers")
    ids = {k: v for k, v in pairs}  # one value per scheme for the canonical key (sorted: deterministic)
    found = {r["paper_id"] for r in conn.execute(
        "SELECT paper_id FROM paper_ids WHERE (scheme, value) IN (SELECT * FROM unnest(%s::text[], %s::text[]))",
        ([k for k, _ in pairs], [v for _, v in pairs]))}
    target = canonical_id(dict(sorted(pairs, reverse=True)))  # lowest value per scheme wins the canonical key
    created = not found
    if found:
        best = min(found | {target}, key=_rank)
        if best not in found:
            first = min(found, key=_rank)
            _rekey(conn, first, best)
            found = (found - {first}) | {best}
        for other in found - {best}:
            _merge(conn, best, other)
        target = best
    abstract = rec.abstract if rec.abstract_cc0 else None
    conn.execute(
        """INSERT INTO papers(paper_id, title, abstract, authors, published, venue, license_url, links)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
           ON CONFLICT (paper_id) DO UPDATE SET
             title = CASE WHEN papers.title = '' THEN EXCLUDED.title ELSE papers.title END,
             abstract = COALESCE(papers.abstract, EXCLUDED.abstract),
             authors = CASE WHEN jsonb_array_length(papers.authors) = 0 THEN EXCLUDED.authors ELSE papers.authors END,
             published = COALESCE(papers.published, EXCLUDED.published),
             venue = COALESCE(papers.venue, EXCLUDED.venue),
             license_url = COALESCE(papers.license_url, EXCLUDED.license_url),
             links = papers.links || EXCLUDED.links,
             updated_utc = now()""",
        (target, rec.title or "", abstract, json.dumps(rec.authors), _date(rec.published), rec.venue,
         rec.license_url, json.dumps({rec.provider: rec.url} if rec.url else {})))
    for scheme, value in pairs:
        conn.execute("INSERT INTO paper_ids VALUES (%s, %s, %s) ON CONFLICT (scheme, value) DO UPDATE SET paper_id=%s",
                     (scheme, value, target, target))
    payload = {k: v for k, v in rec.as_dict().items() if k not in ("abstract",) or rec.abstract_cc0}
    conn.execute(
        """INSERT INTO provider_records(provider, provider_id, paper_id, scope, payload) VALUES (%s,%s,%s,%s,%s)
           ON CONFLICT (provider, provider_id) DO UPDATE SET paper_id=EXCLUDED.paper_id, payload=EXCLUDED.payload,
             fetched_utc=now()""",
        (rec.provider, rec.provider_id or canonical_id(ids), target,
         scope if rec.provider == "semantic_scholar" else "global", json.dumps(payload)))
    return target, created


def _date(value: str | None) -> str | None:
    if not value:
        return None
    if re.fullmatch(r"\d{4}", value):
        return f"{value}-01-01"
    if re.fullmatch(r"\d{4}-\d{2}", value):
        return f"{value}-01"
    return value[:10] if re.match(r"\d{4}-\d{2}-\d{2}", value) else None
