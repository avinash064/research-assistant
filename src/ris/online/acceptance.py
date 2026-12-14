"""Milestone 1 acceptance for RIS Online (P7.20), run against a live server over HTTP.

Run: python -m ris.online.acceptance ["<topic>"]

Three independent users (user_a, user_b, user_c; fresh random passwords each run, held only in memory) sign in to a
RIS Online server started on a free loopback port. Steps and measurements:

1. A searches a topic that is not in the frozen detector corpus; real online providers answer.
2. A picks a paper new to shared memory (the first arXiv hit with a permitting license, so original figures can be
   shown; otherwise the first arXiv hit) and requests the technical blog. RIS parses it locally and stores the
   evidence centrally.
3. B requests the same blog: it must be an exact cache hit with no new job and no generation call.
4. Twenty concurrent identical requests (A, B and C mixed) for a second unseen paper must create exactly one job.
5. C asks shared memory (hybrid full-text + vector) and must get passages from the paper A analysed, then searches
   for literature related to that paper (by default its title) and must discover papers new to shared memory.
6. A request without a token is refused.
Every number comes from the database or the API at run time. Results go to docs/qualification/v2-milestone1.{json,md}.
"""
from __future__ import annotations

import json
import secrets
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.common.paths import repo_root
from ris.online import auth
from ris.scimem import db

CORPUS = {"2005.12872", "2010.04159", "2203.03605", "2304.08069", "2511.09554"}


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _start_server(port: int):
    import uvicorn

    from ris.online.app import create_app

    server = uvicorn.Server(uvicorn.Config(create_app(), host="127.0.0.1", port=port, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            return server
        time.sleep(0.1)
    raise RuntimeError("server did not start")


def _user(conn, uid: str) -> str:
    pw = secrets.token_urlsafe(18)
    with conn.transaction():
        conn.execute("""INSERT INTO users(user_id, display_name, password_hash) VALUES (%s,%s,%s)
                        ON CONFLICT (user_id) DO UPDATE SET password_hash=EXCLUDED.password_hash, disabled=false""",
                     (uid, uid.replace("_", " ").title(), auth.hash_password(pw)))
    return pw


def _client(base: str, uid: str, pw: str) -> httpx.Client:
    c = httpx.Client(base_url=base, timeout=120)
    r = c.post("/api/login", json={"user": uid, "password": pw})
    r.raise_for_status()
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


def _wait(client: httpx.Client, job_id: str, limit_s: float = 900) -> dict:
    t0 = time.monotonic()
    while time.monotonic() - t0 < limit_s:
        j = client.get(f"/api/jobs/{job_id}").json()
        if j["state"] in ("SUCCEEDED", "FAILED", "DEADLINE_EXCEEDED", "CANCELLED"):
            return j
        time.sleep(1.5)
    raise TimeoutError(job_id)


def run(topic: str, related_topic: str | None = None) -> dict:
    from ris.figures.engine import license_for
    from ris.artifacts.store import ArtifactStore
    from ris.common.paths import data_dir

    conn = db.connect(autocommit=True)
    db.migrate(db.connect())
    pws = {u: _user(conn, u) for u in ("user_a", "user_b", "user_c")}
    port = _free_port()
    server = _start_server(port)
    base = f"http://127.0.0.1:{port}"
    A, B, C = (_client(base, u, pws[u]) for u in ("user_a", "user_b", "user_c"))
    steps: dict[str, dict] = {}
    try:
        steps["unauthenticated_refused"] = {"status": httpx.get(f"{base}/api/me").status_code}
        # 1. search an unseen topic
        s1 = A.post("/api/search", json={"query": topic, "limit": 15}, headers={"X-RIS-Request": "1"}).json()
        steps["search"] = {"query": topic, "providers": {k: v["status"] for k, v in s1["providers"].items()},
                           "results": s1["results"], "new_to_memory": s1["new_to_memory"]}
        hits = [h for h in s1["hits"] if h["paper_id"].startswith("arxiv:") and h["paper_id"][6:] not in CORPUS
                and not h["knowledge"]["available"]]
        if len(hits) < 2:  # each run analyses fresh papers, so a topic is used up after a few runs
            raise SystemExit(f"topic exhausted: fewer than two arXiv results for {topic!r} are still unanalysed in "
                             "shared memory; run the acceptance with a topic it has not seen")
        store = ArtifactStore(data_dir() / "artifacts")
        pick = next((h for h in hits[:6] if license_for(h["paper_id"][6:], store).publication_allowed), hits[0])
        second = next(h for h in hits if h["paper_id"] != pick["paper_id"])
        # 2. A requests the technical blog
        before = conn.execute("SELECT count(*) n FROM artifact_access WHERE hit").fetchone()["n"]
        r = A.post(f"/api/papers/{pick['paper_id']}/analyze", json={"kind": "blog"}).json()
        job = _wait(A, r["job_id"]) if r.get("job_id") else None
        r2 = A.post(f"/api/papers/{pick['paper_id']}/analyze", json={"kind": "blog"}).json()
        blog = A.get(f"/api/artifacts/{r2['artifact_id']}").json()
        figs = next(b for b in blog["content"]["blocks"] if b["heading"] == "Original figures")["figures"]
        steps["analysis_by_a"] = {"paper_id": pick["paper_id"], "title": pick["title"], "first_request": r["cache"],
                                  "job_state": job and job["state"], "job_seconds": job and (job["result"] or {}).get("seconds"),
                                  "sections": job and (job["result"] or {}).get("sections"),
                                  "text_retained": job and (job["result"] or {}).get("retained"),
                                  "license": job and (job["result"] or {}).get("license"),
                                  "original_figures": len(figs), "figures_with_images": sum(1 for f in figs if f.get("image")),
                                  "generation_calls": blog["generation"].get("generation_calls"),
                                  "input_tokens": blog["generation"].get("input_tokens"),
                                  "output_tokens": blog["generation"].get("output_tokens")}
        # 3. B gets the same artifact without generation
        jobs_before = conn.execute("SELECT count(DISTINCT job_id) n FROM job_requests").fetchone()["n"]
        rb = B.post(f"/api/papers/{pick['paper_id']}/analyze", json={"kind": "blog"}).json()
        jobs_after = conn.execute("SELECT count(DISTINCT job_id) n FROM job_requests").fetchone()["n"]
        steps["reuse_by_b"] = {"cache": rb["cache"], "same_artifact": rb.get("artifact_id") == r2["artifact_id"],
                               "new_jobs": jobs_after - jobs_before, "generation_calls": rb.get("generation_calls")}
        # 4. twenty concurrent identical requests -> one job
        clients = [A, B, C] * 7
        with ThreadPoolExecutor(max_workers=20) as pool:
            outs = list(pool.map(lambda cl: cl.post(f"/api/papers/{second['paper_id']}/analyze",
                                                    json={"kind": "summary.quick"}).json(), clients[:20]))
        job_ids = {o.get("job_id") for o in outs if o.get("job_id")}
        steps["single_flight"] = {"paper_id": second["paper_id"], "requests": len(outs), "distinct_jobs": len(job_ids),
                                  "cache_hits": sum(1 for o in outs if o.get("cache") == "hit")}
        if job_ids:
            j2 = _wait(C, next(iter(job_ids)))
            steps["single_flight"]["job_state"] = j2["state"]
            steps["single_flight"]["requesters"] = j2["requesters"]
        # 5. C: shared memory first, then discover new literature
        q = C.get("/api/retrieve", params={"q": topic}).json()
        from_a = [p for p in q["passages"] if p["paper_id"] == pick["paper_id"]]
        # C follows up on the paper A just analysed (picked fresh each run): a fixed query would find nothing new
        # on a re-run, by definition, and random query words would only game the check.
        related_topic = related_topic or pick["title"]
        s3 = C.post("/api/search", json={"query": related_topic, "limit": 15}).json()
        steps["retrieval_by_c"] = {"passages": len(q["passages"]), "passages_from_a_paper": len(from_a),
                                   "papers_in_memory_matched": len(q["papers"]), "related_search": related_topic,
                                   "new_papers_discovered": s3["new_to_memory"],
                                   "providers": {k: v["status"] for k, v in s3["providers"].items()}}
        after = conn.execute("SELECT count(*) n FROM artifact_access WHERE hit").fetchone()["n"]
        steps["measurements"] = {"cache_hits_during_run": after - before,
                                 "generation_calls_total": 0 if all(s.get("generation_calls", 0) == 0 for s in
                                                                    (steps["analysis_by_a"], steps["reuse_by_b"])) else None,
                                 "tokens": {"input": steps["analysis_by_a"]["input_tokens"],
                                            "output": steps["analysis_by_a"]["output_tokens"]},
                                 "papers_in_shared_memory": conn.execute("SELECT count(*) n FROM papers").fetchone()["n"]}
    finally:
        server.should_exit = True
    checks = {
        "1 unseen topic answered by real providers": sum(v == "ok" for v in steps["search"]["providers"].values()) >= 2,
        "2 paper parsed locally, blog generated and stored": steps["analysis_by_a"]["job_state"] == "SUCCEEDED",
        "3 B reused the artifact: cache hit, no new job, no generation": steps["reuse_by_b"]["cache"] == "hit"
            and steps["reuse_by_b"]["new_jobs"] == 0 and steps["reuse_by_b"]["generation_calls"] == 0,
        "4 twenty concurrent identical requests -> one job": steps["single_flight"]["distinct_jobs"] == 1,
        "5a C retrieved passages of A's paper from shared memory": steps["retrieval_by_c"]["passages_from_a_paper"] > 0,
        "5b C discovered papers new to shared memory": steps["retrieval_by_c"]["new_papers_discovered"] > 0,
        "6 a request without a token is refused": steps["unauthenticated_refused"]["status"] == 401,
    }
    return {"schema": "ris.v2-milestone1/1", "generated_utc": utc_now(), "steps": steps, "checks": checks,
            "passed": all(checks.values())}


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    topic = argv[0] if argv else "parameter-efficient fine-tuning with low-rank adaptation"
    related = argv[1] if len(argv) > 1 else None
    rep = run(topic, related)
    out = repo_root() / "docs" / "qualification" / "v2-milestone1"
    atomic_write_json(out.with_suffix(".json"), rep)
    s = rep["steps"]
    md = ["# RIS V2 milestone 1 acceptance\n",
          f"Generated {rep['generated_utc']} by `python -m ris.online.acceptance` against a live RIS Online server "
          "(three authenticated users over HTTP on loopback). Every number below was measured in this run.\n",
          "| Check | Result |", "|---|---|", *[f"| {k} | {'pass' if v else 'FAIL'} |" for k, v in rep["checks"].items()],
          "\n## Measurements\n", "```json", json.dumps(s, indent=1, default=str), "```"]
    atomic_write_text(out.with_suffix(".md"), "\n".join(md) + "\n")
    for k, v in rep["checks"].items():
        print(("PASS " if v else "FAIL ") + k)
    print(json.dumps(s["measurements"]))
    sys.exit(0 if rep["passed"] else 1)


if __name__ == "__main__":
    main()
