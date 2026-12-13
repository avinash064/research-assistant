"""P1.14 canonical paper registry and P1.15 federated search (fake providers, no network; temporary database)."""
from __future__ import annotations

import os
import time
import uuid

import pytest

psycopg = pytest.importorskip("psycopg")

from ris.online import registry  # noqa: E402
from ris.online.providers import BudgetExhausted, Record, norm_arxiv, norm_doi  # noqa: E402
from ris.online.search import federated, results, search_and_record  # noqa: E402
from ris.scimem import db, server  # noqa: E402


@pytest.fixture()
def conn():
    try:
        admin = db.connect(autocommit=True)
    except Exception:  # noqa: BLE001
        pytest.skip("shared-memory PostgreSQL is not running")
    name = f"ris_test_{os.getpid()}_{uuid.uuid4().hex[:6]}"
    admin.execute(f'CREATE DATABASE "{name}"')
    c = db.connect(server.dsn().replace(f"dbname={server.DB_NAME}", f"dbname={name}"))
    db.migrate(c)
    try:
        yield c
    finally:
        c.close()
        admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        admin.close()


def rec(provider, rank=1, title="Sparse Mixture of Experts", **kw):
    return Record(provider=provider, provider_id=kw.pop("pid", f"{provider}-{rank}-{title[:5]}"), title=title, rank=rank,
                  **kw)


class Fake:
    def __init__(self, name, out=None, exc=None, delay=0.0):
        self.name, self.out, self.exc, self.delay = name, out or [], exc, delay

    def search(self, query, **kw):
        time.sleep(self.delay)
        if self.exc:
            raise self.exc
        return self.out


def test_identifier_normalisation():
    assert norm_doi("https://doi.org/10.1000/ABC.1") == "10.1000/abc.1"
    assert norm_doi("not a doi") is None
    assert norm_arxiv("https://arxiv.org/abs/2401.04088v2") == "2401.04088"
    assert registry.canonical_id({"doi": "10.1/x", "arxiv": "2401.04088"}) == "arxiv:2401.04088"


def test_repeated_ingestion_creates_no_duplicates(conn):
    r = rec("openalex", ids={"openalex": "W1", "doi": "10.1/moe"}, abstract="A.", abstract_cc0=True)
    with conn.transaction():
        assert registry.upsert(conn, r)[1] is True
        assert registry.upsert(conn, r)[1] is False
        assert registry.upsert(conn, rec("crossref", ids={"doi": norm_doi("https://doi.org/10.1/MOE")}))[1] is False
    assert conn.execute("SELECT count(*) n FROM papers").fetchone()["n"] == 1


def test_preprint_and_published_version_merge_and_rekey(conn):
    with conn.transaction():
        doi_pid, _ = registry.upsert(conn, rec("crossref", ids={"doi": "10.1/pub"}))
        arx_pid, _ = registry.upsert(conn, rec("arxiv", ids={"arxiv": "2401.00001"}, abstract="Preprint.",
                                                abstract_cc0=True))
        assert (doi_pid, arx_pid) == ("doi:10.1/pub", "arxiv:2401.00001")
        conn.execute("INSERT INTO paper_revisions VALUES (%s,'v1','pdf',%s,false)", (doi_pid, "a" * 64))
        linked, created = registry.upsert(conn, rec("openalex", ids={"openalex": "W9", "doi": "10.1/pub",
                                                                      "arxiv": "2401.00001"}))
    assert linked == "arxiv:2401.00001" and created is False
    assert [r["paper_id"] for r in conn.execute("SELECT paper_id FROM papers")] == ["arxiv:2401.00001"]
    assert conn.execute("SELECT paper_id FROM paper_revisions").fetchone()["paper_id"] == "arxiv:2401.00001"
    assert {r["scheme"] for r in conn.execute("SELECT scheme FROM paper_ids")} == {"doi", "arxiv", "openalex"}


def test_better_identifier_rekeys_an_existing_paper(conn):
    with conn.transaction():
        registry.upsert(conn, rec("crossref", ids={"doi": "10.1/late"}))
        pid, _ = registry.upsert(conn, rec("openalex", ids={"doi": "10.1/late", "arxiv": "2402.00002"}))
    assert pid == "arxiv:2402.00002"
    assert [r["paper_id"] for r in conn.execute("SELECT paper_id FROM papers")] == ["arxiv:2402.00002"]


def test_only_cc0_abstracts_enter_shared_memory(conn):
    with conn.transaction():
        registry.upsert(conn, rec("crossref", ids={"doi": "10.1/c"}, abstract="Publisher abstract."))
        registry.upsert(conn, rec("arxiv", title="Other", ids={"arxiv": "2403.00003"}, abstract="CC0 abstract.",
                                  abstract_cc0=True))
    got = {r["paper_id"]: r["abstract"] for r in conn.execute("SELECT paper_id, abstract FROM papers")}
    assert got == {"doi:10.1/c": None, "arxiv:2403.00003": "CC0 abstract."}


def test_federated_partial_results_and_separate_signals():
    ok = Fake("arxiv", [rec("arxiv", 1, ids={"arxiv": "2401.1"}, abstract="sparse experts routing tokens",
                            abstract_cc0=True),
                        rec("arxiv", 2, title="Protein folding", ids={"arxiv": "2401.2"})])
    other = Fake("openalex", [rec("openalex", 1, ids={"openalex": "W1", "arxiv": "2401.1"}, citations=42)])
    ranked, status, _ = federated("sparse mixture experts routing", limit=10, providers=[
        ok, other, Fake("semantic_scholar", exc=RuntimeError("HTTP 429 for ...")),
        Fake("crossref", exc=BudgetExhausted("budget used")), Fake("huggingface", delay=3)], timeout_s=1.0)
    assert status["arxiv"] == {"status": "ok", "results": 2}
    assert status["semantic_scholar"]["status"] == "throttled"
    assert status["crossref"]["status"] == "skipped"
    assert status["huggingface"]["status"] == "timeout"
    assert len(ranked) == 2                                   # the arXiv and OpenAlex records of one work merged
    top, signals = ranked[0]
    assert {r.provider for r in top.records} == {"arxiv", "openalex"}
    assert signals["popularity"]["citations"] == 42 and signals["quality"] is None
    assert "citations" not in signals["relevance"]


def test_search_is_recorded_privately_with_new_papers_marked(conn, monkeypatch):
    fake = [Fake("arxiv", [rec("arxiv", 1, ids={"arxiv": "2404.00004"}, abstract="x", abstract_cc0=True)])]
    with conn.transaction():
        conn.execute("INSERT INTO users(user_id, display_name, password_hash) VALUES ('alice','A','x'), ('bob','B','x')")
    first = search_and_record(conn, user_id="alice", query="sparse experts", providers=fake)
    second = search_and_record(conn, user_id="bob", query="sparse experts", providers=fake)
    assert (first["new_to_memory"], second["new_to_memory"], first["exhaustive"]) == (1, 0, False)
    assert results(conn, first["search_id"], db.visible_scopes(conn, "alice"))[0]["paper_id"] == "arxiv:2404.00004"
    assert results(conn, first["search_id"], db.visible_scopes(conn, "bob")) == []   # alice's search is private
