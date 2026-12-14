"""PB13: paper subscriptions. New arXiv revisions of followed papers become bounded analysis jobs.

No new scheduler: the workspace's existing 30-minute subscription pass (``ris.living.workspace.poll_subscriptions``,
started by ``ris up``) calls ``check``, and work goes through the existing durable controller via
``AnalysisService.request`` (single-flight, leases, retries). A paper is followed when its id is in a user's
``followed`` preferences. Each pass queues at most ``limit`` papers. The new revision's blog compares itself with
the earlier one (PB11): unchanged sections are kept, the rest regenerated, and a change to results, ablations,
limitations or mathematics sets ``review_required``. Earlier versions are never overwritten.
"""
from __future__ import annotations

import re

SYSTEM_USER = "ris-updates"
PAPER = re.compile(r"^arxiv:\d{4}\.\d{4,5}$")


def followed(conn) -> dict[str, list[str]]:
    """Paper id -> the users following it (enabled accounts only)."""
    out: dict[str, list[str]] = {}
    for r in conn.execute("""SELECT p.user_id, jsonb_array_elements_text(p.profile->'followed') AS paper
                             FROM user_preferences p JOIN users u USING (user_id) WHERE NOT u.disabled"""):
        if PAPER.match(r["paper"]):
            out.setdefault(r["paper"], []).append(r["user_id"])
    return out


def analysed_revision(conn, paper_id: str) -> int | None:
    row = conn.execute("""SELECT max((regexp_replace(content->>'revision', '\\D', '', 'g'))::int) AS v FROM artifacts
                          WHERE kind='blog.v3' AND paper_id=%s AND invalidated_utc IS NULL""", (paper_id,)).fetchone()
    return row["v"] if row else None


def check(conn, svc, *, latest=None, limit: int = 5) -> list[dict]:
    """One pass. ``latest`` maps arXiv ids to their newest version (tests pass it; otherwise arXiv is asked once for
    all followed papers). Returns what was queued."""
    papers = followed(conn)
    if not papers:
        return []
    if latest is None:
        from ris.sources.arxiv import ArxivClient

        entries, _ = ArxivClient().metadata([p.split(":", 1)[1] for p in papers], snapshot=False)
        latest = {e.arxiv.base: e.latest_version for e in entries}
    if conn.execute("SELECT 1 FROM users WHERE user_id=%s", (SYSTEM_USER,)).fetchone() is None:
        with conn.transaction():  # a system account that cannot log in (no password hash matches '!')
            conn.execute("INSERT INTO users(user_id, display_name, password_hash) VALUES (%s, %s, '!') "
                         "ON CONFLICT DO NOTHING", (SYSTEM_USER, "RIS revision updates"))
    queued = []
    for pid, users in sorted(papers.items()):
        have, newest = analysed_revision(conn, pid), latest.get(pid.split(":", 1)[1])
        if newest is None or (have is not None and newest <= have):
            continue
        r = svc.request(conn, SYSTEM_USER, pid, "blog.v3", plan="c", revision=f"v{newest}")
        queued.append({"paper_id": pid, "from": f"v{have}" if have else None, "to": f"v{newest}", "followers": users,
                       "cache": r["cache"], "job_id": r.get("job_id")})
        if len(queued) >= limit:
            break
    return queued  # the system account has no role, so revision updates never use paid inference
