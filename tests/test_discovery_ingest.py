import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from ris.artifacts.store import ArtifactStore
from ris.discovery.hf import HFPapersClient
from ris.discovery.ingest import DiscoveryStore, make_hf_listing_handler
from ris.sources.http import PoliteClient
from ris.workflow.jobs import Controller, JobState


def fake_listing(n_items: int, bad_ids=()):
    items = []
    for i in range(n_items):
        pid = bad_ids[i] if i < len(bad_ids) else f"2612.{10000 + i:05d}"
        items.append({"paper": {"id": pid, "title": f"Paper {i}", "upvotes": 1000 - i, "authors": [],
                                "summary": "s", "publishedAt": "2026-12-10T00:00:00Z"},
                      "publishedAt": "2026-12-10T00:00:00Z", "title": f"Paper {i}"})
    return items


class FakeHF:
    def __init__(self, items, fail_on_page=None):
        self.items, self.fail_on_page, self.requests = items, fail_on_page, []

    def __call__(self, request: httpx.Request):
        q = parse_qs(urlparse(str(request.url)).query)
        page, limit = int(q["p"][0]), int(q["limit"][0])
        self.requests.append(page)
        if self.fail_on_page is not None and page == self.fail_on_page:
            self.fail_on_page = None
            raise SystemExit("simulated crash mid-listing")
        return httpx.Response(200, json=self.items[page * limit:(page + 1) * limit])


@pytest.fixture
def stack(tmp_path):
    def build(fake):
        client = HFPapersClient(PoliteClient(transport=httpx.MockTransport(fake), max_retries=0))
        store, dstore = ArtifactStore(tmp_path / "cas"), DiscoveryStore(tmp_path / "ingest.sqlite")
        ctl = Controller(tmp_path / "wf.sqlite", lease_s=1)
        ctl.register("hf_listing", make_hf_listing_handler(client, store, dstore))
        return ctl, store, dstore
    return build


def test_listing_ingested_with_snapshots_and_no_duplicates(stack):
    fake = FakeHF(fake_listing(137))
    ctl, store, dstore = stack(fake)
    jid = ctl.submit("hf_listing", {"kind": "daily", "period": "2026-12-10"})
    ctl.run_until_idle()
    job = ctl.job(jid)
    assert job["state"] == JobState.SUCCEEDED and job["result"]["records"] == 137 and job["result"]["pages"] == 2
    recs = dstore.records("hf_daily", "2026-12-10")
    assert len(recs) == 137 and recs[0]["rank"] == 1 and recs[-1]["rank"] == 137
    assert all(store.has(r["snapshot_sha256"]) for r in recs)
    # Re-ingesting the same period (new job id via a different idempotency key) adds zero logical records.
    ctl.submit("hf_listing", {"kind": "daily", "period": "2026-12-10"}, idempotency_key="rerun-1")
    ctl.run_until_idle()
    assert len(dstore.records()) == 137 and dstore.duplicate_logical_records() == 0


def test_unresolvable_ids_are_rejected_explicitly(stack):
    ctl, _, dstore = stack(FakeHF(fake_listing(5, bad_ids=["not-an-id"])))
    jid = ctl.submit("hf_listing", {"kind": "weekly", "period": "2026-W49"})
    ctl.run_until_idle()
    assert ctl.job(jid)["result"] == {"source": "hf_weekly", "period": "2026-W49", "pages": 1, "records": 4, "rejected": 1}
    assert dstore.db.execute("SELECT raw_id FROM rejected_items").fetchone()[0] == "not-an-id"


def test_crash_mid_listing_resumes_from_next_page(stack, tmp_path):
    import time

    fake = FakeHF(fake_listing(250), fail_on_page=2)
    ctl, _, dstore = stack(fake)
    jid = ctl.submit("hf_listing", {"kind": "monthly", "period": "2026-11"})
    with pytest.raises(SystemExit):
        ctl.run_once()
    assert ctl.job(jid)["checkpoint"]["next_page"] == 2
    time.sleep(1.1)  # lease_s=1 expires
    ctl.run_until_idle()
    assert ctl.job(jid)["state"] == JobState.SUCCEEDED
    assert fake.requests == [0, 1, 2, 2]          # pages 0-1 were not re-fetched after recovery
    assert len(dstore.records()) == 250 and dstore.duplicate_logical_records() == 0


def test_rerun_records_its_own_snapshot_observations(stack):
    ctl, _, dstore = stack(FakeHF(fake_listing(30)))
    a = ctl.submit("hf_listing", {"kind": "daily", "period": "2026-12-10"})
    b = ctl.submit("hf_listing", {"kind": "daily", "period": "2026-12-10"}, idempotency_key="rerun")
    ctl.run_until_idle()
    rows = dstore.db.execute("SELECT job_id, sha256 FROM listing_snapshots ORDER BY job_id").fetchall()
    assert {r["job_id"] for r in rows} == {a, b}          # each job's observation is kept
    assert len({r["sha256"] for r in rows}) == 1          # identical bytes -> one CAS blob
