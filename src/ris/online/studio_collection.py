"""Project the signed-in user's current paper evidence into the local Studio. No graph is inferred here."""
import re


def collection(conn, scopes):
    # V3 contains selected figures, sometimes repeated across sections. Its companion V2
    # artifact holds the full gallery. Never attach an older gallery to a newer revision.
    rows = conn.execute("""
        SELECT DISTINCT ON (a.paper_id, a.kind) a.paper_id, p.title, a.kind, a.artifact_id,
               a.cache_identity->>'revision' AS revision, a.created_utc, a.content->'blocks' AS blocks
          FROM artifacts a JOIN papers p USING (paper_id)
         WHERE a.scope = ANY(%s) AND a.invalidated_utc IS NULL AND a.kind IN ('blog', 'blog.v3')
         ORDER BY a.paper_id, a.kind,
                  substring(a.cache_identity->>'revision' from '^v([0-9]{1,9})$')::int DESC NULLS LAST,
                  (a.cache_identity->>'provider'='gemini') DESC NULLS LAST, a.created_utc DESC, a.artifact_id
    """, (scopes,))
    grouped = {}
    for row in rows:
        grouped.setdefault(row["paper_id"], {})[row["kind"]] = row

    papers = []
    for pid, versions in grouped.items():
        main = versions.get("blog.v3") or versions["blog"]
        rev = main["revision"]
        gallery = versions.get("blog")
        if not gallery or gallery["revision"] != rev:
            gallery = main
        figures = _figures(gallery, rev) or _figures(main, rev)
        method = next((q["text"] for b in main["blocks"] or []
                       if b.get("id") == "method" or b.get("heading") == "Proposed methodology"
                       for q in b.get("author") or b.get("quotes") or [] if q.get("text")), None)
        papers.append({**{k: main[k] for k in ("paper_id", "title", "kind", "created_utc", "revision")},
                       "arxiv_id": pid.removeprefix("arxiv:") if pid.startswith("arxiv:") else None,
                       "figures": figures, "method": method,
                       "versions": [main["artifact_id"], gallery["artifact_id"]]})
    return sorted(papers, key=lambda p: p["created_utc"], reverse=True)


def _figures(row, rev):
    records, seen = [], set()
    for block in row["blocks"] or []:
        for f in block.get("figures") or []:
            image = f.get("image")
            if not re.fullmatch("[a-f0-9]{64}", image or ""):
                image = None
            key = (f.get("number") or f.get("order"), image, f.get("caption"))
            if (row["kind"] == "blog.v3" and key in seen) or not (image or f.get("caption")):
                continue
            seen.add(key)
            records.append({"printed_number": f.get("number"), "category": f.get("category") or f.get("kind"),
                            "caption": f.get("caption"), "attribution": f.get("attribution"), "page": f.get("page"),
                            "paper_version": rev[1:] if re.fullmatch(r"v\d+", rev or "") else None,
                            "display": {"sha256": image} if image else None})
    return records
