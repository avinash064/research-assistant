"""``ris``: Research Intelligence Studio application CLI (runtime plane).

  ris discover hf --kind daily|weekly|monthly --period P [--rerun]
  ris jobs
  ris blog [--paper ID ...] [--arxiv ID ...] [--model M] [--force] [--dry-run] [--recheck]
  ris up [--host 127.0.0.1] [--port 8770] [--open]     # one package: database + search, Workspace and Studio
  ris studio [--port 8765] [--open]                     # the Studio alone (loopback), for the qualification tools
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


def cmd_up(args) -> int:
    """One package: start the shared-memory database (if it is not running) and serve search, the Research
    Workspace and the Studio as one app behind one login."""
    try:
        import uvicorn

        from ris.online.app import create_app
        from ris.scimem import server
    except ImportError as exc:
        print(f"ris up needs the online extras (fastapi, uvicorn, psycopg): {exc}")
        return 2
    if not server.running():
        server.start()
    url = f"http://{args.host}:{args.port}/"
    print(f"RIS on {url}  (search and shared memory: /  ·  Research Workspace: /workspace  ·  Studio: /studio/)")
    if args.open:
        import threading
        import webbrowser

        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(subscriptions=True), host=args.host, port=args.port, log_level="warning")
    return 0


def cmd_blog(args) -> int:
    from ris.blog.run import DEFAULT_MODEL, BlogError, corpus_papers, fetch_arxiv, generate
    from ris.common.paths import repo_root
    from ris.providers.budget import Budget, BudgetExceeded
    from ris.providers.gemini_text import GeminiText, ProviderError

    d = data_dir()
    store = ArtifactStore(d / "artifacts")
    if args.recheck:
        from ris.blog.run import recheck
        results = [recheck(path, store) for path in sorted((d / "blog" / "posts").glob("*.json"))]
        for r in results:
            print(json.dumps(r))
        return 0 if results and all(r["status"] == "numbers_checked" for r in results) else 1
    dev, held_out = corpus_papers(repo_root())
    papers = dev if not args.paper and not args.arxiv else [p for p in dev if p["arxiv_id"] in (args.paper or [])]
    unknown = sorted(set(args.paper or []) - {p["arxiv_id"] for p in dev})
    if unknown:
        print(f"not in the development set: {', '.join(unknown)} (use --arxiv for other papers)")
        return 2
    for aid in args.arxiv or []:
        if aid in held_out and not args.allow_held_out:
            print(f"{aid} is in the held-out evaluation set; refusing (pass --allow-held-out to override)")
            return 2
        papers.append(fetch_arxiv(aid, store))
    try:
        provider = GeminiText(args.model or DEFAULT_MODEL)
    except ProviderError as exc:
        print(f"provider unavailable: {exc}")
        return 3
    budget = Budget(d / "budget" / "usage.jsonl")
    rc = 0
    for paper in papers:
        try:
            out = generate(paper, store, provider, budget, d / "blog" / "posts", force=args.force,
                           dry_run=args.dry_run)
        except BudgetExceeded as exc:
            print(json.dumps({"arxiv_id": paper["arxiv_id"], "stopped": f"budget: {exc}"}))
            return 4
        except (BlogError, ProviderError, ValueError) as exc:
            out, rc = {"arxiv_id": paper["arxiv_id"], "error": str(exc)[:300]}, 1
        print(json.dumps(out, default=str))
    print(json.dumps({"spent_estimate_usd": budget.spent()}))
    return rc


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
    b = sub.add_parser("blog", help="blog-style summaries of papers (Gemini; numbers checked against the PDF)")
    b.add_argument("--paper", action="append", help="development-set arXiv id (default: all five)")
    b.add_argument("--arxiv", action="append", help="any public arXiv id; the PDF is fetched into the store")
    b.add_argument("--allow-held-out", action="store_true", help="permit held-out evaluation papers")
    b.add_argument("--model", help="Gemini model id")
    b.add_argument("--force", action="store_true", help="regenerate even if an identical post exists")
    b.add_argument("--dry-run", action="store_true", help="count tokens and show the budget reservation only")
    b.add_argument("--recheck", action="store_true", help="re-run the number checks on stored posts (no model call)")
    b.set_defaults(fn=cmd_blog)
    up = sub.add_parser("up", help="one package: database + search, Research Workspace and Studio on one address")
    up.add_argument("--host", default="127.0.0.1")
    up.add_argument("--port", type=int, default=8770)
    up.add_argument("--open", action="store_true")
    up.set_defaults(fn=cmd_up)
    st = sub.add_parser("studio", help="read-only local dashboard (RIS Studio) on its own, for the qualification tools")
    st.add_argument("--host", default="127.0.0.1")
    st.add_argument("--port", type=int, default=8765)
    st.add_argument("--open", action="store_true", help="open the dashboard in the default browser")
    st.set_defaults(fn=cmd_studio)
    args = p.parse_args(argv)
    sys.exit(args.fn(args))


if __name__ == "__main__":
    main()
