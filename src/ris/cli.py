"""``ris``: Research Intelligence Studio application CLI (runtime plane).

  ris discover hf --kind daily|weekly|monthly --period P [--rerun]
  ris jobs
"""

from __future__ import annotations

import argparse
import json
import sys

from ris.artifacts.store import ArtifactStore
from ris.common.paths import data_dir
from ris.discovery.hf import HFPapersClient
from ris.discovery.ingest import DiscoveryStore, make_hf_listing_handler
from ris.workflow.jobs import Controller


def _runtime():
    d = data_dir()
    store = ArtifactStore(d / "artifacts")
    dstore = DiscoveryStore(d / "ingest.sqlite")
    ctl = Controller(d / "workflow.sqlite")
    ctl.register("hf_listing", make_hf_listing_handler(HFPapersClient(), store, dstore))
    return ctl, store, dstore


def cmd_discover(args) -> int:
    ctl, store, dstore = _runtime()
    key = None if not args.rerun else f"hf_listing:{args.kind}:{args.period}:rerun:{__import__('uuid').uuid4().hex[:6]}"
    jid = ctl.submit("hf_listing", {"kind": args.kind, "period": args.period}, idempotency_key=key,
                     breaker_key="huggingface.co", deadline_s=3600)
    ctl.run_until_idle(["hf_listing"])
    job = ctl.job(jid)
    source = {"daily": "hf_daily", "weekly": "hf_weekly", "monthly": "hf_monthly"}[args.kind]
    snaps = dstore.db.execute(
        "SELECT page, sha256, items FROM listing_snapshots WHERE source=? AND period=? AND job_id=? ORDER BY page",
        (source, args.period, jid)).fetchall()
    snapshot_items = sum(r["items"] for r in snaps)
    snapshot_ids = set()
    for r in snaps:
        snapshot_ids |= {str(i["paper"]["id"]) for i in json.loads(store.get(r["sha256"]))}
    recorded = {r["paper_key"].removeprefix("arxiv:") for r in dstore.records(source, args.period)}
    rejected = {r[0] for r in dstore.db.execute(
        "SELECT raw_id FROM rejected_items WHERE source=? AND period=?", (source, args.period))}
    covered = len(snapshot_ids & (recorded | rejected))
    summary = {"job_id": jid, "state": job["state"], "result": job["result"], "error": job["error"],
               "snapshot_pages": len(snaps), "snapshot_items": snapshot_items,
               "snapshot_unique_ids": len(snapshot_ids), "recorded": len(snapshot_ids & recorded),
               "rejected": len(snapshot_ids & rejected),
               "coverage": f"{covered}/{len(snapshot_ids)}",
               "duplicate_logical_records": dstore.duplicate_logical_records()}
    print(json.dumps(summary, indent=2, default=str))
    # An empty snapshot is never a pass: coverage over zero ids is vacuous.
    ok = (job["state"] == "SUCCEEDED" and len(snaps) > 0 and covered == len(snapshot_ids)
          and summary["duplicate_logical_records"] == 0)
    return 0 if ok else 1


def cmd_jobs(args) -> int:
    ctl, _, _ = _runtime()
    print(json.dumps(ctl.counts(), indent=2))
    return 0


def cmd_studio(args) -> int:
    try:
        from ris.api.studio import serve
    except ImportError as exc:  # fastapi/uvicorn are the optional "studio" extra
        print(f"RIS Studio needs the studio extra (fastapi, uvicorn): {exc}")
        return 2
    serve(host=args.host, port=args.port, open_browser=args.open)
    return 0


def main(argv: list[str] | None = None) -> None:
    from ris.common.env import load_env

    load_env()
    p = argparse.ArgumentParser(prog="ris")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("discover")
    dsub = d.add_subparsers(dest="source", required=True)
    hf = dsub.add_parser("hf")
    hf.add_argument("--kind", choices=["daily", "weekly", "monthly"], required=True)
    hf.add_argument("--period", required=True)
    hf.add_argument("--rerun", action="store_true", help="force a new job for an already-ingested period")
    hf.set_defaults(fn=cmd_discover)
    sub.add_parser("jobs").set_defaults(fn=cmd_jobs)
    st = sub.add_parser("studio", help="read-only local dashboard (RIS Studio)")
    st.add_argument("--host", default="127.0.0.1")
    st.add_argument("--port", type=int, default=8765)
    st.add_argument("--open", action="store_true", help="open the dashboard in the default browser")
    st.set_defaults(fn=cmd_studio)
    args = p.parse_args(argv)
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
