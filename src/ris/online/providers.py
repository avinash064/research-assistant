"""Federated scholarly search providers (P1.15). Terms and limits: docs/architecture/v2-scholarly-api-audit.md.

Every provider turns its response into :class:`Record` and never sends an email address or other personal data.

| provider          | limit used here                              | abstract kept in shared memory |
|-------------------|----------------------------------------------|--------------------------------|
| arXiv             | one request per 3.1 s (PoliteClient)         | yes (CC0 metadata)             |
| OpenAlex          | keyless; 90 search calls per UTC day budget  | yes (CC0)                      |
| Semantic Scholar  | public pool, one try (429 means "throttled") | no (per-dataset licences)      |
| Crossref          | public pool, one request per 1.05 s          | not requested (may be copyright) |
| Hugging Face      | read-only papers search                      | arXiv abstract (CC0) via arXiv id |
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

from ris.common.io import atomic_write_json
from ris.common.paths import data_dir
from ris.identity.paper_id import parse_arxiv
from ris.sources.arxiv import ArxivClient
from ris.sources.http import FetchError, PoliteClient

INTERVALS = {"export.arxiv.org": 3.1, "arxiv.org": 3.1, "api.crossref.org": 1.05, "api.openalex.org": 0.15,
             "api.semanticscholar.org": 1.1, "huggingface.co": 0.5}
OPENALEX_DAILY_CALLS = 90  # keyless budget is $0.10/day and a search costs $0.001


@dataclass
class Record:
    provider: str
    provider_id: str
    title: str
    rank: int
    ids: dict[str, str] = field(default_factory=dict)       # arxiv, doi, openalex, s2
    abstract: str | None = None
    abstract_cc0: bool = False                               # may go to global shared memory
    authors: list[str] = field(default_factory=list)
    published: str | None = None                             # YYYY-MM-DD when known
    venue: str | None = None
    url: str | None = None
    license_url: str | None = None
    citations: int | None = None
    upvotes: int | None = None
    attribution: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def norm_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    d = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", doi.strip(), flags=re.I).lower()
    return d if d.startswith("10.") else None


def norm_arxiv(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return parse_arxiv(value).base
    except Exception:  # noqa: BLE001 - not an arXiv identifier
        return None


def _http() -> PoliteClient:
    return PoliteClient(min_interval_s=INTERVALS, max_retries=1, timeout_s=30.0)


class ArxivProvider:
    name = "arxiv"

    def __init__(self, http: PoliteClient | None = None):
        self.client = ArxivClient(http=http or _http())

    def search(self, query: str, *, limit: int, date_from=None, date_to=None, author=None) -> list[Record]:
        out = []
        for i, e in enumerate(self.client.search(query, max_results=limit, author=author, date_from=date_from,
                                                 date_to=date_to)):
            out.append(Record(provider=self.name, provider_id=e.arxiv.base, title=e.title, rank=i + 1,
                              ids={k: v for k, v in {"arxiv": e.arxiv.base, "doi": norm_doi(e.doi)}.items() if v},
                              abstract=e.abstract, abstract_cc0=True, authors=e.authors,
                              published=e.published.date().isoformat(), venue=e.journal_ref,
                              url=f"https://arxiv.org/abs/{e.arxiv.base}"))
        return out


class OpenAlexProvider:
    name = "openalex"
    SELECT = ("id,doi,title,publication_date,authorships,primary_location,ids,cited_by_count,abstract_inverted_index,"
              "best_oa_location")

    def __init__(self, http: PoliteClient | None = None, budget_path: Path | None = None):
        self.http = http or _http()
        self.budget_path = budget_path or data_dir() / "online" / "provider-budget.json"

    def _spend(self) -> bool:
        today = datetime.now(UTC).date().isoformat()
        b = json.loads(self.budget_path.read_text()) if self.budget_path.exists() else {}
        used = b.get(today, {}).get(self.name, 0)
        if used >= OPENALEX_DAILY_CALLS:
            return False
        b = {today: {**b.get(today, {}), self.name: used + 1}}
        atomic_write_json(self.budget_path, b)
        return True

    def search(self, query: str, *, limit: int, date_from=None, date_to=None, author=None) -> list[Record]:
        if not self._spend():
            raise BudgetExhausted(f"OpenAlex keyless budget of {OPENALEX_DAILY_CALLS} searches used today")
        filters = [f for f in (f"from_publication_date:{date_from}" if date_from else "",
                               f"to_publication_date:{date_to}" if date_to else "",
                               f"raw_author_name.search:{author}" if author else "") if f]
        params = {"search": query, "per-page": min(limit, 100), "select": self.SELECT}
        if filters:
            params["filter"] = ",".join(filters)
        data = json.loads(self.http.get("https://api.openalex.org/works", params=params).content)
        out = []
        for i, w in enumerate(data.get("results", [])):
            ids = w.get("ids") or {}
            oa = (w.get("best_oa_location") or {}).get("license")
            out.append(Record(
                provider=self.name, provider_id=(w.get("id") or "").rsplit("/", 1)[-1], title=w.get("title") or "",
                rank=i + 1, ids={k: v for k, v in {"openalex": (w.get("id") or "").rsplit("/", 1)[-1],
                                                   "doi": norm_doi(w.get("doi")), "arxiv": norm_arxiv(ids.get("arxiv"))
                                                   }.items() if v},
                abstract=_inverted(w.get("abstract_inverted_index")), abstract_cc0=True,
                authors=[(a.get("author") or {}).get("display_name", "") for a in (w.get("authorships") or [])][:25],
                published=w.get("publication_date"),
                venue=(((w.get("primary_location") or {}).get("source") or {}) or {}).get("display_name"),
                url=w.get("doi") or w.get("id"), license_url=_license(oa), citations=w.get("cited_by_count")))
        return out


class SemanticScholarProvider:
    name = "semantic_scholar"
    FIELDS = "title,year,publicationDate,externalIds,authors,venue,citationCount,url"

    def __init__(self, http: PoliteClient | None = None):
        self.http = http or _http()

    def search(self, query: str, *, limit: int, date_from=None, date_to=None, author=None) -> list[Record]:
        params = {"query": query if not author else f"{query} {author}", "limit": min(limit, 100), "fields": self.FIELDS}
        if date_from or date_to:
            params["publicationDateOrYear"] = f"{date_from or ''}:{date_to or ''}"
        data = json.loads(self.http.get("https://api.semanticscholar.org/graph/v1/paper/search", params=params).content)
        out = []
        for i, p in enumerate(data.get("data") or []):
            ext = p.get("externalIds") or {}
            out.append(Record(
                provider=self.name, provider_id=p.get("paperId") or "", title=p.get("title") or "", rank=i + 1,
                ids={k: v for k, v in {"s2": p.get("paperId"), "doi": norm_doi(ext.get("DOI")),
                                       "arxiv": norm_arxiv(ext.get("ArXiv"))}.items() if v},
                authors=[a.get("name", "") for a in (p.get("authors") or [])][:25],
                published=p.get("publicationDate") or (str(p["year"]) if p.get("year") else None),
                venue=p.get("venue") or None, url=p.get("url"), citations=p.get("citationCount"),
                attribution="Data from Semantic Scholar (semanticscholar.org)"))
        return out


class CrossrefProvider:
    name = "crossref"
    SELECT = "DOI,title,author,issued,container-title,is-referenced-by-count,license,URL"

    def __init__(self, http: PoliteClient | None = None):
        self.http = http or _http()

    def search(self, query: str, *, limit: int, date_from=None, date_to=None, author=None) -> list[Record]:
        params = {"query.bibliographic": query, "rows": min(limit, 100), "select": self.SELECT}
        if author:
            params["query.author"] = author
        filters = [f for f in (f"from-pub-date:{date_from}" if date_from else "",
                               f"until-pub-date:{date_to}" if date_to else "") if f]
        if filters:
            params["filter"] = ",".join(filters)
        data = json.loads(self.http.get("https://api.crossref.org/works", params=params).content)
        out = []
        for i, it in enumerate((data.get("message") or {}).get("items") or []):
            parts = ((it.get("issued") or {}).get("date-parts") or [[None]])[0]
            pub = "-".join(f"{x:02d}" if j else str(x) for j, x in enumerate(parts) if x) if parts and parts[0] else None
            lic = next((x.get("URL") for x in it.get("license") or [] if x.get("URL")), None)
            out.append(Record(
                provider=self.name, provider_id=norm_doi(it.get("DOI")) or "", title=(it.get("title") or [""])[0],
                rank=i + 1, ids={"doi": norm_doi(it.get("DOI"))} if norm_doi(it.get("DOI")) else {},
                authors=[" ".join(x for x in (a.get("given"), a.get("family")) if x) for a in it.get("author") or []][:25],
                published=pub, venue=(it.get("container-title") or [None])[0], url=it.get("URL"), license_url=lic,
                citations=it.get("is-referenced-by-count")))
        return out


class HuggingFacePapersProvider:
    name = "huggingface"

    def __init__(self, http: PoliteClient | None = None):
        self.http = http or _http()

    def search(self, query: str, *, limit: int, date_from=None, date_to=None, author=None) -> list[Record]:
        data = json.loads(self.http.get("https://huggingface.co/api/papers/search", params={"q": query}).content)
        out = []
        for item in data if isinstance(data, list) else []:
            p = item.get("paper") or {}
            pub = (p.get("publishedAt") or item.get("publishedAt") or "")[:10] or None
            if (date_from and pub and pub < date_from) or (date_to and pub and pub > date_to):
                continue
            authors = [a.get("name", "") for a in p.get("authors") or []]
            if author and not any(author.lower() in a.lower() for a in authors):
                continue
            aid = norm_arxiv(p.get("id"))
            if not aid:
                continue
            out.append(Record(provider=self.name, provider_id=aid, title=p.get("title") or item.get("title") or "",
                              rank=len(out) + 1, ids={"arxiv": aid}, abstract=p.get("summary"), abstract_cc0=True,
                              authors=authors[:25], published=pub, url=f"https://huggingface.co/papers/{aid}",
                              upvotes=p.get("upvotes")))
            if len(out) >= limit:
                break
        return out


class BudgetExhausted(FetchError):
    pass


def _inverted(index: dict | None) -> str | None:
    if not index:
        return None
    pos = sorted((p, w) for w, ps in index.items() for p in ps)
    return " ".join(w for _, w in pos) or None


def _license(code: str | None) -> str | None:
    table = {"cc-by": "https://creativecommons.org/licenses/by/4.0/", "cc0": "https://creativecommons.org/publicdomain/zero/1.0/",
             "cc-by-sa": "https://creativecommons.org/licenses/by-sa/4.0/",
             "cc-by-nc": "https://creativecommons.org/licenses/by-nc/4.0/"}
    return table.get((code or "").lower())


def default_providers() -> list:
    http = _http()  # one client: per-host intervals are shared across providers
    return [ArxivProvider(http), OpenAlexProvider(http), SemanticScholarProvider(http), CrossrefProvider(http),
            HuggingFacePapersProvider(http)]


def today() -> str:
    return date.today().isoformat()
