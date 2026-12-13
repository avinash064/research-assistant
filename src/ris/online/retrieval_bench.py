"""Known-item retrieval benchmark for P4.15 (synthetic; not human relevance).

Run: python -m ris.online.retrieval_bench

For every retained section in shared memory with enough text, a sentence from inside the section (not its first) is
the query and that section is the single correct answer. Recall@1, recall@5 and MRR are measured for full-text only,
vector only and RRF-fused retrieval. This shows whether fusion helps on this corpus; it does **not** measure relevance
as a researcher would judge it, which needs the human gold set (P0.18, P2.06). Writes
docs/qualification/v2-retrieval-known-item.{json,md}.
"""
from __future__ import annotations

import json
import random
import sys

from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.common.paths import repo_root
from ris.online import retrieval
from ris.online.representation import sentences
from ris.scimem import db


def run(conn, n_max: int = 120, seed: int = 0) -> dict:
    rows = conn.execute("""SELECT section_id, body FROM sections WHERE retained AND scope='global'
                           AND length(body) > 800 AND embedding IS NOT NULL ORDER BY section_id""").fetchall()
    rng = random.Random(seed)
    queries = []
    for r in rows:
        sents = [s for _, _, s in sentences(r["body"])][1:]
        if sents:
            queries.append((r["section_id"], rng.choice(sents)))
    queries = queries[:n_max]
    stats = {m: {"r1": 0, "r5": 0, "rr": 0.0} for m in ("lexical", "vector", "fused")}
    for sid, q in queries:
        res = retrieval.hybrid(conn, q, ["global"], k=50)
        ranks = {"fused": next((i + 1 for i, p in enumerate(res) if p["section_id"] == sid), None)}
        hit = next((p for p in res if p["section_id"] == sid), None)
        ranks["lexical"] = hit and hit["lexical_rank"]
        ranks["vector"] = hit and hit["vector_rank"]
        for m, rk in ranks.items():
            if rk:
                stats[m]["r1"] += rk == 1
                stats[m]["r5"] += rk <= 5
                stats[m]["rr"] += 1.0 / rk
    n = len(queries) or 1
    metrics = {m: {"recall@1": round(s["r1"] / n, 3), "recall@5": round(s["r5"] / n, 3), "mrr": round(s["rr"] / n, 3)}
               for m, s in stats.items()}
    return {"schema": "ris.retrieval-known-item/1", "generated_utc": utc_now(), "queries": len(queries),
            "sections": len(rows), "papers": conn.execute(
                "SELECT count(DISTINCT paper_id) n FROM sections WHERE retained AND scope='global'").fetchone()["n"],
            "embedding_model": retrieval.MODEL_ID, "metrics": metrics,
            "caveat": "Known-item queries drawn from the target section itself: an upper bound on lexical matching, "
                      "not human relevance."}


def main() -> None:
    conn = db.connect(autocommit=True)
    rep = run(conn)
    out = repo_root() / "docs" / "qualification" / "v2-retrieval-known-item"
    atomic_write_json(out.with_suffix(".json"), rep)
    md = ["# Known-item retrieval benchmark (P4.15, synthetic)\n", f"Generated {rep['generated_utc']}. "
          f"{rep['queries']} queries over {rep['sections']} retained sections of {rep['papers']} papers. "
          f"{rep['caveat']}\n", "| Method | Recall@1 | Recall@5 | MRR |", "|---|---|---|---|"]
    md += [f"| {m} | {v['recall@1']} | {v['recall@5']} | {v['mrr']} |" for m, v in rep["metrics"].items()]
    atomic_write_text(out.with_suffix(".md"), "\n".join(md) + "\n")
    print(json.dumps(rep["metrics"]), "queries:", rep["queries"])
    sys.exit(0 if rep["queries"] >= 30 else 1)


if __name__ == "__main__":
    main()
