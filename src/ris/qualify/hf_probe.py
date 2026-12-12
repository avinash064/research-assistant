"""P0.06: probe and assert the Hugging Face daily/weekly/monthly listing contract.

Run: python -m ris.qualify.hf_probe [--date YYYY-MM-DD --week YYYY-Www --month YYYY-MM]
Raw responses are snapshotted by SHA-256 under $RIS_DATA_DIR/probes/hf/. Exit 0 iff every
contract assertion holds.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, date, datetime, timedelta

from ris.common.io import atomic_write_bytes, atomic_write_json, sha256_bytes, utc_now
from ris.common.paths import data_dir
from ris.discovery.hf import MAX_LIMIT, HFPapersClient, paper_fields
from ris.sources.http import FetchError

REQUIRED_ITEM_KEYS = {"paper", "publishedAt", "title"}
REQUIRED_PAPER_KEYS = {"id", "title", "upvotes", "authors", "summary", "publishedAt"}


def last_weekday(today: date) -> date:
    d = today - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def main(argv: list[str] | None = None) -> None:
    today = datetime.now(UTC).date()
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=last_weekday(today - timedelta(days=1)).isoformat())
    ap.add_argument("--week", default=(today - timedelta(days=7)).strftime("%G-W%V"))
    ap.add_argument("--month", default=(today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m"))
    args = ap.parse_args(argv)

    client = HFPapersClient()
    out_dir = data_dir() / "probes" / "hf"
    checks: list[tuple[str, bool, str]] = []
    listings = {}

    for kind, period in (("daily", args.date), ("weekly", args.week), ("monthly", args.month)):
        pages = list(client.iter_pages(kind, period))
        ids, snaps = [], []
        for pg in pages:
            digest = sha256_bytes(pg.raw)
            atomic_write_bytes(out_dir / f"{digest}.json", pg.raw)
            snaps.append({"page": pg.page, "sha256": digest, "items": len(pg.items)})
            ids += [i["paper"]["id"] for i in pg.items]
        items = [i for pg in pages for i in pg.items]
        listings[kind] = {"period": period, "pages": len(pages), "papers": len(ids), "snapshots": snaps}
        checks.append((f"{kind}: pages disjoint (no duplicate ids)", len(ids) == len(set(ids)), f"{len(ids)} ids"))
        checks.append((f"{kind}: last page short or empty (terminated)", len(pages[-1].items) < MAX_LIMIT, ""))
        missing = [k for i in items for k in REQUIRED_ITEM_KEYS - i.keys()]
        pmissing = [k for i in items for k in REQUIRED_PAPER_KEYS - (i.get("paper") or {}).keys()]
        checks.append((f"{kind}: required item/paper fields present", not missing and not pmissing,
                       f"missing={sorted(set(missing + pmissing))}"))
        for pg in pages:
            ups = [paper_fields(i)["upvotes"] for i in pg.items]
            if ups != sorted(ups, reverse=True):
                checks.append((f"{kind}: page {pg.page} ordered by upvotes desc", False, str(ups[:10])))
                break
        else:
            checks.append((f"{kind}: every page ordered by upvotes desc", True, ""))

    def expect_400(label: str, fn) -> None:
        try:
            fn()
            checks.append((label, False, "no error"))
        except FetchError as exc:
            checks.append((label, exc.status == 400, str(exc)))

    expect_400("limit above 100 rejected (HTTP 400)",
               lambda: client.http.get("https://huggingface.co/api/daily_papers", params={"week": args.week, "limit": 200}))
    future = (today + timedelta(days=30)).isoformat()
    expect_400("future date rejected (HTTP 400)", lambda: client.page("daily", future))

    report = {"probed_utc": utc_now(), "listings": listings,
              "checks": [{"check": c, "ok": ok, "detail": d} for c, ok, d in checks]}
    atomic_write_json(out_dir / "probe-report.json", report)
    print(json.dumps(report, indent=2))
    failed = [c for c, ok, _ in checks if not ok]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} contract checks passed")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
