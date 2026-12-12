"""Generate blog-style posts for papers (``ris blog``).

Default papers: the frozen development set (docs/qualification/corpus-v1.json). Held-out papers are refused
unless ``--allow-held-out``: they are the evaluation set, and reading model summaries of them while tuning the
prompt would leak. ``--arxiv ID`` adds any public arXiv paper (PDF fetched into the artifact store).

Per paper: one synthesis call (<= 50k input / 9k output tokens) and at most one repair call (<= 3k output),
each reserved against the budget first. Posts are content-addressed by PDF hash + prompt version + model, so a
rerun skips a post that already exists unless ``--force``.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ris.artifacts.store import ArtifactStore
from ris.blog import post as P
from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.extraction.pdf_native import page_texts
from ris.providers.budget import Budget, cost_usd

# Pinned: "gemini-flash-latest" resolved to this version on 2026-12-13 (recorded in each post).
DEFAULT_MODEL = "gemini-3.8-flash"
MAIN_INPUT_TOKENS = 50_000
MAIN_OUTPUT_TOKENS = 9_000
REPAIR_OUTPUT_TOKENS = 3_000


class BlogError(RuntimeError):
    pass


def corpus_papers(root: Path) -> tuple[list[dict], set[str]]:
    c = json.loads((root / "docs/qualification/corpus-v1.json").read_text())
    dev = [{**p, "set": "development"} for p in c["development"]]
    return dev, {p["arxiv_id"] for p in c["held_out"]}


def fetch_arxiv(arxiv_id: str, store: ArtifactStore) -> dict:
    from ris.sources.arxiv import ArxivClient

    client = ArxivClient(store=store)
    entries, _ = client.metadata([arxiv_id])
    e = entries[0]
    ref = client.pdf(e.arxiv.base, e.latest_version)
    return {"paper_key": e.arxiv.paper_key, "arxiv_id": e.arxiv.base, "latest_version": e.latest_version,
            "title": e.title, "first_author": e.authors[0] if e.authors else None,
            "published": e.published.date().isoformat(), "chapter_hint": None, "set": "external",
            "pdf": {"version": e.latest_version, "sha256": ref.sha256, "source_uri": ref.source_uri}}


def _fit_pages(provider, meta: dict, pages: list[tuple[int, str]]) -> tuple[list[tuple[int, str]], int, list[int]]:
    """Drop trailing pages (appendix, references) until the prompt fits MAIN_INPUT_TOKENS. Counting is free."""
    keep = list(pages)
    tokens = provider.count_tokens(P.SYSTEM, P.paper_prompt(meta, keep))
    while tokens > MAIN_INPUT_TOKENS and len(keep) > 4:
        chars = sum(len(t) for _, t in keep)
        target = int(chars * MAIN_INPUT_TOKENS / tokens * 0.95)
        while len(keep) > 4 and sum(len(t) for _, t in keep) > target:
            keep.pop()
        tokens = provider.count_tokens(P.SYSTEM, P.paper_prompt(meta, keep))
    if tokens > MAIN_INPUT_TOKENS:
        raise BlogError(f"prompt needs {tokens} tokens even after truncation")
    dropped = [n for n, _ in pages[len(keep):]]
    return keep, tokens, dropped


def _call(provider, budget: Budget, purpose: str, system: str, user: str, in_tokens: int, max_out: int) -> tuple:
    res = budget.reserve(purpose=purpose, model=provider.model, input_tokens=in_tokens, max_output_tokens=max_out)
    try:
        g = provider.generate(system, user, schema=P.SCHEMA, max_output_tokens=max_out)
    except Exception as exc:
        budget.release(res, reason=str(exc))
        raise
    usd = budget.settle(res, model_version=g.model_version, input_tokens=g.input_tokens, output_tokens=g.output_tokens)
    call = {"purpose": purpose, "input_tokens": g.input_tokens, "output_tokens": g.output_tokens,
            "usd_estimate": round(usd, 5), "finish_reason": g.finish_reason, "model_version": g.model_version}
    if g.finish_reason not in ("STOP", None):
        raise BlogError(f"{purpose}: generation stopped with {g.finish_reason}")
    return g, call


def _bare(k: dict) -> dict:
    return {f: k.get(f) for f in ("value", "what", "page")}


def _same_inputs(rec: dict, sha: str, model: str, pages_sent: int) -> bool:
    g = rec.get("generation", {})
    return (rec.get("paper", {}).get("pdf_sha256") == sha and g.get("prompt_sha256") == P.prompt_sha256()
            and model in (g.get("model"), g.get("model_version")) and rec["checks"].get("pages_sent") == pages_sent)


def recheck(path: Path, store: ArtifactStore) -> dict:
    """Re-run the deterministic checks on a stored post (no model call), e.g. after the checks improve."""
    rec = json.loads(path.read_text())
    pages = [(pt.page, pt.text) for pt in page_texts(store.get(rec["paper"]["pdf_sha256"]))]
    old = rec["checks"]["numbers"]
    seen, keys = set(), []
    for k in rec["post"]["key_numbers"] + old.get("key_numbers_removed", []):
        b = _bare(k)
        if (b["value"], b["page"]) not in seen:
            seen.add((b["value"], b["page"]))
            keys.append(b)
    post, report = P.check_numbers({**rec["post"], "key_numbers": keys}, P.number_index(pages), pages)
    report["repaired_numbers"] = old.get("repaired_numbers", [])
    flags = P.injection_flags("\n".join(t for _, t in pages))
    rec["post"], rec["reading_minutes"] = post, P.reading_minutes(post)
    rec["checks"].update(status="flagged" if report["prose_unmatched"] or flags else "numbers_checked",
                         numbers=report, injection_flags=flags, rechecked_utc=utc_now())
    atomic_write_json(path, rec)
    atomic_write_text(path.with_suffix(".md"), P.render_markdown(rec))
    return {"arxiv_id": rec["post_id"], "status": rec["checks"]["status"], "key_numbers_kept": len(post["key_numbers"]),
            "key_numbers_removed": [k["value"] + ": " + k["reason"] for k in report["key_numbers_removed"]]}


def post_path(out_dir: Path, arxiv_id: str) -> Path:
    return out_dir / f"{arxiv_id.replace('/', '_')}.json"


def generate(paper: dict, store: ArtifactStore, provider, budget: Budget, out_dir: Path, *,
             force: bool = False, dry_run: bool = False) -> dict:
    sha = paper["pdf"]["sha256"]
    if not store.has(sha):
        raise BlogError(f"{paper['arxiv_id']}: PDF {sha[:12]} not in the artifact store")
    pdf = store.get(sha)
    pages = [(pt.page, pt.text) for pt in page_texts(pdf)]
    meta = {k: paper.get(k) for k in ("title", "first_author", "arxiv_id", "published")}
    keep, in_tokens, dropped = _fit_pages(provider, meta, pages)
    key = hashlib.sha256(f"{sha}|{P.prompt_sha256()}|{provider.model}|{len(keep)}".encode()).hexdigest()
    path = post_path(out_dir, paper["arxiv_id"])
    if path.exists() and not force and _same_inputs(json.loads(path.read_text()), sha, provider.model, len(keep)):
        return {"arxiv_id": paper["arxiv_id"], "skipped": "post exists for this PDF, prompt and model"}
    if dry_run:
        return {"arxiv_id": paper["arxiv_id"], "input_tokens": in_tokens, "pages_sent": len(keep),
                "pages_dropped": dropped,
                "reserve_usd": round(cost_usd(in_tokens, MAIN_OUTPUT_TOKENS) + cost_usd(4000, REPAIR_OUTPUT_TOKENS), 4)}

    idx = P.number_index(pages)  # verify against the whole PDF, including pages not sent
    flags = P.injection_flags("\n".join(t for _, t in pages))
    g, call = _call(provider, budget, f"blog:{paper['arxiv_id']}", P.SYSTEM, P.paper_prompt(meta, keep),
                    in_tokens, MAIN_OUTPUT_TOKENS)
    calls = [call]
    draft = P.sanitize(P.parse_json(g.text))
    post, report = P.check_numbers(draft, idx, pages)
    if report["prose_unmatched"]:
        bare = {**post, "key_numbers": [_bare(k) for k in post["key_numbers"]]}
        ask = (f"Numbers to remove: {', '.join(report['prose_unmatched'])}\n\n<post>\n"
               f"{json.dumps(bare, ensure_ascii=False)}\n</post>")
        g2, call2 = _call(provider, budget, f"blog-repair:{paper['arxiv_id']}", P.REPAIR_SYSTEM, ask,
                          provider.count_tokens(P.REPAIR_SYSTEM, ask), REPAIR_OUTPUT_TOKENS)
        calls.append(call2)
        repaired = P.sanitize(P.parse_json(g2.text))
        post, report2 = P.check_numbers(repaired, idx, pages)
        report2["key_numbers_removed"] = report["key_numbers_removed"] + report2["key_numbers_removed"]
        report2["repaired_numbers"] = sorted(set(report["prose_unmatched"]) - set(report2["prose_unmatched"]))
        report = report2
    status = "flagged" if report["prose_unmatched"] or flags else "numbers_checked"
    rec = {
        "schema_version": P.SCHEMA_VERSION, "post_id": paper["arxiv_id"], "label": P.LABEL,
        "paper": {"paper_key": paper["paper_key"], "arxiv_id": paper["arxiv_id"], "version": paper["pdf"]["version"],
                  "title": paper["title"], "first_author": paper.get("first_author"),
                  "published": paper.get("published"), "chapter_hint": paper.get("chapter_hint"),
                  "set": paper["set"], "pdf_sha256": sha, "pages": len(pages),
                  "abs_url": f"https://arxiv.org/abs/{paper['arxiv_id']}v{paper['pdf']['version']}"},
        "post": post, "reading_minutes": P.reading_minutes(post),
        "checks": {"status": status, "numbers": report, "injection_flags": flags,
                   "pages_sent": len(keep), "pages_not_sent": dropped},
        "generation": {"provider": provider.name, "model": provider.model,
                       "model_version": calls[0]["model_version"], "prompt_version": P.PROMPT_VERSION,
                       "prompt_sha256": P.prompt_sha256(), "idempotency_key": key, "calls": calls,
                       "usd_estimate": round(sum(c["usd_estimate"] for c in calls), 5),
                       "generated_utc": utc_now()},
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, rec)
    atomic_write_text(path.with_suffix(".md"), P.render_markdown(rec))
    return {"arxiv_id": paper["arxiv_id"], "status": status, "headline": post["headline"],
            "usd_estimate": rec["generation"]["usd_estimate"], "path": str(path)}
