"""Federated online scientific search (P1.15).

1. Providers run concurrently, each with its own timeout. A provider that fails, throttles (HTTP 429) or is out of
   budget is reported with that status and the others' results are returned: partial results, never silence.
2. Records are merged into works by shared identifiers (arXiv, DOI, OpenAlex, Semantic Scholar), then by
   normalised title and year.
3. Ranking keeps three signals apart:
   * **relevance**: Reciprocal Rank Fusion (k = 60) over each provider's own ranking and a local BM25 score of
     title and abstract against the query;
   * **popularity**: citation counts and Hugging Face upvotes as reported, never mixed into relevance;
   * **quality**: not assessed (``null``). Nothing in a search result measures scientific quality.
4. Every merged work is registered in shared memory (``ris.online.registry``) and the search is recorded with
   which papers were new to shared memory. Results never claim to be exhaustive.
"""
from __future__ import annotations

import math
import re
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field

from ris.online.providers import BudgetExhausted, Record, default_providers
from ris.online.registry import title_key, upsert

RRF_K = 60
STOP = set("a an and are as at be by for from in is it of on or the to with via using towards toward".split())


@dataclass
class Work:
    records: list[Record] = field(default_factory=list)

    @property
    def ids(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for r in self.records:
            for k, v in r.ids.items():
                out.setdefault(k, v)
        return out

    def best(self, attr: str):
        order = ("arxiv", "openalex", "huggingface", "semantic_scholar", "crossref")
        for r in sorted(self.records, key=lambda r: order.index(r.provider) if r.provider in order else 9):
            v = getattr(r, attr)
            if v:
                return v
        return None


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if t not in STOP and len(t) > 1]


def bm25(query: str, docs: list[str], k1: float = 1.2, b: float = 0.75) -> list[float]:
    q = tokens(query)
    toks = [tokens(d) for d in docs]
    n = len(toks) or 1
    avg = sum(map(len, toks)) / n or 1.0
    df = Counter(t for d in toks for t in set(d))
    scores = []
    for d in toks:
        tf = Counter(d)
        s = 0.0
        for t in q:
            if tf[t]:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        scores.append(s)
    return scores


def merge(records: list[Record]) -> list[Work]:
    works: list[Work] = []
    by_id: dict[tuple[str, str], Work] = {}
    by_title: dict[tuple[str, str], Work] = {}
    for r in records:
        keys = [(k, v) for k, v in r.ids.items() if v]
        tkey = (title_key(r.title), (r.published or "")[:4])
        hits = {id(by_id[k]): by_id[k] for k in keys if k in by_id}
        if not hits and tkey[0] and tkey in by_title:
            hits = {id(by_title[tkey]): by_title[tkey]}
        if hits:
            target = next(iter(hits.values()))
            for other in list(hits.values())[1:]:  # this record links two works: fold them together
                target.records += other.records
                works.remove(other)
                for k, v in list(by_id.items()):
                    if v is other:
                        by_id[k] = target
        else:
            target = Work()
            works.append(target)
        target.records.append(r)
        for k in keys:
            by_id[k] = target
        if tkey[0]:
            by_title[tkey] = target
    return works


def rank(query: str, works: list[Work]) -> list[tuple[Work, dict]]:
    docs = [f"{w.best('title') or ''} {w.best('abstract') or ''}" for w in works]
    lex = bm25(query, docs)
    lex_rank = {i: r + 1 for r, i in enumerate(sorted(range(len(works)), key=lambda i: -lex[i]))}
    out = []
    for i, w in enumerate(works):
        provider_rrf = sum(1.0 / (RRF_K + r.rank) for r in w.records)
        fused = provider_rrf + 1.0 / (RRF_K + lex_rank[i])
        cites = [r.citations for r in w.records if r.citations is not None]
        ups = [r.upvotes for r in w.records if r.upvotes is not None]
        out.append((w, {
            "relevance": {"score": round(fused, 6), "provider_rrf": round(provider_rrf, 6), "bm25": round(lex[i], 4),
                          "bm25_rank": lex_rank[i], "providers": sorted({r.provider for r in w.records})},
            "popularity": {"citations": max(cites) if cites else None, "hf_upvotes": max(ups) if ups else None},
            "quality": None,
        }))
    return sorted(out, key=lambda x: -x[1]["relevance"]["score"])


def federated(query: str, *, limit: int = 20, date_from: str | None = None, date_to: str | None = None,
              author: str | None = None, providers: list | None = None, timeout_s: float = 40.0):
    providers = providers if providers is not None else default_providers()
    status: dict[str, dict] = {}
    records: list[Record] = []
    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=len(providers) or 1) as pool:
        futs = {pool.submit(p.search, query, limit=limit, date_from=date_from, date_to=date_to, author=author): p
                for p in providers}
        done, pending = wait(futs, timeout=timeout_s)
        for f in done:
            p = futs[f]
            try:
                got = f.result()
                records += got
                status[p.name] = {"status": "ok", "results": len(got)}
            except BudgetExhausted as exc:
                status[p.name] = {"status": "skipped", "reason": str(exc)[:200]}
            except Exception as exc:  # noqa: BLE001 - one provider never sinks the search
                msg = str(exc)
                status[p.name] = {"status": "throttled" if "429" in msg else "error", "reason": msg[:200]}
        for f in pending:
            status[futs[f].name] = {"status": "timeout", "reason": f"no answer within {timeout_s:.0f} s"}
    works = merge([r for r in records if r.title and r.ids])
    return rank(query, works)[:limit], status, round(time.monotonic() - t0, 1)


def search_and_record(conn, *, user_id: str, query: str, scope: str | None = None, **kw) -> dict:
    """Run a federated search, register every work in shared memory and record the search for the user."""
    ranked, status, seconds = federated(query, **kw)
    scope = scope or f"user:{user_id}"
    sid = f"S-{uuid.uuid4().hex[:16]}"
    hits = []
    with conn.transaction():
        for w, signals in ranked:
            paper_id, created = None, False
            pairs = {(k, v) for r in w.records for k, v in r.ids.items() if v}  # the whole work's identifiers
            for rec in w.records:
                pid, new = upsert(conn, rec, scope=scope, extra_ids=pairs)
                paper_id, created = pid, created or new
            hits.append((paper_id, signals, created))
        conn.execute("INSERT INTO searches(search_id, user_id, scope, query, filters, providers, result_count) "
                     "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                     (sid, user_id, scope, query, _json({k: v for k, v in kw.items() if k != "providers"}),
                      _json(status), len(hits)))
        seen = set()
        for i, (pid, signals, created) in enumerate(hits):
            if pid in seen:
                continue
            seen.add(pid)
            conn.execute("INSERT INTO search_hits VALUES (%s,%s,%s,%s,%s)", (sid, i + 1, pid, _json(signals), created))
    return {"search_id": sid, "query": query, "providers": status, "seconds": seconds, "results": len(seen),
            "new_to_memory": sum(1 for _, _, c in hits if c), "exhaustive": False}


def _json(x) -> str:
    import json

    return json.dumps(x, default=str)


def results(conn, search_id: str, scopes: list[str]) -> list[dict]:
    rows = conn.execute(
        """SELECT h.rank, h.signals, h.new_to_memory, p.paper_id, p.title, p.published, p.venue, p.authors,
                  p.abstract, p.links, p.license_url
           FROM search_hits h JOIN searches s USING (search_id) JOIN papers p USING (paper_id)
           WHERE h.search_id = %s AND s.scope = ANY(%s) ORDER BY h.rank""", (search_id, scopes)).fetchall()
    return [dict(r) for r in rows]



def main(argv: list[str] | None = None) -> None:
    """Live probe (P1.15): python -m ris.online.search "<query>" [--from YYYY-MM-DD] [--user probe]."""
    import sys

    from ris.scimem import db

    argv = sys.argv[1:] if argv is None else argv
    date_from = argv[argv.index("--from") + 1] if "--from" in argv else None
    user = argv[argv.index("--user") + 1] if "--user" in argv else "probe"
    query = next(a for a in argv if not a.startswith("--") and a not in (date_from, user))
    conn = db.connect()
    db.migrate(conn)
    r = search_and_record(conn, user_id=user, query=query, limit=10, date_from=date_from)
    for name, st in sorted(r["providers"].items()):
        print(f"  {name:17} {st['status']:9} {st.get('results', st.get('reason', ''))!s:.90}")
    for h in results(conn, r["search_id"], db.visible_scopes(conn, user))[:10]:
        print(f"  {h['rank']:2} {h['paper_id'][:30]:30} new={h['new_to_memory']!s:5} "
              f"via {','.join(h['signals']['relevance']['providers'])[:30]:30} {h['title'][:60]}")
    ok = sum(1 for s in r["providers"].values() if s["status"] == "ok")
    print(f"{r['results']} works from {ok}/{len(r['providers'])} providers in {r['seconds']} s; "
          f"{r['new_to_memory']} new to shared memory; exhaustive: {r['exhaustive']}")
    sys.exit(0 if ok >= 2 and r["results"] > 0 else 1)


if __name__ == "__main__":
    main()
