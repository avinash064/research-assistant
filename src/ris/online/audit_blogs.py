"""PB01: measure the existing paper blogs and summaries, which stay unchanged as the baseline. Read-only.

Run: python -m ris.online.audit_blogs        # writes docs/qualification/blog-audit-v1.{json,md}

Compares the V1 Gemini posts (var/blog/posts, five detector papers) with the V2 Plan C summaries and blogs in shared
memory (any paper) on the same terms. Every measure is automatic and is named for what it counts; none is a judgement
of scientific correctness, which needs the human-reviewed set (P0.18, P2.06).
"""
from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.common.paths import data_dir, repo_root

WORD = re.compile(r"[A-Za-z][A-Za-z'-]*")
NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?%?")
# a result stated with its setting names a dataset, benchmark, split or task, or says "on <Something>"
CONDITION = re.compile(r"\b(on|over|across|using|with)\s+(the\s+)?[A-Z][\w-]+|\b(dataset|benchmark|split|test set|"
                       r"validation|COCO|ImageNet|GLUE|MMLU|CIFAR|val\b)", re.I)
ANALOGY = re.compile(r"\b(think of|imagine|like a|as if|analog\w*|metaphor)\b", re.I)


def syllables(word: str) -> int:
    w = word.lower()
    groups = re.findall(r"[aeiouy]+", w)
    n = len(groups) - (1 if w.endswith("e") and len(groups) > 1 else 0)
    return max(1, n)


def flesch(text: str) -> float | None:
    sents = [s for s in re.split(r"(?<=[.!?])\s+", text) if WORD.search(s)]
    words = WORD.findall(text)
    if not sents or not words:
        return None
    return round(206.835 - 1.015 * len(words) / len(sents) - 84.6 * sum(map(syllables, words)) / len(words), 1)


def ngram_overlap(text: str, source: str, n: int = 8) -> float | None:
    """Share of the text's word 8-grams that occur verbatim in the source: how much is copied rather than written."""
    tw, sw = [w.lower() for w in WORD.findall(text)], [w.lower() for w in WORD.findall(source)]
    grams = {tuple(tw[i:i + n]) for i in range(len(tw) - n + 1)}
    if not grams or not sw:
        return None
    src = {tuple(sw[i:i + n]) for i in range(len(sw) - n + 1)}
    return round(len(grams & src) / len(grams), 3)


def _pdf_text(sha: str) -> str:
    import pypdfium2 as pdfium

    from ris.artifacts.store import ArtifactStore

    data = ArtifactStore(data_dir() / "artifacts").get(sha)
    with pdfium.PdfDocument(data) as doc:
        return "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))


def audit_v1(posts_dir: Path) -> list[dict]:
    rows = []
    for f in sorted(posts_dir.glob("*.json")):
        d = json.loads(f.read_text())
        post = d["post"]
        body = " ".join(s["body"] for s in post["sections"])
        text = " ".join([post["headline"], post["dek"], *post["tldr"], body, *post.get("limitations", []),
                         *(g["meaning"] for g in post.get("glossary", []))])
        try:
            source = _pdf_text(d["paper"]["pdf_sha256"])
        except Exception:  # noqa: BLE001 - the PDF may not be in this data folder
            source = ""
        sents = [s for s in re.split(r"(?<=[.!?])\s+", body) if WORD.search(s)]
        result_sents = [s for s in sents if NUM.search(s)]
        nums = d["checks"]["numbers"]
        rows.append({
            "paper": d["paper"]["arxiv_id"], "title": d["paper"]["title"], "generator": "V1 Gemini post",
            "words": len(WORD.findall(text)), "sections": len(post["sections"]),
            "equations": len(re.findall(r"\$[^$]+\$|\\\(|\\\[", text)), "figures": 0,
            "located_statements": sum(1 for k in post["key_numbers"] if k.get("page")),
            "statements": len(sents) + len(post["tldr"]),
            "numbers_checked": nums["key_numbers_kept"] + nums["prose_numbers_checked"],
            "numbers_unmatched": len(nums.get("prose_unmatched") or {}) + len(nums.get("key_numbers_removed") or []),
            "copied_8gram_share": ngram_overlap(text, source) if source else None,
            "repeated_sentences": len(sents) - len({s.lower() for s in sents}),
            "results_without_setting": sum(1 for s in result_sents if not CONDITION.search(s)),
            "results_stated": len(result_sents),
            "analogies": len(ANALOGY.findall(body)),
            "flesch": flesch(body),
            "tokens": sum(c["input_tokens"] + c["output_tokens"] for c in d["generation"]["calls"]),
        })
    return rows


def _quotes(blocks: list[dict]) -> list[str]:
    return [q["text"] for b in blocks for q in b.get("quotes", [])]


def audit_v2(conn) -> list[dict]:
    rows = []
    for r in conn.execute("""SELECT a.paper_id, p.title, a.content, a.generation,
                                    (SELECT content FROM artifacts s WHERE s.paper_id=a.paper_id AND s.kind='summary.extended'
                                     AND s.invalidated_utc IS NULL LIMIT 1) ext
                             FROM artifacts a JOIN papers p USING (paper_id)
                             WHERE a.kind='blog' AND a.invalidated_utc IS NULL ORDER BY a.paper_id"""):
        blocks = r["content"]["blocks"]
        quotes = _quotes(blocks)
        text = " ".join(quotes)
        ext = r["ext"] or {}
        ext_q = [q["text"] for k in ("research_problem", "key_idea", "contributions", "methodology", "reported_results",
                                     "limitations") for q in ext.get(k, [])]
        figs = next((b["figures"] for b in blocks if b["heading"] == "Original figures"), [])
        eqs = next((b.get("equations", []) for b in blocks if b["heading"] == "Mathematical formulation"), [])
        results = next((b["quotes"] for b in blocks if b["heading"] == "Experimental findings"), [])
        rows.append({
            "paper": r["paper_id"], "title": r["title"], "generator": "V2 Plan C blog",
            "words": len(WORD.findall(text)), "sections": len(blocks),
            "empty_sections": len(r["content"].get("empty_blocks", [])),
            "equations": len(eqs), "equations_explained": 0,
            "figures": len(figs), "figures_with_images": sum(1 for f in figs if f.get("image")),
            "located_statements": sum(1 for b in blocks for q in b.get("quotes", []) if q.get("locator")),
            "statements": len(quotes),
            "copied_share": 1.0 if quotes else None,  # every sentence is a quotation by construction
            "repeated_sentences": len(quotes) - len({q.lower() for q in quotes}),
            "repeated_in_summary": len({q.lower() for q in quotes} & {q.lower() for q in ext_q}),
            "results_without_setting": sum(1 for q in results if not CONDITION.search(q["text"])),
            "results_stated": len(results),
            "flesch": flesch(text),
            "tokens": (r["generation"] or {}).get("input_tokens", 0) + (r["generation"] or {}).get("output_tokens", 0),
        })
    return rows


def _mean(rows, k):
    vals = [r[k] for r in rows if r.get(k) is not None]
    return round(statistics.mean(vals), 2) if vals else None


def main() -> None:
    from ris.scimem import db

    v1 = audit_v1(data_dir() / "blog" / "posts")
    v2 = audit_v2(db.connect(autocommit=True))
    keys = ["words", "sections", "equations", "figures", "located_statements", "statements", "repeated_sentences",
            "results_without_setting", "results_stated", "flesch", "tokens"]
    summary = {"v1": {k: _mean(v1, k) for k in keys + ["copied_8gram_share", "analogies", "numbers_checked",
                                                        "numbers_unmatched"]},
               "v2": {k: _mean(v2, k) for k in keys + ["empty_sections", "figures_with_images", "repeated_in_summary",
                                                        "equations_explained"]}}
    rep = {"schema": "ris.blog-audit/1", "generated_utc": utc_now(), "v1": v1, "v2": v2, "means": summary}
    out = repo_root() / "docs" / "qualification" / "blog-audit-v1"
    atomic_write_json(out.with_suffix(".json"), rep)
    m1, m2 = summary["v1"], summary["v2"]
    md = ["# Paper blog and summary audit (PB01)\n",
          f"Generated {rep['generated_utc']} by `python -m ris.online.audit_blogs`. Baseline: {len(v1)} V1 Gemini posts "
          f"(five detector papers) and {len(v2)} V2 Plan C blogs in shared memory, unchanged. All measures are automatic; "
          "none judges scientific correctness.\n",
          "| Mean per artifact | V1 Gemini post | V2 Plan C blog |", "|---|---|---|",
          f"| Words | {m1['words']} | {m2['words']} |",
          f"| Sections (V2: of which empty) | {m1['sections']} | {m2['sections']} ({m2['empty_sections']}) |",
          f"| Equations shown / explained | {m1['equations']} / – | {m2['equations']} / {m2['equations_explained']} |",
          f"| Original figures (V2: with images) | {m1['figures']} | {m2['figures']} ({m2['figures_with_images']}) |",
          f"| Statements with a source locator / all statements | {m1['located_statements']} / {m1['statements']} | "
          f"{m2['located_statements']} / {m2['statements']} |",
          f"| Copied from the paper | {m1['copied_8gram_share']} of 8-word sequences | all (quotations by design) |",
          f"| Repeated sentences (V2: also in the extended summary) | {m1['repeated_sentences']} | "
          f"{m2['repeated_sentences']} ({m2['repeated_in_summary']}) |",
          f"| Results stated / without a named dataset or setting | {m1['results_stated']} / {m1['results_without_setting']} | "
          f"{m2['results_stated']} / {m2['results_without_setting']} |",
          f"| Explanatory analogies (unsourced interpretation) | {m1['analogies']} | 0 |",
          f"| Flesch reading ease (higher is easier) | {m1['flesch']} | {m2['flesch']} |",
          f"| Tokens | {m1['tokens']} | {m2['tokens']} |", "",
          "## Findings", "",
          f"- **V1 explains but rarely attributes.** {m1['located_statements']} of {m1['statements']} statements carry a "
          f"page; the rest, including {m1['analogies']} analogies per post on average, are unsourced interpretation. It "
          "copies almost nothing, shows no equations and costs about "
          f"{int(m1['tokens'] or 0):,} tokens per post.",
          f"- **V2 attributes everything but explains nothing.** Every statement is a located quotation, so it is all "
          f"copied text; {m2['equations']} equations per blog are shown and none is explained; "
          f"{m2['empty_sections']} of {m2['sections']} sections are empty on average.",
          f"- **Repetition across artifacts.** On average {m2['repeated_in_summary']} of a V2 blog's quotations also "
          "appear in the extended summary: the levels select from the same lists instead of serving different depths.",
          f"- **Results lose their setting in both.** {m1['results_without_setting']} of {m1['results_stated']} (V1) and "
          f"{m2['results_without_setting']} of {m2['results_stated']} (V2) result statements name no dataset, benchmark "
          "or setting; neither reads the papers' result tables.",
          f"- **Both are hard to read** (Flesch {m1['flesch']} and {m2['flesch']}); V2 is shorter "
          f"({m2['words']} words against {m1['words']}) and reads as a list of excerpts.",
          "", "These are the gaps Blog V3 targets: explanation kept apart from attribution, equations with their "
          "variables, results with their conditions from the tables, and levels that differ in depth.", ""]
    atomic_write_text(out.with_suffix(".md"), "\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
