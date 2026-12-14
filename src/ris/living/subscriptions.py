"""Clock input to the existing controller. Only explicitly subscribed draft IDs are eligible."""

from datetime import date
import json
import re

from ris.common.paths import repo_root
from ris.living.discovery import feed, preferences, snapshot
from ris.living.updates import digest


def period(today, cadence):
    if cadence == "daily":
        return today.isoformat()
    if cadence == "weekly":
        return today.strftime("%G-W%V")
    if cadence == "monthly":
        return today.strftime("%Y-%m")
    return None


def enqueue(data, controller, today=None, profile=None):
    """Queue at most one update per subscribed book and period. ``profile`` is the subscribing user's preferences
    (RIS Online passes them per user, already limited to books that user can see); without it the single-user
    preferences file under ``data`` is read."""
    today = today or date.today()
    profile = profile if profile is not None else preferences(data)
    if not profile.subscriptions:
        return []
    corpus = json.loads((repo_root() / "docs/qualification/corpus-v1.json").read_text())
    excluded = {p["paper_key"] for p in corpus["held_out"] + corpus["development"]}
    items = feed(snapshot(data), profile, today=today)
    submitted = []
    for job in sorted(set(profile.subscriptions)):
        if not re.fullmatch(r"J-[0-9a-f]{16}", job):
            continue
        folder = data / "editions" / job
        if not (folder / "manifest.json").exists() or not (folder / "plan.json").exists():
            continue
        plan = json.loads((folder / "plan.json").read_text())
        key = period(today, plan["selection"]["frequency"])
        if not key:
            continue
        marker = data / "private" / "subscriptions" / f"{job}-{key}"
        if marker.exists():
            continue
        original = json.loads((folder / "manifest.json").read_text())
        for row in items:
            paper = row["paper_key"]
            aid = paper.removeprefix("arxiv:")
            if (
                not re.fullmatch(r"\d{4}\.\d{4,5}", aid)
                or paper in excluded
                or aid in plan.get("supplementary", {})
                or row["observed_utc"] <= original["created"]
                or not re.search(r"\bDETR\b|object detection", row["title"], re.I)
            ):
                continue
            payload = dict(base=job, base_digest=digest(original), arxiv_id=aid)
            jid = controller.submit(
                "living_patch",
                payload,
                idempotency_key=f"subscription:{job}:{aid}",
                max_attempts=2,
            )
            if controller.job(jid)["state"] in ("FAILED", "SUCCEEDED", "CANCELLED"):
                continue
            from ris.common.io import atomic_write_text

            atomic_write_text(marker, jid)
            submitted.append(jid)
            break
    return submitted
