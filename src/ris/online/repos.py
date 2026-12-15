"""Repository discovery for a paper (P3.01, first slice): where its code is, without running or cloning anything.

Sources, most trusted first, each recorded with how it was found:

* ``linked_in_paper``: a GitHub link the paper presents as its code or release ("Our code is available at ...").
* ``cited_in_paper``: any other GitHub link in the paper: a tool, model or dataset it uses. Shown, never called the
  paper's code, and it does not stop the search below.
* ``listed_on_hugging_face``: the repository Hugging Face Papers lists for the arXiv ID (set by authors or the
  community).
* ``search_candidate``: only when neither of the above names a repository, a GitHub repository whose README cites
  the arXiv ID, by stars, skipping reading lists ("awesome-...", paper digests). Often a reimplementation, so it is
  never called official.

For each repository: the default branch's commit at the time of discovery (pinned), license, stars, archived flag and
description, from GitHub's public API (two requests). Nothing is cloned, installed or executed.

GitHub allows 10 unauthenticated searches a minute and 60 other requests an hour; with GITHUB_TOKEN in the
environment (the user's choice) the limits are higher. Results are cached per paper for a week; a run that hit a
limit is cached for an hour and says which source it could not complete.
"""
from __future__ import annotations

import json
import os
import re
import time

import httpx

from ris.common.io import atomic_write_json
from ris.common.paths import data_dir

API = "https://api.github.com"
HF = "https://huggingface.co/api/papers"
SEARCH_LIMIT = 2          # search candidates kept per paper
FRESH_S, RETRY_S = 7 * 86400, 3600
REPO = re.compile(r"https?://(?:www\.)?github\.com/([\w.-]+)/([\w.-]+)")
READING_LIST = re.compile(r"awesome|reading|paper[-_ ]?(list|weekly|digest|notes)|papers|survey|resources|collection", re.I)


class RateLimited(Exception):
    pass


def _client() -> httpx.Client:
    h = {"User-Agent": "ris-research-assistant", "Accept": "application/vnd.github+json"}
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return httpx.Client(timeout=20.0, headers=h, follow_redirects=True)


def _get(http: httpx.Client, url: str, **params):
    r = http.get(url, params=params or None)
    if r.status_code in (403, 429) and ("rate limit" in r.text.lower() or r.headers.get("x-ratelimit-remaining") == "0"):
        raise RateLimited(url)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def normalise(url: str) -> str | None:
    m = REPO.match(url or "")
    if not m:
        return None
    owner, name = m.group(1), re.sub(r"\.git$", "", m.group(2)).rstrip(".")
    return f"{owner}/{name}" if owner.lower() not in ("orgs", "sponsors", "topics", "features") else None


def _describe(http: httpx.Client, full: str) -> dict | None:
    meta = _get(http, f"{API}/repos/{full}")
    if not meta:
        return None
    head = _get(http, f"{API}/repos/{meta['full_name']}/commits/{meta['default_branch']}") or {}
    return {"repository": meta["full_name"], "url": meta["html_url"], "description": meta.get("description"),
            "default_branch": meta["default_branch"], "commit": head.get("sha"),
            "commit_date": ((head.get("commit") or {}).get("committer") or {}).get("date"),
            "license": (meta.get("license") or {}).get("spdx_id"), "stars": meta.get("stargazers_count"),
            "archived": meta.get("archived")}


def _cache(arxiv_id: str):
    return data_dir() / "online" / "repos" / f"{arxiv_id.replace('/', '_')}.json"


def discover(arxiv_id: str, linked: list | None = None, *, http: httpx.Client | None = None,
             max_age_s: float | None = None) -> dict:
    """{repositories: [...], searched: {source: status}, checked_utc} for one arXiv paper."""
    path = _cache(arxiv_id)
    if path.is_file():
        cached = json.loads(path.read_text())
        age = time.time() - cached.get("checked", 0)
        if age < (max_age_s if max_age_s is not None else (RETRY_S if cached.get("partial") else FRESH_S)):
            return cached
    http = http or _client()
    found: list[tuple[str, str]] = []          # (owner/name, source)
    searched: dict[str, str] = {}
    for u in linked or []:  # a URL, or {url, role} from the parser (role official | cited)
        url, role = (u, "official") if isinstance(u, str) else (u.get("url"), u.get("role", "official"))
        full = normalise(url)
        if full and full.lower() not in {f.lower() for f, _ in found}:
            found.append((full, "linked_in_paper" if role == "official" else "cited_in_paper"))
    own = sum(1 for _, s in found if s == "linked_in_paper")
    searched["paper"] = f"{own} link(s) to its own code, {len(found) - own} to tools it uses"
    try:
        r = http.get(f"{HF}/{arxiv_id}", headers={"Accept": "application/json"})
        repo = r.json().get("githubRepo") if r.status_code == 200 else None
        full = normalise(repo or "")
        if full and full.lower() not in {f.lower() for f, _ in found}:
            found.append((full, "listed_on_hugging_face"))
        searched["hugging_face_papers"] = "listed" if full else ("no record" if r.status_code == 404 else "none listed")
    except (httpx.HTTPError, ValueError):
        searched["hugging_face_papers"] = "unreachable"
    partial = False
    if any(s in ("linked_in_paper", "listed_on_hugging_face") for _, s in found):
        searched["github_search"] = "not needed: the paper or Hugging Face names the code"
    else:
        try:
            res = _get(http, f"{API}/search/repositories", q=f'"{arxiv_id}" in:readme', sort="stars", per_page=20) or {}
            n = 0
            for it in res.get("items", []):
                if n >= SEARCH_LIMIT:
                    break
                if READING_LIST.search(it["full_name"] + " " + (it.get("description") or "")):
                    continue
                found.append((it["full_name"], "search_candidate"))
                n += 1
            searched["github_search"] = f"{res.get('total_count', 0)} README(s) cite arXiv:{arxiv_id}; {n} kept"
        except RateLimited:
            searched["github_search"], partial = "not completed: GitHub rate limit", True
        except httpx.HTTPError:
            searched["github_search"], partial = "unreachable", True
    repos = []
    for full, source in found:
        try:
            d = _describe(http, full)
        except RateLimited:
            d, partial = {"repository": full, "url": f"https://github.com/{full}", "commit": None,
                          "note": "details not fetched: GitHub rate limit"}, True
        except httpx.HTTPError:
            d = {"repository": full, "url": f"https://github.com/{full}", "commit": None, "note": "unreachable"}
        if d:
            repos.append({**d, "source": source, "status": {"linked_in_paper": "official", "cited_in_paper": "cited",
                                                            "listed_on_hugging_face": "listed"}.get(source, "candidate")})
    order = {"official": 0, "listed": 1, "candidate": 2, "cited": 3}
    repos.sort(key=lambda r: order.get(r["status"], 9))
    out = {"arxiv_id": arxiv_id, "repositories": repos, "searched": searched, "partial": partial,
           "checked": time.time(), "checked_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, out)
    return out


LABEL = {"linked_in_paper": "the authors' code, linked in the paper",
         "cited_in_paper": "cited in the paper as a tool or resource it uses, not its own code",
         "listed_on_hugging_face": "listed on Hugging Face Papers",
         "search_candidate": "found by GitHub search: its README cites the paper; not confirmed as the authors' code"}


if __name__ == "__main__":
    import sys

    print(json.dumps(discover(sys.argv[1], sys.argv[2:], max_age_s=0), indent=1))
