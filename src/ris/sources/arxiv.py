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

    def search(self, query: str, max_results: int = 10) -> list[ArxivEntry]:
        resp = self.http.get(API, params={"search_query": query, "max_results": max_results})
        return parse_feed(resp.content)

    def _download(self, url: str, default_type: str) -> ArtifactRef:
        if not self.store:
            raise RuntimeError("an ArtifactStore is required for downloads")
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
