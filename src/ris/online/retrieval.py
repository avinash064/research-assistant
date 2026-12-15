"""Hybrid lexical + vector retrieval over shared memory (P4.15).

* Embeddings: ``sentence-transformers/all-MiniLM-L6-v2`` (Apache-2.0, 384 dimensions) run locally with the
  transformers and torch already in the environment (mean pooling, L2 normalised). The model's Hub commit is recorded
  with every vector batch. No text leaves the machine (Plan C).
* Lexical: PostgreSQL full-text search (``websearch_to_tsquery``, ``ts_rank_cd``).
* Fusion: Reciprocal Rank Fusion (k = 60) of the two rankings.
* Every query filters on the caller's visible scopes, so private sections never surface for other users.
"""
from __future__ import annotations

import threading

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
RRF_K = 60
_lock = threading.Lock()
_model: dict = {}


def _load():
    with _lock:
        if not _model:
            import torch
            from huggingface_hub import snapshot_download
            from transformers import AutoModel, AutoTokenizer

            path = snapshot_download(MODEL_ID, local_files_only=True, allow_patterns=["*.json", "*.txt", "model.safetensors"])
            _model.update(tok=AutoTokenizer.from_pretrained(path), net=AutoModel.from_pretrained(path).eval(),
                          revision=path.rstrip("/").rsplit("/", 1)[-1], torch=torch)
    return _model


def embed(texts: list[str], batch: int = 32) -> tuple[list[list[float]], str]:
    m = _load()
    torch = m["torch"]
    out: list[list[float]] = []
    for i in range(0, len(texts), batch):
        enc = m["tok"](texts[i:i + batch], padding=True, truncation=True, max_length=256, return_tensors="pt")
        with torch.no_grad():
            h = m["net"](**enc).last_hidden_state
        mask = enc["attention_mask"].unsqueeze(-1).float()
        v = (h * mask).sum(1) / mask.sum(1).clamp(min=1e-9)
        out += torch.nn.functional.normalize(v, dim=1).tolist()
    return out, m["revision"]


def _vec(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def index_paper(conn, paper_id: str, sections: list[tuple[str, str]] | None = None) -> dict:
    """Embed a paper (title + abstract) and, when given, its sections as (section_id, text) while the text is in
    memory (sections of non-retained papers keep only the vector). Call inside a transaction."""
    p = conn.execute("SELECT title, abstract FROM papers WHERE paper_id=%s", (paper_id,)).fetchone()
    texts = [f"{p['title']}. {p['abstract'] or ''}"] + [t[:2000] for _, t in sections or []]
    vecs, rev = embed(texts)
    conn.execute("UPDATE papers SET embedding=%s::vector WHERE paper_id=%s", (_vec(vecs[0]), paper_id))
    for (sid, _), v in zip(sections or [], vecs[1:]):
        conn.execute("UPDATE sections SET embedding=%s::vector WHERE section_id=%s", (_vec(v), sid))
    return {"model": MODEL_ID, "revision": rev, "vectors": len(vecs)}


def hybrid(conn, query: str, scopes: list[str], *, k: int = 8, papers=None) -> list[dict]:
    """Rank only authorized evidence in the selected collection. Lexical search works offline."""
    lex = conn.execute("""SELECT section_id, ts_rank_cd(tsv, websearch_to_tsquery('english', %s)) AS r FROM sections
                          WHERE scope = ANY(%s) AND tsv @@ websearch_to_tsquery('english', %s)
                          AND (%s::text[] IS NULL OR paper_id=ANY(%s)) ORDER BY r DESC LIMIT 50""",
                       (query, scopes, query, papers, papers)).fetchall()
    try:
        (qv,), _ = embed([query])
    except (ImportError, OSError, RuntimeError):
        vec = []
    else:
        vec = conn.execute("""SELECT section_id, 1 - (embedding <=> %s::vector) AS sim FROM sections
                              WHERE scope = ANY(%s) AND embedding IS NOT NULL
                              AND (%s::text[] IS NULL OR paper_id=ANY(%s))
                              ORDER BY embedding <=> %s::vector LIMIT 50""",
                           (_vec(qv), scopes, papers, papers, _vec(qv))).fetchall()
    fused: dict[str, dict] = {}
    for name, rows in (("lexical", lex), ("vector", vec)):
        for rank, r in enumerate(rows, 1):
            f = fused.setdefault(r["section_id"], {"score": 0.0})
            f["score"] += 1.0 / (RRF_K + rank)
            f[f"{name}_rank"] = rank
    top = sorted(fused.items(), key=lambda kv: -kv[1]["score"])[:k]
    out = []
    for sid, sc in top:
        row = conn.execute("""SELECT s.section_id, s.paper_id, s.revision, s.title AS section, s.kind, s.locator,
                                     CASE WHEN s.retained THEN left(s.body, 600) ELSE s.excerpt END AS passage,
                                     s.retained, p.title AS paper_title
                              FROM sections s JOIN papers p USING (paper_id) WHERE s.section_id=%s AND s.scope = ANY(%s)""",
                           (sid, scopes)).fetchone()
        if row:
            out.append({**dict(row), "score": round(sc["score"], 6), "lexical_rank": sc.get("lexical_rank"),
                        "vector_rank": sc.get("vector_rank")})
    return out


def related(conn, paper_id: str, scopes: list[str], *, k: int = 5) -> list[dict]:
    """Papers in shared memory nearest to this one by embedding (title and abstract)."""
    rows = conn.execute("""SELECT q.paper_id, q.title, q.published, 1 - (q.embedding <=> p.embedding) AS similarity
                           FROM papers p JOIN papers q ON q.paper_id <> p.paper_id AND q.embedding IS NOT NULL
                           WHERE p.paper_id=%s AND p.embedding IS NOT NULL
                             AND (q.abstract_scope = ANY(%s) OR q.abstract_scope = 'global')
                           ORDER BY q.embedding <=> p.embedding LIMIT %s""", (paper_id, scopes, k)).fetchall()
    return [{**dict(r), "published": str(r["published"] or ""), "similarity": round(r["similarity"], 4)} for r in rows]


def embed_papers(conn, paper_ids: list[str]) -> int:
    """Embed title + abstract for papers that have no vector yet (called after a search). Returns papers embedded."""
    rows = conn.execute("SELECT paper_id, title, abstract FROM papers WHERE paper_id = ANY(%s) AND embedding IS NULL",
                        (paper_ids,)).fetchall()
    if not rows:
        return 0
    vecs, _ = embed([f"{r['title']}. {r['abstract'] or ''}" for r in rows])
    with conn.transaction():
        for r, v in zip(rows, vecs):
            conn.execute("UPDATE papers SET embedding=%s::vector WHERE paper_id=%s", (_vec(v), r["paper_id"]))
    return len(rows)


def papers_hybrid(conn, query: str, *, k: int = 8, scopes=None) -> list[dict]:
    """Papers in shared memory by title/abstract: full text and vector fused by RRF (paper metadata is global)."""
    scopes = scopes or ["global"]
    visible = """(abstract_scope IS NULL OR abstract_scope=ANY(%s)) AND
                 (EXISTS (SELECT FROM provider_records r WHERE r.paper_id=papers.paper_id AND r.scope=ANY(%s))
                  OR EXISTS (SELECT FROM artifacts a WHERE a.paper_id=papers.paper_id AND a.scope=ANY(%s)
                             AND a.invalidated_utc IS NULL))"""
    lex = conn.execute(f"""SELECT paper_id FROM papers WHERE {visible} AND tsv @@ websearch_to_tsquery('english', %s)
                          ORDER BY ts_rank_cd(tsv, websearch_to_tsquery('english', %s)) DESC LIMIT 50""",
                       (scopes, scopes, scopes, query, query)).fetchall()
    try:
        (qv,), _ = embed([query])
    except (ImportError, OSError, RuntimeError):
        vec = []
    else:
        vec = conn.execute(f"""SELECT paper_id FROM papers WHERE {visible} AND embedding IS NOT NULL
                              ORDER BY embedding <=> %s::vector LIMIT 50""",
                           (scopes, scopes, scopes, _vec(qv))).fetchall()
    score: dict[str, float] = {}
    for rows in (lex, vec):
        for rank, r in enumerate(rows, 1):
            score[r["paper_id"]] = score.get(r["paper_id"], 0.0) + 1.0 / (RRF_K + rank)
    top = sorted(score, key=lambda p: -score[p])[:k]
    out = []
    for pid in top:
        r = conn.execute("SELECT paper_id, title, published FROM papers WHERE paper_id=%s", (pid,)).fetchone()
        out.append({**dict(r), "published": str(r["published"] or ""), "score": round(score[pid], 6)})
    return out
