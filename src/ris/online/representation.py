"""Canonical scientific representation of a paper revision (P2.17), Plan C: deterministic, no model.

Built once per (paper revision, source hash, parser, extractor version) and reused by the summary, the blog, the
knowledge graph and books. Every item is a short quotation of the paper with its section and character span, marked
``author_reported``: RIS does not paraphrase, judge or verify it here. A field with nothing found is ``[]`` and listed
in ``unknown``.

Selection rules (all in this file): problem and motivation come from cue sentences in the abstract and introduction;
contributions from "we propose / introduce / present ..." sentences; method from the first sentences of method
sections; results from abstract, experiment and conclusion sentences that contain a number and a metric or comparison
word; limitations from limitation sections or limitation cue sentences; equations and figure captions from the LaTeX.
"""
from __future__ import annotations

import hashlib
import re

from ris.online.sections import Parsed

# @2: sentence ends no longer split decimals. @3 (PB02-PB10): problem formulation, training and inference, ablations,
# complexity, future work and related work; equations with the paper's macros expanded and the variables and
# dimensions the authors define next to them; figures with the sentences that cite them; result tables and
# author-reported observations; section hashes and claim ids for dependency tracking and the knowledge graph.
EXTRACTOR = "ris.online.representation@3"
CUES = {
    "problem": r"\b(however|challeng\w*|problem\w*|bottleneck\w*|limited|lack\w*|struggl\w*|costly|expensive|difficult|"
               r"inefficien\w*|fail\w*|suffer\w*|remains? (an )?open)\b",
    "contribution": r"\b(we (propose|present|introduce|develop|design|show|demonstrate|find|release)|this (paper|work) "
                    r"(proposes|presents|introduces)|in this (paper|work)|our (method|approach|model|contributions?))\b",
    "result": r"(\d+(\.\d+)?\s?(%|x|×|points?|pp)\b|\b(outperform\w*|improv\w*|state-of-the-art|sota|faster|speedup|"
              r"reduc\w*|accuracy|top-1|mAP|AP|BLEU|F1|perplexity|error rate)\b)",
    "limitation": r"\b(limitation\w*|future work|do(es)? not (handle|address|scale|generali[sz]e)|cannot|is restricted|"
                  r"remains? (challenging|unclear)|we leave)\b",
    "formulation": r"\b(we (consider|formulate|define|denote|model|cast)|given (a|an|the)\b|let\b|the (goal|objective|"
                   r"task) (is|of)|aims? to|is formulated as|is defined as|we seek)\b",
    "training": r"\b(train(ed|ing)?|fine-?tun\w*|optimi[sz]er|adam\w*|sgd|learning rate|batch size|epochs?|warm-?up|"
                r"weight decay|gpus?|tpus?|a100|v100|h100|hyper-?parameters?)\b",
    "inference": r"\b(at (inference|test) time|inference|during testing|deploy\w*|latency|throughput|fps)\b",
    "future": r"\b(future work|in the future|we leave|promising direction|could be extended|left for future|open "
              r"question|we plan to|future research)\b",
    "complexity": r"(\bO\(|\bFLOPs?\b|\bGFLOPs\b|\bcomplexit\w+|\bparameters?\b|\bmemory (cost|footprint|usage)\b|"
                  r"\bcomputational cost\b)",
}
AI_CATEGORIES = ("cs.", "stat.ML", "eess.IV", "eess.AS", "eess.SP")
ARCH_WORDS = (r"\b(architectures?|networks?|modules?|layers?|adapters?|transformers?|encoders?|decoders?|backbones?|"
              r"blocks?|attention|bypass(es)?|convolution\w*|neural)\b")
FIG_KIND = [("architecture", r"\b(overview|architecture|framework|pipeline|illustration|structure|diagram|module|"
                             r"design|schematic|workflow|proposed method)\b"),
            ("results", r"\b(accuracy|results?|performance|comparison|vs\.?|curves?|plots?|scores?|error|loss)\b")]
VAR = re.compile(r"\$([^$]{1,60})\$\s*(?:,\s*)?(?:is|are|denotes?|represents?|stands? for|refers? to|indicates?|"
                 r"corresponds? to)\s+(?:the\s+|a\s+|an\s+)?([^$.;:]{3,140})")
DIM = re.compile(r"\$\s*([^$]{1,40}?)\s*\\in\s*\\mathbb\s*\{?R\}?\s*\^\s*\{?([^${}]{1,60})\}?\s*\$")


BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[])")  # a sentence end, never a decimal point ("2.1 points")


def sentences(text: str) -> list[tuple[int, int, str]]:
    out, start = [], 0
    text = text or ""
    for m in list(BOUNDARY.finditer(text)) + [None]:
        end = m.start() if m else len(text)
        s = re.sub(r"\s+", " ", text[start:end]).strip()
        if 40 <= len(s) <= 420:
            out.append((start, end, s))
        if m:
            start = m.end()
    return out


def _items(parsed: Parsed, kinds: set[str], cue: str | None, limit: int, *, need_digit: bool = False,
           first_n: int | None = None) -> list[dict]:
    out, seen = [], set()
    for sec in parsed.sections:
        if sec.kind not in kinds:
            continue
        sents = sentences(sec.text)
        for start, end, s in sents[:first_n] if first_n else sents:
            if cue and not re.search(CUES[cue], s, re.I):
                continue
            if need_digit and not re.search(r"\d", s):
                continue
            key = s.lower()[:80]
            if key in seen:
                continue
            seen.add(key)
            out.append({"text": s, "section": sec.title, "section_kind": sec.kind,
                        "locator": {**sec.locator, "section_ord": sec.ord, "sentence_span": [start, end]},
                        "status": "author_reported"})
            if len(out) >= limit:
                return out
    return out


def _plain(tex: str) -> str:
    t = re.sub(r"\\(cite[pt]?|ref|eqref|label)\*?\s*(\[[^\]]*\])?\{[^}]*\}", "", tex)
    t = re.sub(r"\\[a-zA-Z]+\*?", " ", t)
    return re.sub(r"\s+", " ", t.replace("{", "").replace("}", "").replace("$", "")).strip()


def variables(raw: str) -> list[dict]:
    """Symbols the authors define in the LaTeX around an equation, quoted: "$W_1$ denotes ..." and "$X \\in R^{a}$"."""
    out, seen = [], set()
    for m in VAR.finditer(raw or ""):
        sym = m.group(1).strip()
        if sym not in seen and len(_plain(m.group(2))) >= 3 and "\\in" not in sym:  # "X \\in R^.." is a dimension
            seen.add(sym)
            out.append({"symbol": sym, "meaning": _plain(m.group(2)), "status": "author_reported"})
    return out[:12]


def dimensions(raw: str) -> list[dict]:
    out, seen = [], set()
    for m in DIM.finditer(raw or ""):
        sym, shape = m.group(1).strip(), m.group(2).strip()
        if sym not in seen:
            seen.add(sym)
            out.append({"symbol": sym, "shape": shape, "status": "author_reported"})
    return out[:12]


def _equations(parsed: Parsed, macros) -> list[dict]:
    from ris.modelarch import book as bk

    out = []
    method_ords = {s.ord for s in parsed.sections if s.kind == "method"}
    eqs = sorted(parsed.equations, key=lambda e: 0 if any(t == e.get("section") for t in
                                                          [s.title for s in parsed.sections if s.ord in method_ords]) else 1)
    for e in eqs[:12]:
        raw = (e.get("raw_before") or "") + " " + (e.get("raw_after") or "")
        expanded = bk.expand(e["latex"], *macros) if macros else e["latex"]
        out.append({"id": "eq-" + hashlib.sha256(e["latex"].encode()).hexdigest()[:10], "latex": e["latex"][:600],
                    "latex_expanded": bk.trim(expanded)[:900] if expanded else None,
                    "environment": e.get("environment"), "label": e.get("label"), "section": e.get("section"),
                    "locator": e.get("locator"), "variables": variables(raw), "dimensions": dimensions(raw),
                    "context_before": _plain(e.get("raw_before") or "")[-300:], "status": "as_written"})
    return out


def _figure_kind(caption: str) -> str:
    return next((k for k, pat in FIG_KIND if re.search(pat, caption or "", re.I)), "other")


def build(parsed: Parsed, *, title: str, abstract: str | None = None, macros=None) -> dict:
    """``macros`` are the paper's own LaTeX macros (``ris.modelarch.book.macros``), used to expand equations."""
    lead = {"abstract", "introduction"}
    rep = {
        "schema": "ris.scientific-representation/1", "extractor": EXTRACTOR, "paper_id": parsed.paper_id,
        "revision": parsed.revision, "source_sha256": parsed.source_sha256, "source_kind": parsed.source_kind,
        "title": title,
        "problem": _items(parsed, lead, "problem", 3),
        "contributions": _items(parsed, lead, "contribution", 5),
        "methods": _items(parsed, {"method"}, None, 6, first_n=2),
        "results": _items(parsed, {"abstract", "experiments", "conclusion", "ablation"}, "result", 6, need_digit=True),
        "limitations": _items(parsed, {"limitations", "conclusion", "discussion"}, "limitation", 4),
        "equations": [{"latex": e["latex"][:600], "locator": e.get("locator"), "status": "as_written"}
                      for e in parsed.equations[:8]],
        "figures": [f for f in parsed.figures if f.get("caption")][:12],
        "implementation": [{"url": d["url"], "status": "linked_in_paper", "role": d["role"], "context": d["context"]}
                           for d in (getattr(parsed, "code_links", None) or [{"url": u, "role": "official",
                                                                              "context": ""} for u in parsed.links])],
        "sections": [{"ord": s.ord, "kind": s.kind, "title": s.title, "chars": len(s.text)} for s in parsed.sections],
        "license_url": parsed.license_url, "text_retained": parsed.retained,
    }
    if not rep["contributions"] and abstract:  # fall back to the abstract's first sentences, still quoted
        rep["contributions"] = [{"text": s, "section": "Abstract", "section_kind": "abstract",
                                 "locator": {"source": "metadata", "sentence_span": [a, b]}, "status": "author_reported"}
                                for a, b, s in sentences(abstract)[:2]]
    # papers whose section titles name their subject ("Device model", "Energy yield") rather than their role
    if not rep["methods"]:
        rep["methods"] = _items(parsed, {"other"}, None, 6, first_n=2)
    if not rep["results"]:
        rep["results"] = _items(parsed, {"other", "discussion"}, "result", 6, need_digit=True)
    if not rep["limitations"]:
        rep["limitations"] = _items(parsed, {"other", "introduction"}, "limitation", 3)
    rep["unknown"] = [k for k in ("problem", "contributions", "methods", "results", "limitations", "equations",
                                  "figures", "implementation") if not rep[k]]
    shas = {s.ord: hashlib.sha256(s.text.encode()).hexdigest() for s in parsed.sections}
    for s_ in rep["sections"]:
        s_["sha256"] = shas.get(s_["ord"])
    rep["claims"] = [{"id": "claim-" + hashlib.sha256((c["text"] + str(c["locator"].get("section_ord"))).encode())
                      .hexdigest()[:12], "text": c["text"], "kind": kind, "status": "author_reported",
                      "locator": c["locator"], "section_sha256": shas.get(c["locator"].get("section_ord"))}
                     for kind, items in (("contribution", rep["contributions"]), ("result", rep["results"]),
                                         ("limitation", rep["limitations"])) for c in items]
    # @3 additions
    rep["categories"] = list(parsed.categories)
    is_ai = any(c.startswith(AI_CATEGORIES) for c in parsed.categories) if parsed.categories else None
    rep["paper_type"] = "ai" if is_ai else ("other_science" if is_ai is False else "unknown")
    rep["formulation"] = _items(parsed, {"method", "introduction", "other"}, "formulation", 4)
    rep["training"] = _items(parsed, {"experiments", "appendix", "method", "other"}, "training", 6)
    rep["inference"] = _items(parsed, {"method", "experiments", "appendix"}, "inference", 3)
    rep["ablations"] = _items(parsed, {"ablation"}, None, 6)
    rep["ablations"] = rep["ablations"] or [i for i in _items(parsed, {"experiments", "discussion", "appendix"}, None, 600)
                                            if re.search(r"\bablat|\bwithout\b|\bremov(e|ing)\b", i["text"], re.I)][:5]
    rep["complexity"] = _items(parsed, {"method", "experiments", "discussion", "appendix"}, "complexity", 4,
                               need_digit=False)
    rep["future_work"] = _items(parsed, {"conclusion", "discussion", "limitations", "experiments"}, "future", 4)
    rep["related_work"] = _items(parsed, {"related_work"}, None, 4, first_n=2)
    rep["math"] = _equations(parsed, macros)
    rep["figures_v3"] = [{"order": f.get("order"), "labels": f.get("labels"), "caption": f.get("caption"),
                          "kind": _figure_kind(f.get("caption")), "mentions": f.get("mentions", []),
                          "section": f.get("section"), "status": "author_reported"} for f in parsed.figures][:30]
    from ris.online import tables as tb

    rep["tables"] = [{k: t[k] for k in ("number", "label", "caption", "section")} | {"rows": len(t["rows"])}
                     for t in parsed.tables]
    rep["observations"] = tb.observations(parsed.tables, paper_id=parsed.paper_id, revision=parsed.revision)[:400]
    rep["bibliography"] = parsed.bibliography
    # a figure captioned "pipeline" is not enough: the authors' contributions must name an architecture element
    rep["proposes_architecture"] = bool(is_ai) and any(re.search(ARCH_WORDS, c["text"], re.I)
                                                       for c in rep["contributions"])
    return rep
