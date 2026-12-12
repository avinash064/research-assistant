"""RIS Studio: read-only API over a temporary ledger and discovery store."""
import sqlite3
import warnings

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from ris.api.studio import create_app  # noqa: E402
from ris.memory.ledger import Ledger, LedgerError  # noqa: E402

GRAPH = {"graph_id": "t", "tasks": [
    {"task_id": "P0.01", "phase_id": "P0", "title": "first", "required_evidence": ["test"], "acceptance": ["a"]},
    {"task_id": "P0.02", "phase_id": "P0", "title": "needs sign-off", "required_evidence": ["report", "approval"],
     "depends_on": ["P0.01"]},
]}


@pytest.fixture()
def repo(tmp_path):
    (tmp_path / "docs/adr").mkdir(parents=True)
    (tmp_path / "docs/adr/ADR-0001-x.md").write_text("# ADR-0001: Example\n\n- Status: **Proposed. Needs approval**\n")
    (tmp_path / "docs/adr/ADR-0002-y.md").write_text("# ADR-0002: Other\n\n- Status: Accepted; mentions proposed\n")
    (tmp_path / ".env").write_text("GEMINI_API_KEY=AQ." + "s" * 50 + "\n")
    L = Ledger(tmp_path)
    L.seed(GRAPH)
    L.set_fact("gemini_api", {"key": "AQ." + "s" * 50, "verified": "models.list"}, session_id="system")
    data = tmp_path / "var"
    data.mkdir()
    db = sqlite3.connect(data / "ingest.sqlite")
    db.executescript("""
      CREATE TABLE papers (paper_key TEXT PRIMARY KEY, arxiv_id TEXT, hf_paper_id TEXT, title TEXT NOT NULL,
        first_seen_utc TEXT NOT NULL, updated_utc TEXT NOT NULL);
      CREATE TABLE discovery_records (source TEXT NOT NULL, period TEXT NOT NULL, paper_key TEXT NOT NULL,
        title TEXT NOT NULL, rank INTEGER, upvotes INTEGER, github_repo TEXT, snapshot_sha256 TEXT NOT NULL,
        first_observed_utc TEXT NOT NULL, observed_utc TEXT NOT NULL, PRIMARY KEY (source, period, paper_key));
      INSERT INTO papers VALUES ('arxiv:2005.12872','2005.12872',NULL,'<script>x</script>','t','t');
      INSERT INTO discovery_records VALUES ('hf_daily','2026-12-10','arxiv:2005.12872','<script>x</script>',1,5,
        'javascript:alert(1)','abc','t','t');
    """)
    db.commit()
    db.close()
    return tmp_path


@pytest.fixture()
def client(repo):
    warnings.filterwarnings("ignore", category=DeprecationWarning)
    return TestClient(create_app(repo, repo / "var"))


def test_overview_and_tasks(client):
    o = client.get("/api/overview").json()
    assert o["profile"] == "C" and [p["phase"] for p in o["phases"]][0] == "P0"
    assert [a["id"] for a in o["proposed_adrs"]] == ["adr:ADR-0001-x"]  # "mentions proposed" is not a proposal
    assert {t["task_id"] for t in client.get("/api/tasks").json()} == {"P0.01", "P0.02"}
    assert client.get("/api/tasks/P0.01").json()["acceptance"] == ["a"]
    assert client.get("/api/tasks/NOPE").status_code == 404


def test_secrets_never_leave(client):
    for path in ("/api/providers", "/api/overview", "/api/memory"):
        assert "AQ." + "s" * 50 not in client.get(path).text


def test_no_arbitrary_files(client):
    for path in ("/api/docs/..%2F..%2F.env", "/api/docs/adr:..%2F..%2F.env", "/book/../.env",
                 "/static/../../.env", "/files/blueprint.pdf"):
        r = client.get(path)
        assert r.status_code == 404 and "GEMINI_API_KEY" not in r.text


def test_docs_whitelist(client):
    ids = [d["id"] for d in client.get("/api/docs").json()["docs"]]
    assert ids == ["adr:ADR-0001-x", "adr:ADR-0002-y"]
    assert client.get("/api/docs/adr:ADR-0001-x").json()["title"] == "ADR-0001: Example"


def test_discovery_is_data_not_markup(client):
    src = client.get("/api/discovery/sources").json()
    assert src[0]["records"] == 1
    rec = client.get("/api/discovery/records", params={"db": 0}).json()[0]
    assert rec["title"] == "<script>x</script>"  # returned as JSON data; the client escapes it
    assert client.get("/api/discovery/records", params={"db": 9}).status_code == 404


def test_read_only(client, repo):
    for method in ("post", "put", "delete", "patch"):
        assert getattr(client, method)("/api/tasks").status_code == 405
    L = Ledger.open_readonly(repo)
    with pytest.raises(sqlite3.OperationalError):
        L.conn.execute("UPDATE tasks SET state='PASSED'")
    assert L.task("P0.02")["state"] != "PASSED"


def test_open_readonly_requires_existing_ledger(tmp_path):
    with pytest.raises(LedgerError):
        Ledger.open_readonly(tmp_path)
    assert not (tmp_path / ".agent").exists()
