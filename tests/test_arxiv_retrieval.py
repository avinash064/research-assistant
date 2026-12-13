"""P1.05 arXiv retrieval: rate-limited, versioned, hashed, resumable; filtered search (mock transport, no network)."""
from __future__ import annotations

import hashlib

import httpx
import pytest

from ris.artifacts.store import ArtifactStore
from ris.sources.arxiv import ArxivClient, build_query
from ris.sources.http import PoliteClient

FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
 <entry><id>http://arxiv.org/abs/2401.04088v2</id><updated>2024-02-01T00:00:00Z</updated>
  <published>2024-01-08T00:00:00Z</published><title>Mixtral of  Experts</title>
  <summary>A sparse mixture of experts language model.</summary>
  <author><name>A. Q. Jiang</name></author><arxiv:primary_category term="cs.LG"/>
  <category term="cs.LG"/><category term="cs.CL"/></entry>
</feed>"""
PDF = b"%PDF-1.5 fake paper bytes"


class Fake:
    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.clock = 0.0
        self.slept: list[float] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host == "export.arxiv.org":
            return httpx.Response(200, content=FEED, headers={"content-type": "application/atom+xml"})
        return httpx.Response(200, content=PDF, headers={"content-type": "application/pdf"})

    def sleep(self, s: float) -> None:
        self.slept.append(s)


@pytest.fixture
def client(tmp_path):
    fake = Fake()
    http = PoliteClient(transport=httpx.MockTransport(fake.handler), sleep=fake.sleep)
    return ArxivClient(http=http, store=ArtifactStore(tmp_path / "store")), fake


def test_versioned_hashed_and_resumable_pdf(client):
    arxiv, fake = client
    ref = arxiv.pdf("2401.04088", 2)
    assert str(fake.requests[0].url) == "https://arxiv.org/pdf/2401.04088v2"   # the exact version, not latest
    assert ref.sha256 == hashlib.sha256(PDF).hexdigest()                        # hashed, content-addressed
    again = arxiv.pdf("2401.04088", 2)
    assert again.sha256 == ref.sha256 and len(fake.requests) == 1               # resumable: no second download
    arxiv.pdf("2401.04088", 1)
    assert str(fake.requests[-1].url).endswith("v1") and len(fake.requests) == 2


def test_requests_to_arxiv_are_spaced_three_seconds(client):
    arxiv, fake = client
    arxiv.search("mixture of experts")
    arxiv.search("mixture of experts")
    assert fake.slept and min(fake.slept) > 2.9  # the second call waited for the per-host interval


def test_search_parses_entries_and_sends_filters(client):
    arxiv, fake = client
    entries = arxiv.search("mixture of experts", max_results=5, author="Jiang", category="cs.LG",
                           date_from="2024-01-01", date_to="2024-12-31")
    assert entries[0].title == "Mixtral of Experts" and entries[0].latest_version == 2
    q = fake.requests[0].url.params["search_query"]
    assert "cat:cs.LG" in q and 'au:Jiang' in q and "submittedDate:[202401010000 TO 202412312359]" in q


def test_transient_fetch_stores_nothing(client, tmp_path):
    arxiv, _ = client
    data, media = arxiv.fetch("https://arxiv.org/pdf/2401.04088v2", "application/pdf")
    assert data == PDF and media == "application/pdf"
    assert arxiv.store.find_source("https://arxiv.org/pdf/2401.04088v2") is None


def test_query_builder_rejects_injection_and_empty_queries():
    assert build_query("vision transformer") == "(all:vision AND all:transformer)"
    assert build_query("mixture of experts for routing") == "(all:mixture AND all:experts AND all:routing)"
    assert "ANDNOT" not in build_query("graph ANDNOT neural")
    with pytest.raises(ValueError):
        build_query("x", category="cs.LG) OR (all:spam")
    with pytest.raises(ValueError):
        build_query("x", date_from="yesterday")
    with pytest.raises(ValueError):
        build_query("  ")
