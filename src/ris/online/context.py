"""Research Context Optimization Engine (P2.18, PB03): which parts of a paper a task needs, within a token budget.

A task names the section kinds it needs, in priority order. Sections are taken whole, in that order, until the
budget is spent; a section that does not fit is listed in ``omitted`` with the reason, never cut silently (equations
and derivations live inside sections, so a cut could break one). Exact duplicate sentences across chosen sections are
dropped once (abstracts repeat their introductions). When results are needed, the result tables' captions go in
with their observations, so no number travels without the conditions the authors stated.

Token counts come from a counter: ``GeminiText.count_tokens`` (exact, free) when a provider is used, otherwise a
character estimate that is labelled ``estimated``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from ris.online.sections import Parsed

TASKS: dict[str, dict] = {
    # initial technical explanation: abstract, introduction, proposed method
    "explain": {"kinds": ["abstract", "introduction", "method"], "budget": 6000},
    "math": {"kinds": ["method", "appendix"], "budget": 6000, "equations": True},
    "figures": {"kinds": ["abstract", "method"], "budget": 4000, "figures": True},
    "results": {"kinds": ["experiments", "ablation", "limitations", "discussion"], "budget": 8000, "observations": True},
    "directions": {"kinds": ["limitations", "discussion", "conclusion", "related_work"], "budget": 5000},
    "summary": {"kinds": ["abstract", "introduction", "method", "experiments", "limitations", "conclusion"],
                "budget": 12000, "observations": True},
}
# subject-titled sections ("Device model") count as method or results when a paper has none of those kinds
FALLBACK = {"method": "other", "experiments": "other"}


def estimate(text: str) -> int:
    return max(1, round(len(text) / 4))


@dataclass
class Context:
    task: str
    text: str
    tokens: int
    counter: str
    budget: int
    included: list[dict] = field(default_factory=list)
    omitted: list[dict] = field(default_factory=list)
    coverage: float = 0.0
    duplicates_dropped: int = 0

    def record(self) -> dict:
        return {"task": self.task, "tokens": self.tokens, "counter": self.counter, "budget": self.budget,
                "included": self.included, "omitted": self.omitted, "coverage": self.coverage,
                "duplicates_dropped": self.duplicates_dropped}


def select(parsed: Parsed, task: str, *, rep: dict | None = None, budget: int | None = None,
           kinds: list[str] | None = None, count: Callable[[str], int] | None = None) -> Context:
    spec = TASKS[task]
    budget = budget or spec["budget"]
    count, counter = (count, "provider") if count else (estimate, "estimated")
    order = kinds or spec["kinds"]
    present = {s.kind for s in parsed.sections}
    order = [k if k in present or k not in FALLBACK else FALLBACK[k] for k in order]
    seen_sentences: set[str] = set()
    parts, included, omitted, used, dropped = [], [], [], 0, 0
    total_chars = sum(len(s.text) for s in parsed.sections) or 1
    taken_chars = 0
    for kind in dict.fromkeys(order):
        for sec in (s for s in parsed.sections if s.kind == kind):
            sents = re.split(r"(?<=[.!?])\s+", sec.text)
            kept = [x for x in sents if x.strip().lower() not in seen_sentences or len(x) < 40]
            dropped += len(sents) - len(kept)
            seen_sentences |= {x.strip().lower() for x in sents if len(x) >= 40}
            chunk = f"[section {sec.ord}: {sec.title}]\n" + " ".join(kept)
            n = count(chunk)
            if used + n > budget:
                omitted.append({"ord": sec.ord, "kind": sec.kind, "title": sec.title, "tokens": n,
                                "reason": "budget"})
                continue
            parts.append(chunk)
            included.append({"ord": sec.ord, "kind": sec.kind, "title": sec.title, "tokens": n})
            used += n
            taken_chars += len(sec.text)
    if rep and spec.get("equations"):
        eqs = "\n".join(f"[{e['id']}] {e.get('latex_expanded') or e['latex']}" for e in rep.get("math", []))
        if eqs:
            n = count(eqs)
            (parts.append("[equations]\n" + eqs), included.append({"ord": None, "kind": "equations", "tokens": n})) \
                if used + n <= budget else omitted.append({"kind": "equations", "tokens": n, "reason": "budget"})
            used += n if used + n <= budget else 0
    if rep and spec.get("figures"):
        figs = "\n".join(f"[figure {f['order']}] {f['caption']} | cited as: {' / '.join(f['mentions'][:2])}"
                         for f in rep.get("figures_v3", []))
        if figs:
            n = count(figs)
            if used + n <= budget:
                parts.append("[figures]\n" + figs)
                included.append({"ord": None, "kind": "figures", "tokens": n})
                used += n
            else:
                omitted.append({"kind": "figures", "tokens": n, "reason": "budget"})
    if rep and spec.get("observations") and rep.get("observations"):
        # every observation keeps its table's caption: the conditions the authors stated
        by_table: dict = {}
        for o in rep["observations"]:
            by_table.setdefault(o["table"], {"caption": o.get("conditions") or "", "rows": []})["rows"].append(
                f"{o.get('model_variant')} | {o.get('column')} = {o.get('value')}")
        obs = "\n".join(f"[table {t}] {v['caption']}\n" + "\n".join(v["rows"][:60]) for t, v in by_table.items())
        n = count(obs)
        if used + n <= budget:
            parts.append("[result tables]\n" + obs)
            included.append({"ord": None, "kind": "tables", "tokens": n})
            used += n
        else:
            omitted.append({"kind": "tables", "tokens": n, "reason": "budget"})
    text = "\n\n".join(parts)
    return Context(task=task, text=text, tokens=count(text) if counter == "provider" else used, counter=counter,
                   budget=budget, included=included, omitted=omitted, coverage=round(taken_chars / total_chars, 3),
                   duplicates_dropped=dropped)
