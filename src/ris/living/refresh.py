"""Refresh public discovery windows with the existing listing handler and job controller."""
import threading
import time
from datetime import date
from pathlib import Path

from ris.artifacts.store import ArtifactStore
from ris.discovery.hf import HFPapersClient
from ris.discovery.ingest import DiscoveryStore, make_hf_listing_handler
from ris.sources.http import PoliteClient
from ris.workflow.jobs import Controller

_lock = threading.Lock()


def refresh_listing(data: Path, cadence: str, today: date) -> dict:
    period = today.isoformat() if cadence == "daily" else today.strftime("%G-W%V")
    # Identical requests from different users share one public fetch for five minutes.
    key = f"workspace:{cadence}:{period}:{int(time.time()) // 300}"
    with _lock:
        ctl = Controller(data / "workflow.sqlite")
        store = ArtifactStore(data / "artifacts")
        listings = DiscoveryStore(data / "ingest.sqlite")
        try:
            client = HFPapersClient(PoliteClient(max_retries=1, timeout_s=12, min_interval_s={"huggingface.co": 0.5}))
            ctl.register("workspace_listing", make_hf_listing_handler(client, store, listings))
            job = ctl.submit("workspace_listing", {"kind": cadence, "period": period}, idempotency_key=key,
                             breaker_key="huggingface.co", max_attempts=1, deadline_s=300)
            ctl.run_until_idle(["workspace_listing"])
            result = ctl.job(job)
            return {"period": period, "state": result["state"], "records": (result["result"] or {}).get("records", 0)}
        finally:
            ctl.db.close()
            listings.db.close()
            store.close()
