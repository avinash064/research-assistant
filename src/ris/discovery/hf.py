"""Hugging Face papers listing client (daily / weekly / monthly).

Observed contract (P0.06 probe, 2026-12-13; docs/experiments/hf-daily-papers-api-contract.md):
  GET https://huggingface.co/api/daily_papers?{date=YYYY-MM-DD | week=YYYY-Www | month=YYYY-MM}&p=<page>&limit=<n>
  * default limit 50, maximum 100 (larger -> HTTP 400)
  * p is a 0-based page index; pages are disjoint; an empty page ends the listing
  * items ordered by paper.upvotes descending
  * future dates / invalid weeks -> HTTP 400; dates without submissions (weekends) -> []
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date

from ris.sources.http import FetchError, PoliteClient

API = "https://huggingface.co/api/daily_papers"
MAX_LIMIT = 100
MAX_PAGES = 200  # hard stop: 20k papers per listing

PERIOD_RE = {
    "daily": re.compile(r"^\d{4}-\d{2}-\d{2}$"),
    "weekly": re.compile(r"^\d{4}-W\d{2}$"),
    "monthly": re.compile(r"^\d{4}-\d{2}$"),
}
PARAM = {"daily": "date", "weekly": "week", "monthly": "month"}


@dataclass
class ListingPage:
    kind: str
    period: str
    page: int
    limit: int
    url: str
    raw: bytes
    items: list[dict]


def validate_period(kind: str, period: str) -> None:
    if kind not in PERIOD_RE:
        raise ValueError(f"unknown listing kind {kind!r}")
    if not PERIOD_RE[kind].match(period):
        raise ValueError(f"period {period!r} invalid for {kind}")
    if kind == "daily":
        date.fromisoformat(period)


class HFPapersClient:
    def __init__(self, client: PoliteClient | None = None):
        self.http = client or PoliteClient(min_interval_s={"huggingface.co": 0.5})

    def page(self, kind: str, period: str, page: int = 0, limit: int = MAX_LIMIT) -> ListingPage:
        validate_period(kind, period)
        if not 1 <= limit <= MAX_LIMIT:
            raise ValueError(f"limit must be 1..{MAX_LIMIT}")
        params = {PARAM[kind]: period, "p": page, "limit": limit}
        resp = self.http.get(API, params=params)
        items = json.loads(resp.content)
        if not isinstance(items, list):
            raise FetchError(f"unexpected listing payload type {type(items).__name__}")
        return ListingPage(kind, period, page, limit, resp.url, resp.content, items)

    def iter_pages(self, kind: str, period: str, limit: int = MAX_LIMIT):
        """Yield every page until an empty or short page. Raises if the listing never terminates."""
        for p in range(MAX_PAGES):
            pg = self.page(kind, period, p, limit)
            yield pg
            if len(pg.items) < limit:
                return
        raise FetchError(f"listing {kind}:{period} exceeded {MAX_PAGES} pages")


def paper_fields(item: dict) -> dict:
    """Extract the fields RIS relies on from one listing item (untrusted data: only typed fields)."""
    paper = item.get("paper") or {}
    pid = str(paper.get("id", ""))
    return {
        "hf_paper_id": pid,
        "title": str(paper.get("title") or item.get("title") or "").strip(),
        "upvotes": int(paper.get("upvotes") or 0),
        "github_repo": paper.get("githubRepo") or None,
        "published_at": paper.get("publishedAt"),
        "submitted_on_daily_at": paper.get("submittedOnDailyAt"),
    }
