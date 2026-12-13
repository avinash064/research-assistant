"""Paper Summary Engine (P5.11) and technical paper blog (P5.12), Plan C: built from the shared representation.

No model is called: every sentence shown is the paper's own, quoted with its section, and labelled
``author_reported``. Headings and ordering are RIS's structure (``ris_structure``). Nothing here is ``verified``:
Plan C checks provenance, not scientific truth. Token usage is therefore zero, and it is recorded as zero, not
omitted. A Plan A variant (a model writing from the representation, never the whole paper) can be added behind the
same contract and cache key.
"""
from __future__ import annotations

PIPELINE = "ris.online.analysis@1(plan-c)"


def _quotes(items: list[dict], n: int) -> list[dict]:
    return [{"text": i["text"], "section": i.get("section"), "locator": i.get("locator"), "status": i["status"]}
            for i in items[:n]]


def summary(rep: dict, paper: dict, *, depth: str = "quick") -> dict:
    n = 1 if depth == "quick" else 3
    link = f"https://arxiv.org/abs/{rep['paper_id'].split(':', 1)[1]}" if rep["paper_id"].startswith("arxiv:") else None
    out = {
        "schema": "ris.paper-summary/1", "depth": depth, "title": rep["title"], "paper_id": rep["paper_id"],
        "revision": rep["revision"], "link": link, "generator": "plan-c-extractive",
        "notice": "Extracted from the paper by RIS without a language model. Quotations are the authors' claims, "
                  "not verified results.",
        "research_problem": _quotes(rep["problem"], n),
        "key_idea": _quotes(rep["contributions"], 1),
        "contributions": _quotes(rep["contributions"][1:], 2 if depth == "quick" else 5),
        "methodology": _quotes(rep["methods"], n),
        "reported_results": _quotes(rep["results"], 2 if depth == "quick" else 6),
        "limitations": _quotes(rep["limitations"], n),
        "authors": paper.get("authors", [])[:8], "published": str(paper.get("published") or ""),
    }
    out["unknown"] = [k for k in ("research_problem", "key_idea", "methodology", "reported_results", "limitations")
                      if not out[k]]
    return out


def blog(rep: dict, paper: dict, *, figures: list[dict], related: list[dict], license_info: dict) -> dict:
    """A technical blog as ordered blocks. ``figures`` are original figure records (images only when the license
    permits); ``related`` are papers from shared memory."""
    link = f"https://arxiv.org/abs/{rep['paper_id'].split(':', 1)[1]}" if rep["paper_id"].startswith("arxiv:") else None
    blocks = [
        {"heading": "Research motivation", "kind": "author_reported", "quotes": _quotes(rep["problem"], 3)},
        {"heading": "Key idea and contributions", "kind": "author_reported", "quotes": _quotes(rep["contributions"], 5)},
        {"heading": "Proposed methodology", "kind": "author_reported", "quotes": _quotes(rep["methods"], 6)},
        {"heading": "Mathematical formulation", "kind": "author_reported",
         "equations": [{"latex": e["latex"], "locator": e.get("locator")} for e in rep["equations"][:6]],
         "note": "Equations as written in the authors' LaTeX source." if rep["equations"] else
                 "No equations could be read (PDF-only source or none in the text)."},
        {"heading": "Original figures", "kind": "author_reported", "figures": figures,
         "note": ("Original figures shown under the paper's license (" + (license_info.get("name") or "") + ")."
                  if license_info.get("publication_allowed") else
                  "The paper's license does not allow RIS to redistribute its figures: captions and page links only.")},
        {"heading": "Reconstructed architecture and computational graph", "kind": "ris_structure",
         "note": "No exported model graph exists for this paper yet. Exporting requires its official code to run in "
                 "the qualified sandbox after approval; the blog does not wait for it."},
        {"heading": "Implementation", "kind": "author_reported", "links": rep["implementation"],
         "note": "Repositories linked in the paper's text; not inspected or run."},
        {"heading": "Experimental findings", "kind": "author_reported", "quotes": _quotes(rep["results"], 6)},
        {"heading": "Limitations", "kind": "author_reported", "quotes": _quotes(rep["limitations"], 4)},
        {"heading": "Related research in shared memory", "kind": "ris_structure", "papers": related[:6]},
        {"heading": "References", "kind": "ris_structure",
         "links": [{"label": "Paper", "url": link}] + [{"label": "Code (linked in the paper)", "url": u["url"]}
                                                      for u in rep["implementation"][:3]]},
    ]
    return {"schema": "ris.technical-blog/1", "title": rep["title"], "paper_id": rep["paper_id"],
            "revision": rep["revision"], "generator": "plan-c-structured",
            "notice": "Built by RIS from the paper's own sentences, figures and equations without a language model. "
                      "Author-reported statements are not independently verified.",
            "blocks": blocks, "authors": paper.get("authors", [])[:8], "published": str(paper.get("published") or ""),
            "empty_blocks": [b["heading"] for b in blocks if not any(b.get(k) for k in ("quotes", "equations", "figures",
                                                                                     "links", "papers"))]}
