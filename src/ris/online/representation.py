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

import re

from ris.online.sections import Parsed

EXTRACTOR = "ris.online.representation@2"  # @2: sentence ends no longer split decimals
CUES = {
    "problem": r"\b(however|challeng\w*|problem\w*|bottleneck\w*|limited|lack\w*|struggl\w*|costly|expensive|difficult|"
               r"inefficien\w*|fail\w*|suffer\w*|remains? (an )?open)\b",
    "contribution": r"\b(we (propose|present|introduce|develop|design|show|demonstrate|find|release)|this (paper|work) "
                    r"(proposes|presents|introduces)|in this (paper|work)|our (method|approach|model|contributions?))\b",
    "result": r"(\d+(\.\d+)?\s?(%|x|×|points?|pp)\b|\b(outperform\w*|improv\w*|state-of-the-art|sota|faster|speedup|"
              r"reduc\w*|accuracy|top-1|mAP|AP|BLEU|F1|perplexity|error rate)\b)",
    "limitation": r"\b(limitation\w*|future work|do(es)? not (handle|address|scale|generali[sz]e)|cannot|is restricted|"
                  r"remains? (challenging|unclear)|we leave)\b",
}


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


def build(parsed: Parsed, *, title: str, abstract: str | None = None) -> dict:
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
        "implementation": [{"url": u, "status": "linked_in_paper"} for u in parsed.links],
        "sections": [{"ord": s.ord, "kind": s.kind, "title": s.title, "chars": len(s.text)} for s in parsed.sections],
        "license_url": parsed.license_url, "text_retained": parsed.retained,
    }
    if not rep["contributions"] and abstract:  # fall back to the abstract's first sentences, still quoted
        rep["contributions"] = [{"text": s, "section": "Abstract", "section_kind": "abstract",
                                 "locator": {"source": "metadata", "sentence_span": [a, b]}, "status": "author_reported"}
                                for a, b, s in sentences(abstract)[:2]]
    rep["unknown"] = [k for k in ("problem", "contributions", "methods", "results", "limitations", "equations",
                                  "figures", "implementation") if not rep[k]]
    rep["claims"] = [{"text": c["text"], "status": "author_reported", "locator": c["locator"]}
                     for c in rep["contributions"] + rep["results"]]
    return rep
