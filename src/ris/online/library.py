"""Shared Paper Blog library. Run with --user USER to queue the illustrated corpus on a running RIS worker."""
import argparse
import json
import re

from ris.online import registry
from ris.online.jobs import AnalysisService
from ris.online.providers import Record
from ris.scimem import db


def originals(data):
    """The local edition is pinned to the same paper revision as its figure manifest."""
    for path in sorted((data / "blog/posts").glob("*.json")):
        if not re.fullmatch(r"\d{4}\.\d{4,5}", path.stem):
            continue
        try:
            p = json.loads(path.read_text())["paper"]
            if not isinstance(p.get("version"), int) or p.get("arxiv_id") != path.stem:
                continue
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if (data / "figures" / path.name).is_file():
            yield p


def posts(conn, scopes):
    """Read live artifacts directly so publishing and invalidation need no index maintenance."""
    return conn.execute("""
        SELECT * FROM (
            SELECT DISTINCT ON (a.paper_id) a.paper_id, a.artifact_id, p.title, a.kind, a.created_utc,
                   a.cache_identity->>'revision' AS revision
            FROM artifacts a JOIN papers p USING (paper_id)
            WHERE a.scope = ANY(%s) AND a.invalidated_utc IS NULL AND a.kind IN ('blog', 'blog.v3')
            ORDER BY a.paper_id, (a.kind='blog.v3') DESC,
                     substring(a.cache_identity->>'revision' from '^v([0-9]{1,9})$')::int DESC NULLS LAST,
                     (a.cache_identity->>'provider'='gemini') DESC NULLS LAST, a.created_utc DESC, a.artifact_id
        ) current_posts ORDER BY created_utc DESC, paper_id
    """, (scopes,)).fetchall()


def illustrated(data, paper_id=None):
    """Local Studio only. Keep original captions and pages together, including lettered appendix figures."""
    out = {}
    for p in originals(data):
        aid = p["arxiv_id"]
        pid = f"arxiv:{aid}"
        if paper_id and pid != paper_id:
            continue
        try:
            doc = json.loads((data / "figures" / f"{aid}.json").read_text())
            if not isinstance(doc, dict) or not isinstance(doc.get("records"), list):
                continue
        except (OSError, ValueError):
            continue
        figures = []
        for record in doc["records"]:
            if not isinstance(record, dict) or not isinstance(record.get("display"), dict):
                continue
            sha = str(record["display"].get("sha256", ""))
            if record.get("paper_version") != p["version"] or not re.fullmatch("[a-f0-9]{64}", sha):
                continue
            figures.append({k: record.get(k) for k in ("caption", "attribution", "printed_number", "page", "category")}
                           | {"image": sha})
        cover = next((f for f in figures if f["category"] == "architecture"), None)
        info = {"aid": aid, "revision": f"v{p['version']}", "count": len(figures),
                "cover": (cover or (figures[0] if figures else {})).get("image")}
        if paper_id:
            info["figures"] = figures
        out[pid] = info
    return out


def upgrade(conn, service, user):
    if not conn.execute("SELECT 1 FROM users WHERE user_id=%s AND NOT disabled", (user,)).fetchone():
        raise ValueError("Use an active RIS account")
    for p in originals(service.data):
        aid = p["arxiv_id"]
        pid = f"arxiv:{aid}"
        if not conn.execute("SELECT 1 FROM papers WHERE paper_id=%s", (pid,)).fetchone():
            rec = Record("arxiv", aid, p["title"], 1, ids={"arxiv": aid}, published=p["published"],
                         authors=[p["first_author"]] if p.get("first_author") else [], url=p["abs_url"])
            with conn.transaction():
                pid, _ = registry.upsert(conn, rec)
        result = service.request(conn, user, pid, "blog.v3", plan="c", revision=f"v{int(p['version'])}")
        yield pid, result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user", required=True)
    with db.connect(autocommit=True) as c:
        for paper, job in upgrade(c, AnalysisService(), parser.parse_args().user):
            print(paper, job, flush=True)
