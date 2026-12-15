"""Content-addressed, immutable artifact store (P1.01).

Layout: <root>/objects/<sha[0:2]>/<sha[2:4]>/<sha>   (read-only files)
Index:  <root>/artifacts.sqlite  (sha -> size/media type; every observed source URI)

* put is idempotent: same bytes -> same address, no rewrite; new source URIs are appended.
* writes are atomic (temp file + rename) and the object is made read-only.
* reads verify the hash, so corruption is detected rather than propagated.
"""

from __future__ import annotations

import os
import sqlite3
import stat
from datetime import UTC, datetime
from pathlib import Path

from ris.common.io import atomic_write_bytes, sha256_bytes, sha256_file, utc_now
from ris.contracts.models import ArtifactRef
from ris.artifacts.papers import object_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS artifacts (
    sha256 TEXT PRIMARY KEY, size_bytes INTEGER NOT NULL, media_type TEXT NOT NULL, first_seen_utc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS artifact_sources (
    sha256 TEXT NOT NULL REFERENCES artifacts(sha256), source_uri TEXT NOT NULL, retrieved_utc TEXT NOT NULL,
    PRIMARY KEY (sha256, source_uri));
"""


class IntegrityError(RuntimeError):
    pass


class ArtifactStore:
    def __init__(self, root: str | Path, *, paper=False):
        self.paper = paper
        self.root = Path(root)
        (self.root / "objects").mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.root / "artifacts.sqlite", isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def path(self, sha256: str) -> Path:
        return object_path(self.root, sha256)

    def put(self, data: bytes, *, media_type: str, source_uri: str | None = None) -> ArtifactRef:
        digest = sha256_bytes(data)
        target = object_path(self.root, digest, write_size=len(data) if self.paper else None)
        if not self.paper and not target.exists():
            target = self.root / "objects" / digest[:2] / digest[2:4] / digest
        if target.exists():
            if target.stat().st_size != len(data) or sha256_file(target) != digest:
                raise IntegrityError(f"stored object {digest} is corrupt")
        else:
            atomic_write_bytes(target, data)
            if target.is_relative_to(self.root):
                os.chmod(target, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            elif sha256_file(target) != digest:
                raise IntegrityError("Expansion paper write verification failed")
        now = utc_now()
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("INSERT OR IGNORE INTO artifacts VALUES (?,?,?,?)", (digest, len(data), media_type, now))
            if source_uri:
                self.db.execute("INSERT OR IGNORE INTO artifact_sources VALUES (?,?,?)", (digest, source_uri, now))
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        row = self.db.execute("SELECT * FROM artifacts WHERE sha256=?", (digest,)).fetchone()
        return ArtifactRef(sha256=digest, size_bytes=row["size_bytes"], media_type=row["media_type"],
                           source_uri=source_uri, retrieved_utc=datetime.now(UTC))

    def get(self, sha256: str) -> bytes:
        p = self.path(sha256)
        if not p.exists():
            raise KeyError(sha256)
        data = p.read_bytes()
        if sha256_bytes(data) != sha256:
            raise IntegrityError(f"object {sha256} failed hash verification")
        return data

    def has(self, sha256: str) -> bool:
        return self.path(sha256).exists()

    def find_source(self, source_uri: str) -> str | None:
        """SHA-256 of a previously stored, still intact object fetched from ``source_uri`` (resumable downloads)."""
        row = self.db.execute("SELECT sha256 FROM artifact_sources WHERE source_uri=? ORDER BY retrieved_utc DESC",
                              (source_uri,)).fetchone()
        if row and self.has(row["sha256"]) and self.path(row["sha256"]).stat().st_size > 0:
            return row["sha256"]
        return None

    def sources(self, sha256: str) -> list[str]:
        return [r["source_uri"] for r in self.db.execute(
            "SELECT source_uri FROM artifact_sources WHERE sha256=? ORDER BY retrieved_utc", (sha256,))]

    def verify_all(self) -> dict:
        bad, count = [], 0
        for row in self.db.execute("SELECT sha256 FROM artifacts"):
            count += 1
            p = self.path(row["sha256"])
            if not p.exists() or sha256_file(p) != row["sha256"]:
                bad.append(row["sha256"])
        return {"objects": count, "corrupt_or_missing": bad, "ok": not bad}
