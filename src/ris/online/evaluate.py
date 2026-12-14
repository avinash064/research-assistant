"""PB14: evaluation E00-E07 of summaries on the acceptance papers. Automatic proxies only, each named for what it counts.

  E00  Plan C technical summary (S2) from shared memory (no model)
  E01  model summary from the abstract only
  E02  ... abstract and introduction
  E03  ... abstract, introduction and method
  E04  ... adaptive context (P2.18): adds experiments with their tables, limitations and conclusion
  E05  E04-class content served again from the exact cache (a second user): tokens and latency of reuse
  E06  E04 plus related passages from shared memory (hybrid retrieval)
  E07  GraphRAG-assisted: not run, GraphRAG is not built (P4.16-P4.18)

Measures per output: words, Flesch reading ease, significant numbers and how many occur in the variant's input and
in the whole paper, result statements naming a dataset or setting, coverage of the authors' stated contributions
(content-word overlap), lexical support of each sentence by the input, limitations present, measured tokens, latency
and estimated cost. None of these judges scientific correctness: review sheets for people are written for P0.18 and
P2.06 and are left blank.

Run: python -m ris.online.evaluate        # writes docs/qualification/v2-blog-eval.{json,md} and review sheets
"""
from __future__ import annotations

import json
import re
import statistics
import time

from ris.blog import post as P
from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.common.paths import data_dir, repo_root
from ris.online import context as C
from ris.online import plan_a
from ris.online.audit_blogs import CONDITION, flesch

PAPERS = {"vision": "arxiv:2207.07039", "llm": "arxiv:2310.02743", "non_ai": "arxiv:2502.05465"}
VARIANTS = {"E01": ("explain", ["abstract"]), "E02": ("explain", ["abstract", "introduction"]),
            "E03": ("explain", ["abstract", "introduction", "method"]), "E04": ("summary", None)}
STOP = set("this that with from have been were their which these those into than then also such more most other over "
           "under between using used based each both only very about while where when what does make made show shows "
           "paper work approach method model results propose proposed".split())
ASK = ("Write a technical summary as JSON: problem (2-3 sentences), contributions (2-5 items), method (3-5 sentences), "
       "results (2-6 items; name the dataset, metric and setting for every number), limitations (1-3 sentences).")
SCHEMA = P._obj({"problem": plan_a.S, "contributions": P._arr(plan_a.S), "method": plan_a.S,
                 "results": P._arr(plan_a.S), "limitations": plan_a.S, "sources": P._arr(plan_a.S)},
                ["problem", "contributions", "method", "results", "limitations", "sources"])


def words(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z-]{3,}", t.lower()) if w not in STOP}


def flatten(x) -> str:
    if isinstance(x, str):
        return x
    if isinstance(x, list):
        return " ".join(flatten(i) for i in x)
    if isinstance(x, dict):
        return " ".join(flatten(v) for k, v in x.items() if k != "sources")
    return ""


def metrics(out: dict, *, input_text: str, paper_text: str, contributions: list[str]) -> dict:
    text = flatten(out)
    sents = [s for s in re.split(r"(?<=[.!?])\s+", text) if len(s) > 20]
    in_sents = [words(s) for s in re.split(r"(?<=[.!?])\s+", input_text) if len(s) > 20]
    support = [max((len(words(s) & w) / max(1, len(words(s))) for w in in_sents), default=0.0) for s in sents]
    nums = P.numbers(text, significant_only=True)
    in_nums = {v for _, v in P.numbers(input_text, significant_only=False)}
    paper_nums = {v for _, v in P.numbers(paper_text, significant_only=False)}
    results = out.get("results") or []
    covered = [c for c in contributions if len(words(c) & words(text)) / max(1, len(words(c))) >= 0.4]
    return {"words": len(re.findall(r"\w+", text)), "flesch": flesch(text), "numbers": len(nums),
            "numbers_in_input": sum(v in in_nums for _, v in nums), "numbers_in_paper": sum(v in paper_nums for _, v in nums),
            "results": len(results) if isinstance(results, list) else 0,
            "results_with_setting": sum(bool(CONDITION.search(r)) for r in results) if isinstance(results, list) else 0,
            "contribution_coverage": round(len(covered) / len(contributions), 2) if contributions else None,
            "lexical_support_mean": round(statistics.mean(support), 2) if support else None,
            "sentences_supported_50": round(sum(s >= 0.5 for s in support) / len(support), 2) if support else None,
            "limitations_present": bool(str(out.get("limitations") or "").strip())}


def plan_c_summary(conn, pid: str) -> dict | None:
    row = conn.execute("""SELECT content FROM artifacts WHERE kind='summary.s2' AND paper_id=%s AND invalidated_utc IS NULL
                          AND cache_identity->>'provider'='local' ORDER BY created_utc DESC LIMIT 1""", (pid,)).fetchone()
    if not row:
        return None
    blocks = {b["id"]: b for b in row["content"]["blocks"]}
    q = lambda bid: [a["text"] for a in blocks.get(bid, {}).get("author", [])]  # noqa: E731
    return {"problem": " ".join(q("motivation")), "contributions": q("contributions"), "method": " ".join(q("method")),
            "results": q("results") + [f"{o['model_variant']} {o['column']} = {o['value']} ({o.get('dataset') or 'dataset not stated'})"
                                       for o in blocks.get("results", {}).get("observations", [])],
            "limitations": " ".join(q("limitations"))}


def run(model: str) -> dict:
    from ris.online import representation, retrieval, sections as sec
    from ris.online.jobs import AnalysisService
    from ris.modelarch import book as bk
    from ris.modelarch.align import tex_files
    from ris.providers.budget import Budget
    from ris.providers.gemini_text import GeminiText
    from ris.scimem import db

    conn = db.connect(autocommit=True)
    provider, budget = GeminiText(model), Budget(data_dir() / "budget" / "usage.jsonl")
    rows = []
    for label, pid in PAPERS.items():
        parsed, raw = sec.parse_arxiv(pid.split(":", 1)[1])
        macros = bk.macros(tex_files(raw["eprint"])) if parsed.source_kind == "latex" else None
        rep = representation.build(parsed, title=pid, macros=macros)
        paper_text = " ".join(s.text for s in parsed.sections)
        contributions = [c["text"] for c in rep["contributions"]]
        e00 = plan_c_summary(conn, pid)
        if e00:
            rows.append({"paper": pid, "label": label, "variant": "E00", "tokens_in": 0, "tokens_out": 0, "seconds": 0.0,
                         "usd": 0.0, **metrics(e00, input_text=paper_text, paper_text=paper_text,
                                                contributions=contributions)})
        related = [p for p in retrieval.hybrid(conn, rep["title"], ["global"], k=8) if p.get("paper_id") != pid][:5]
        rel_text = "\n".join(f"[related: {p.get('paper_id')} · {p.get('paper_title')}] {p.get('passage') or ''}"[:700]
                             for p in related)
        for variant, (task, kinds) in list(VARIANTS.items()) + [("E06", ("summary", None))]:
            ctx = C.select(parsed, task, rep=rep, kinds=kinds)
            text = ctx.text + ("\n\n[related work in shared memory]\n" + rel_text if variant == "E06" else "")
            user = f"Paper: {pid}\n\nTask: {ASK}" + (" Also relate it to the related work given." if variant == "E06" else "") \
                + f"\n\n<paper>\n{text}\n</paper>"
            n_in = provider.count_tokens(plan_a.SYSTEM, user)
            res = budget.reserve(purpose=f"eval:{variant}", model=provider.model, input_tokens=n_in,
                                 max_output_tokens=2500 + plan_a.THINKING_BUDGET)
            t0 = time.monotonic()
            try:
                g = provider.generate(plan_a.SYSTEM, user, schema=SCHEMA, max_output_tokens=2500 + plan_a.THINKING_BUDGET,
                                      temperature=0.3, thinking_budget=plan_a.THINKING_BUDGET)
            except Exception as exc:  # noqa: BLE001 - recorded, the evaluation continues
                budget.release(res, reason=str(exc)[:200])
                rows.append({"paper": pid, "label": label, "variant": variant, "error": str(exc)[:200]})
                continue
            usd = budget.settle(res, model_version=g.model_version, input_tokens=g.input_tokens, output_tokens=g.output_tokens)
            secs = round(time.monotonic() - t0, 1)
            if g.finish_reason not in ("STOP", None):
                rows.append({"paper": pid, "label": label, "variant": variant, "error": f"finish {g.finish_reason}",
                             "tokens_in": g.input_tokens, "tokens_out": g.output_tokens, "usd": round(usd, 5)})
                continue
            out = P.parse_json(g.text)
            rows.append({"paper": pid, "label": label, "variant": variant, "context_tokens_estimated": ctx.tokens,
                         "tokens_in": g.input_tokens, "tokens_out": g.output_tokens, "seconds": secs, "usd": round(usd, 5),
                         "sections_used": [i["ord"] for i in ctx.included if i["ord"] is not None],
                         **metrics(out, input_text=text, paper_text=paper_text, contributions=contributions),
                         "output": out})
        # E05: the exact cache serves a stored Plan A blog to another user without a model call
        svc = AnalysisService()
        t0 = time.monotonic()
        hit = svc.request(conn, "user_b", pid, "blog.v3", plan="a") if conn.execute(
            "SELECT 1 FROM user_roles WHERE user_id='user_b'").fetchone() else None
        if hit is None:  # user_b is not an engineer: Plan A requests are refused; read the cached artifact directly
            row = conn.execute("""SELECT artifact_id FROM artifacts WHERE kind='blog.v3' AND paper_id=%s
                                  AND cache_identity->>'provider'='gemini' AND invalidated_utc IS NULL LIMIT 1""",
                               (pid,)).fetchone()
            hit = {"cache": "hit" if row else "miss", "artifact_id": row and row["artifact_id"]}
        rows.append({"paper": pid, "label": label, "variant": "E05", "tokens_in": 0, "tokens_out": 0,
                     "seconds": round(time.monotonic() - t0, 3), "usd": 0.0, "cache": hit.get("cache")})
        rows.append({"paper": pid, "label": label, "variant": "E07", "error": "not run: GraphRAG is not built (P4.16-P4.18)"})
    return {"schema": "ris.blog-eval/1", "generated_utc": utc_now(), "model": model, "rows": rows}


def write(rep: dict) -> None:
    out = repo_root() / "docs" / "qualification" / "v2-blog-eval"
    atomic_write_json(out.with_suffix(".json"), rep)
    cols = ["variant", "tokens_in", "tokens_out", "seconds", "usd", "words", "flesch", "numbers", "numbers_in_input",
            "numbers_in_paper", "results", "results_with_setting", "contribution_coverage", "lexical_support_mean",
            "sentences_supported_50", "limitations_present"]
    md = ["# Summary evaluation E00-E07 (PB14)\n",
          f"Generated {rep['generated_utc']} by `python -m ris.online.evaluate` with `{rep['model']}` (E01-E06). "
          "Automatic proxies only; none judges scientific correctness. E05 is a cache read; E07 is not run.\n"]
    for label, pid in PAPERS.items():
        md += [f"## {label}: {pid}\n", "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
        for r in (x for x in rep["rows"] if x["paper"] == pid):
            md.append("| " + " | ".join(str(r.get(c, r.get("error", "") if c == "tokens_in" else "")) for c in cols) + " |")
        md.append("")
    atomic_write_text(out.with_suffix(".md"), "\n".join(md) + "\n")
    sheet = ["# Human review sheet: summaries and Blog V3 (for P0.18 and P2.06)\n",
             "Left blank on purpose: RIS does not grade its own output. For each item mark correct, partly correct, "
             "wrong or unsupported against the paper, and note the page.\n"]
    for label, pid in PAPERS.items():
        sheet += [f"## {pid} ({label})\n"]
        for r in (x for x in rep["rows"] if x["paper"] == pid and x.get("output")):
            sheet.append(f"### {r['variant']}\n")
            for k, v in r["output"].items():
                if k == "sources":
                    continue
                for item in (v if isinstance(v, list) else [v]):
                    sheet.append(f"- [ ] **{k}**: {item}  \n  verdict: ____  page: ____")
            sheet.append("")
    atomic_write_text(repo_root() / "docs" / "qualification" / "review" / "blog-v3-review-sheet.md", "\n".join(sheet) + "\n")


def main() -> None:
    import os

    from ris.common.env import load_env

    load_env(warn=False)
    from ris.online.jobs import PLAN_A_MODEL

    write(run(os.environ.get("RIS_PLAN_A_MODEL", PLAN_A_MODEL)))  # the same model as Plan A in the jobs


if __name__ == "__main__":
    main()
