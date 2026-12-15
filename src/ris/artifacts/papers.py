"""A removable object tier and public, searchable snapshots. PostgreSQL remains authoritative."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import threading
from pathlib import Path

from ris.common.io import atomic_write_bytes, canonical_json, sha256_bytes, sha256_file
from ris.common.paths import data_dir
from ris.llm import weights

RESERVE = 5 * 1024**3


def configured():
    return (data_dir() / "llm/expansion.json").is_file()


def directory(required=False):
    base = weights.root()
    if base:
        return base.parent / "papers"
    if required and configured():
        raise OSError("Expansion unavailable. Reconnect the verified drive and retry.")
    return None


def capacity(path, amount):
    if shutil.disk_usage(path.parent).free < RESERVE + amount:
        raise OSError("Expansion has insufficient space for this paper")
    if not os.access(path.parent, os.W_OK):
        raise PermissionError("Expansion is read-only")


def object_path(root: Path, sha: str, *, write_size=None, verify=False):
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise ValueError("Invalid artifact digest")
    rel = Path("objects") / sha[:2] / sha[2:4] / sha
    local = root / rel
    if local.is_file() or root.resolve() != (data_dir() / "artifacts").resolve() or not configured():
        return local
    external = directory(required=write_size is not None)
    if not external:
        return local
    file = external / rel
    if write_size is not None:
        capacity(external, write_size)
    elif verify and file.is_file() and sha256_file(file) != sha:
        raise OSError("External artifact failed verification")
    return file


def snapshot(conn):
    """No personal profile, access log, private abstract, scoped analysis or query history."""
    target = directory(required=True)
    if not target:
        return 0
    rows = conn.execute("""
        SELECT p.paper_id,p.title,p.authors,p.published,p.venue,p.license_url,
          CASE WHEN p.abstract_scope='global' THEN p.abstract END AS abstract,
          ARRAY(SELECT DISTINCT a.kind FROM artifacts a WHERE a.paper_id=p.paper_id AND a.scope='global'
             AND a.invalidated_utc IS NULL AND a.kind<>'explanation.unit' ORDER BY a.kind) AS available,
          ARRAY(SELECT DISTINCT s.revision FROM sections s WHERE s.paper_id=p.paper_id AND s.scope='global'
             ORDER BY s.revision) AS revisions
        FROM papers p WHERE EXISTS (SELECT FROM provider_records r
            WHERE r.paper_id=p.paper_id AND r.scope='global' AND r.provider IN
              ('arxiv','openalex','semantic_scholar','crossref','huggingface'))
        ORDER BY p.paper_id
    """).fetchall()
    payload = b"".join((canonical_json(dict(r))+"\n").encode() for r in rows)
    path = target / "catalog.jsonl"
    if not path.exists() or sha256_file(path) != sha256_bytes(payload):
        capacity(target, len(payload))
        atomic_write_bytes(path, payload)
    return len(rows)


def sync(stop: threading.Event, dsn=None):
    import logging
    from ris.scimem import db

    while not stop.is_set():
        try:
            if directory():
                with db.connect(dsn, autocommit=True) as conn:
                    snapshot(conn)
        except Exception as exc:
            logging.warning("Expansion paper snapshot deferred (%s)", type(exc).__name__)
        stop.wait(60)


def health(verify=False):
    base = directory()
    out = {"configured": configured(), "mounted": bool(base)}
    if not base:
        return out
    try:
        out.update(free_bytes=shutil.disk_usage(base.parent).free, writable=os.access(base.parent, os.W_OK),
                   reserve_bytes=RESERVE, records=sum(1 for _ in (base/"catalog.jsonl").open())
                   if (base/"catalog.jsonl").exists() else 0)
        if verify:
            out["invalid"] = [p.name for p in (base/"objects").glob("*/*/*")
                              if re.fullmatch("[a-f0-9]{64}", p.name) and sha256_file(p) != p.name]
            out["models"] = {}
            for file in (data_dir()/"llm/weights").glob("*/*/*.json"):
                repo = "/".join(file.parts[-3:-1])
                try:
                    ok = weights.installed(repo, file.stem, list(json.loads(file.read_text())), verify=True)
                except (RuntimeError, OSError, ValueError):
                    ok = None
                out["models"][repo+"@"+file.stem] = bool(ok)
    except OSError as e:
        out["error"] = type(e).__name__
    return out


if __name__ == "__main__":
    from ris.scimem import db
    parser = argparse.ArgumentParser()
    parser.add_argument("--search")
    parser.add_argument("--snapshot", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.snapshot:
        with db.connect() as c:
            print("Public records", snapshot(c))
    if args.search:
        with (directory(True)/"catalog.jsonl").open() as stream:
            for line in stream:
                if args.search.casefold() in line.casefold():
                    rec = json.loads(line)
                    print(rec["paper_id"], rec["title"])
    else:
        print(json.dumps(health(args.verify), indent=2))
