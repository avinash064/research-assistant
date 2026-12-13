"""arXiv metadata, PDF and LaTeX source retrieval (P1.05).

* Metadata: export.arxiv.org Atom API (parsed with defusedxml: external XML is untrusted).
* Artifacts: versioned PDF (arxiv.org/pdf/<id>v<n>) and e-print source (arxiv.org/e-print/<id>v<n>),
  stored in the content-addressed artifact store.
* Politeness: >= 3 s between requests to arXiv hosts (PoliteClient).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from defusedxml import ElementTree as ET

from ris.artifacts.store import ArtifactStore
from ris.contracts.models import ArtifactRef
from ris.identity.paper_id import ArxivId, parse_arxiv
from ris.sources.http import FetchError, PoliteClient

API = "https://export.arxiv.org/api/query"
NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom",
      "os": "http://a9.com/-/spec/opensearch/1.1/"}
SOURCE_TYPES = {
    b"\x1f\x8b": "application/gzip",
    b"%PDF": "application/pdf",
}


@dataclass
class ArxivEntry:
    arxiv: ArxivId                # base id + latest version reported by the API
    title: str
    abstract: str
    authors: list[str]
    published: datetime
    updated: datetime
    primary_category: str | None
    categories: list[str] = field(default_factory=list)
    doi: str | None = None
    journal_ref: str | None = None
    comment: str | None = None

    @property
    def latest_version(self) -> int:
        return self.arxiv.version or 1


def _text(node, path: str) -> str | None:
    el = node.find(path, NS)
    return re.sub(r"\s+", " ", el.text).strip() if el is not None and el.text else None


def parse_feed(xml: bytes) -> list[ArxivEntry]:
    root = ET.fromstring(xml)
    entries = []
    for e in root.findall("a:entry", NS):
        raw_id = _text(e, "a:id") or ""
        if "/api/errors" in raw_id:
            raise FetchError(f"arXiv API error: {_text(e, 'a:summary')}")
        aid = parse_arxiv(raw_id)
        prim = e.find("arxiv:primary_category", NS)
        entries.append(ArxivEntry(
            arxiv=aid,
            title=_text(e, "a:title") or "",
            abstract=_text(e, "a:summary") or "",
            authors=[_text(a, "a:name") or "" for a in e.findall("a:author", NS)],
            published=datetime.fromisoformat(_text(e, "a:published").replace("Z", "+00:00")),
            updated=datetime.fromisoformat(_text(e, "a:updated").replace("Z", "+00:00")),
            primary_category=prim.get("term") if prim is not None else None,
            categories=[c.get("term") for c in e.findall("a:category", NS)],
            doi=_text(e, "arxiv:doi"),
            journal_ref=_text(e, "arxiv:journal_ref"),
            comment=_text(e, "arxiv:comment"),
        ))
    return entries


STOPWORDS = set("a an and are as at be but by for from has have in into is it its of on or such than that the their "
                "then there these this to was were which with via".split())


def _quote(term: str) -> str:
    term = re.sub(r'["\\]', " ", term).strip()
    return f'"{term}"' if " " in term else term


def build_query(text: str, *, author: str | None = None, category: str | None = None, date_from: str | None = None,
                date_to: str | None = None) -> str:
    """arXiv ``search_query``: free text over all fields, AND-ed with author, category and submission-date filters."""
    # arXiv's index drops English stop words: requiring one (all:of) makes the whole AND query match nothing
    words = [w for w in re.findall(r"[\w.+-]+", text or "")
             if w.upper() not in ("AND", "OR", "ANDNOT") and w.lower() not in STOPWORDS]
    parts = [" AND ".join(f"all:{w}" for w in words)] if words else []
    if author:
        parts.append(f"au:{_quote(author)}")
    if category:
        if not re.fullmatch(r"[a-z-]+(\.[A-Za-z-]+)?", category):
            raise ValueError(f"invalid arXiv category {category!r}")
        parts.append(f"cat:{category}")
    if date_from or date_to:
        lo = (date_from or "1991-01-01").replace("-", "") + "0000"
        hi = (date_to or "2999-12-31").replace("-", "") + "2359"
        if not re.fullmatch(r"\d{12}", lo) or not re.fullmatch(r"\d{12}", hi):
            raise ValueError("dates must be YYYY-MM-DD")
        parts.append(f"submittedDate:[{lo} TO {hi}]")
    if not parts:
        raise ValueError("empty arXiv query")
    return " AND ".join(f"({p})" if " " in p and not p.startswith("submittedDate") else p for p in parts)


class ArxivClient:
    def __init__(self, http: PoliteClient | None = None, store: ArtifactStore | None = None):
        self.http = http or PoliteClient()
        self.store = store

    def metadata(self, ids: list[str], *, snapshot: bool = True) -> tuple[list[ArxivEntry], ArtifactRef | None]:
        """Fetch metadata for up to 100 ids. Returns entries and the snapshotted raw feed."""
        if not ids:
            return [], None
        if len(ids) > 100:
            raise ValueError("at most 100 ids per request")
        bases = [parse_arxiv(i).base for i in ids]
        resp = self.http.get(API, params={"id_list": ",".join(bases), "max_results": len(bases)})
        ref = None
        if snapshot and self.store:
            ref = self.store.put(resp.content, media_type="application/atom+xml", source_uri=resp.url)
        entries = parse_feed(resp.content)
        found = {e.arxiv.base for e in entries}
        missing = [b for b in bases if b not in found]
        if missing:
            raise FetchError(f"arXiv returned no entry for: {', '.join(missing)}")
        return entries, ref

    def search(self, query: str, max_results: int = 10, *, start: int = 0, author: str | None = None,
               category: str | None = None, date_from: str | None = None, date_to: str | None = None,
               sort_by: str = "relevance") -> list[ArxivEntry]:
        """Search with optional filters (``YYYY-MM-DD`` dates). The query text is searched in all fields."""
        resp = self.http.get(API, params={"search_query": build_query(query, author=author, category=category,
                                                                      date_from=date_from, date_to=date_to),
                                          "start": start, "max_results": min(max_results, 2000),
                                          "sortBy": sort_by, "sortOrder": "descending"})
        return parse_feed(resp.content)

    def fetch(self, url: str, default_type: str) -> tuple[bytes, str]:
        """Bytes and media type without storing them (transient parsing for papers whose license forbids keeping
        e-prints; see docs/architecture/v2-scholarly-api-audit.md)."""
        resp = self.http.get(url)
        media = next((t for magic, t in SOURCE_TYPES.items() if resp.content.startswith(magic)), default_type)
        if default_type == "application/pdf" and media != "application/pdf":
            raise FetchError(f"expected a PDF from {url}, got {resp.content_type or 'unknown'}")
        return resp.content, media

    def _download(self, url: str, default_type: str) -> ArtifactRef:
        if not self.store:
            raise RuntimeError("an ArtifactStore is required for downloads")
        known = self.store.find_source(url)
        if known:  # resumable: an interrupted or repeated run never downloads a stored version again
            meta = self.store.db.execute("SELECT * FROM artifacts WHERE sha256=?", (known,)).fetchone()
            return ArtifactRef(sha256=known, size_bytes=meta["size_bytes"], media_type=meta["media_type"],
                               source_uri=url)
        resp = self.http.get(url)
        media = next((t for magic, t in SOURCE_TYPES.items() if resp.content.startswith(magic)), default_type)
        if default_type == "application/pdf" and media != "application/pdf":
            raise FetchError(f"expected a PDF from {url}, got {resp.content_type or 'unknown'}")
        return self.store.put(resp.content, media_type=media, source_uri=url)

    def pdf(self, arxiv_id: str, version: int) -> ArtifactRef:
        base = parse_arxiv(arxiv_id).base
        return self._download(f"https://arxiv.org/pdf/{base}v{version}", "application/pdf")

    def source(self, arxiv_id: str, version: int) -> ArtifactRef:
        """LaTeX e-print. Usually gzip (tar or single file); some papers are PDF-only."""
        base = parse_arxiv(arxiv_id).base
        return self._download(f"https://arxiv.org/e-print/{base}v{version}", "application/x-eprint")


def main(argv: list[str] | None = None) -> None:
    """Live probe (P1.05): metadata, a versioned PDF into the store, hash check, and a resumed second call."""
    import hashlib
    import sys
    import time

    from ris.common.paths import data_dir

    argv = sys.argv[1:] if argv is None else argv
    aid = argv[0] if argv else "1706.03762"
    client = ArxivClient(store=ArtifactStore(data_dir() / "artifacts"))
    (entry,), _ = client.metadata([aid], snapshot=True)
    v = entry.latest_version
    t0 = time.monotonic()
    ref = client.pdf(aid, v)
    first = time.monotonic() - t0
    ok = hashlib.sha256(client.store.get(ref.sha256)).hexdigest() == ref.sha256
    t0 = time.monotonic()
    again = client.pdf(aid, v)
    second = time.monotonic() - t0
    print(f"{aid}v{v} '{entry.title[:60]}' sha256 {ref.sha256[:16]} hash_ok={ok} first={first:.1f}s "
          f"resumed={second:.2f}s same={again.sha256 == ref.sha256}")
    sys.exit(0 if ok and again.sha256 == ref.sha256 and second < 1.0 else 1)


if __name__ == "__main__":
    main()
