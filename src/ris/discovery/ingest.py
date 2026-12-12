"""Hugging Face discovery ingestion (P1.04): listing pages -> CAS snapshots -> DiscoveryRecords.

Durable job kind ``hf_listing`` with payload {"kind": daily|weekly|monthly, "period": ...}.
* Each raw page body is stored content-addressed before parsing (the snapshot is the ground truth for
  coverage evaluation, P1.09).
* Items become ``DiscoveryRecord`` contracts (validated) and are upserted on their identity
  (source, period, paper_key): re-ingestion never creates duplicate logical records.
* Items whose id cannot be resolved are kept as explicit rejections, never silently dropped.
* A checkpoint after every page makes a crashed job resume at the next page.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from ris.artifacts.store import ArtifactStore
from ris.common.io import utc_now
from ris.contracts.models import DiscoveryRecord, DiscoverySource
from ris.discovery.hf import MAX_LIMIT, HFPapersClient, paper_fields
from ris.identity.paper_id import IdentityError, paper_key
from ris.workflow.jobs import JobContext

SOURCE = {"daily": DiscoverySource.HF_DAILY, "weekly": DiscoverySource.HF_WEEKLY,
          "monthly": DiscoverySource.HF_MONTHLY}

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    paper_key TEXT PRIMARY KEY, arxiv_id TEXT, hf_paper_id TEXT, title TEXT NOT NULL,
    first_seen_utc TEXT NOT NULL, updated_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS discovery_records (
    source TEXT NOT NULL, period TEXT NOT NULL, paper_key TEXT NOT NULL REFERENCES papers(paper_key),
    title TEXT NOT NULL, rank INTEGER, upvotes INTEGER, github_repo TEXT, snapshot_sha256 TEXT NOT NULL,
    first_observed_utc TEXT NOT NULL, observed_utc TEXT NOT NULL,
    PRIMARY KEY (source, period, paper_key));
CREATE TABLE IF NOT EXISTS listing_snapshots (
    source TEXT NOT NULL, period TEXT NOT NULL, page INTEGER NOT NULL, sha256 TEXT NOT NULL,
    items INTEGER NOT NULL, observed_utc TEXT NOT NULL, job_id TEXT NOT NULL,
    PRIMARY KEY (job_id, page));  -- one row per observation; identical bytes across jobs share the CAS blob
CREATE TABLE IF NOT EXISTS rejected_items (
    source TEXT NOT NULL, period TEXT NOT NULL, raw_id TEXT NOT NULL, reason TEXT NOT NULL,
    snapshot_sha256 TEXT NOT NULL, PRIMARY KEY (source, period, raw_id));
"""


class DiscoveryStore:
    def __init__(self, path: str | Path):
        self.db = sqlite3.connect(path, isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def upsert(self, rec: DiscoveryRecord, *, arxiv_id: str | None, hf_paper_id: str) -> None:
        now = utc_now()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute(
                "INSERT INTO papers VALUES (?,?,?,?,?,?) ON CONFLICT(paper_key) DO UPDATE SET "
                "title=excluded.title, updated_utc=excluded.updated_utc",
                (rec.paper_key, arxiv_id, hf_paper_id, rec.title, now, now))
            self.db.execute(
                "INSERT INTO discovery_records VALUES (?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(source, period, paper_key) DO UPDATE SET title=excluded.title, rank=excluded.rank, "
                "upvotes=excluded.upvotes, github_repo=excluded.github_repo, "
                "snapshot_sha256=excluded.snapshot_sha256, observed_utc=excluded.observed_utc",
                (str(rec.source), rec.period, rec.paper_key, rec.title, rec.rank, rec.upvotes, rec.github_repo,
                 rec.snapshot.sha256, now, rec.observed_utc.isoformat()))
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def record_snapshot(self, source: str, period: str, page: int, sha: str, items: int, job_id: str | None) -> None:
        self.db.execute("INSERT OR REPLACE INTO listing_snapshots VALUES (?,?,?,?,?,?,?)",
                        (source, period, page, sha, items, utc_now(), job_id))

    def reject(self, source: str, period: str, raw_id: str, reason: str, sha: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO rejected_items VALUES (?,?,?,?,?)", (source, period, raw_id, reason, sha))

    def records(self, source: str | None = None, period: str | None = None) -> list[dict]:
        q, a = "SELECT * FROM discovery_records WHERE 1=1", []
        if source:
            q, a = q + " AND source=?", a + [source]
        if period:
            q, a = q + " AND period=?", a + [period]
        return [dict(r) for r in self.db.execute(q + " ORDER BY source, period, rank", a)]

    def duplicate_logical_records(self) -> int:
        """Rows sharing (source, period, paper_key). Always 0 by schema; measured, not assumed."""
        return self.db.execute(
            "SELECT COALESCE(SUM(n-1),0) FROM (SELECT COUNT(*) n FROM discovery_records "
            "GROUP BY source, period, paper_key)").fetchone()[0]


def make_hf_listing_handler(client: HFPapersClient, store: ArtifactStore, dstore: DiscoveryStore):
    def handle(ctx: JobContext) -> dict:
        kind, period = ctx.payload["kind"], ctx.payload["period"]
        source = SOURCE[kind]
        start = (ctx.checkpoint or {}).get("next_page", 0)
        totals = dict((ctx.checkpoint or {}).get("totals", {"records": 0, "rejected": 0}))
        page = start
        while True:
            pg = client.page(kind, period, page, MAX_LIMIT)
            ref = store.put(pg.raw, media_type="application/json", source_uri=pg.url)
            dstore.record_snapshot(str(source), period, page, ref.sha256, len(pg.items), ctx.job_id)
            observed = datetime.now(UTC)
            for idx, item in enumerate(pg.items):
                f = paper_fields(item)
                try:
                    key = paper_key(f["hf_paper_id"])
                except IdentityError as exc:
                    dstore.reject(str(source), period, f["hf_paper_id"] or f"<page{page}:{idx}>", str(exc), ref.sha256)
                    totals["rejected"] += 1
                    continue
                rec = DiscoveryRecord(source=source, period=period, paper_key=key, title=f["title"] or key,
                                      rank=page * MAX_LIMIT + idx + 1, upvotes=f["upvotes"],
                                      github_repo=f["github_repo"], snapshot=ref, observed_utc=observed)
                dstore.upsert(rec, arxiv_id=key.removeprefix("arxiv:") if key.startswith("arxiv:") else None,
                              hf_paper_id=f["hf_paper_id"])
                totals["records"] += 1
            page += 1
            ctx.save_checkpoint({"next_page": page, "totals": totals})
            if len(pg.items) < MAX_LIMIT:
                break
        return {"source": str(source), "period": period, "pages": page, **totals}

    return handle
