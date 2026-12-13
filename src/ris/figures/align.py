"""F06 paper-to-figure-to-graph alignment (P2.14).

Run: python -m ris.figures.align

Chain: paper section -> original figure -> architecture concept -> equation -> IR module and operators -> source.

* A figure links to a concept only when its **author caption** matches the concept's paper cue (the same rule table
  as the paper-to-graph alignment, ``ris.modelarch.align``). The caption phrase is kept as the evidence.
* The concept's own alignment record in the model's IR supplies the graph side: modules, operator ids (the ONNX
  node names Netron shows), equations and source lines, each with that record's status.
* Every figure link is ``proposed``. Matching words never make a link ``verified``; only a named reviewer can, via
  ``$RIS_DATA_DIR/figures/reviews.json`` (``{"<figure_id>|<concept>": {"state": "verified"|"rejected",
  "reviewer": "<name>", "utc": "..."}}``), which this module reads and never writes.
* Links are many-to-many: one figure can show several concepts, and one concept appears in several figures.
"""
from __future__ import annotations

import json
import re
import sys

from ris.common.io import atomic_write_json, utc_now
from ris.common.paths import data_dir
from ris.modelarch.align import CONCEPTS, EXTRA, NAMING
from ris.modelarch.specs import SPECS

LINKABLE = {"architecture", "module", "methodology", "attention_visualization", "workflow", "math_illustration"}


def concepts_for(model_id: str) -> list[dict]:
    return [{**c, **NAMING.get(model_id, {}).get(c["id"], {})} for c in CONCEPTS + EXTRA.get(model_id, [])]


def link_figure(rec: dict, model_id: str | None, ir: dict | None, reviews: dict) -> dict:
    caption = re.sub(r"^\s*(Fig\.|Figure)\s*\w+\s*[.:]?", "", rec.get("caption") or "")
    if rec["category"] not in LINKABLE or not caption:
        return {"architecture_ir_refs": None, "netron_operator_ids": None, "source_code_refs": None,
                "related_equations": None}
    by_concept = {a["concept"]: a for a in (ir or {}).get("alignments", [])}
    eqs = {e["id"]: e for e in (ir or {}).get("equations", [])}
    links, ops, srcs, eq_ids = [], [], [], []
    for c in concepts_for(model_id) if model_id else []:
        m = re.search(c["paper_cue"], caption, re.I)
        if not m:
            continue
        aln = by_concept.get(c["id"])
        if not aln or aln["status"] in {"unaligned", "rejected"} or not ir.get("ir_id"):
            continue
        modules = [item["path"] for item in aln.get("modules", []) if item.get("path")]
        operators = aln.get("operators", [])
        if not modules and not operators:
            continue
        key = f"{rec['figure_id']}|{c['id']}"
        review = reviews.get(key) or {}
        if (not isinstance(review, dict) or review.get("state") not in ("verified", "rejected")
                or not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip()):
            review = {}
        link = {"concept": c["id"], "name": c["name"], "state": review.get("state", "proposed"),
                "reviewer": review.get("reviewer"), "reviewed_utc": review.get("utc"), "evidence": {"caption_phrase": m.group(0)},
                "model_id": model_id, "ir_id": ir["ir_id"],
                "alignment_id": aln["id"],
                "graph_status": aln["status"],
                "graph_reason": aln.get("reason"),
                "modules": modules, "operators": operators[:40],
                "operator_count": aln.get("operator_count", 0),
                "equations": aln.get("paper", {}).get("equations", [])}
        links.append(link)
        if link["state"] == "rejected":
            continue
        ops += link["operators"]
        srcs += [{**s, "concept": c["id"]} for s in aln.get("source", [])[:6]]
        eq_ids += [e for e in link["equations"] if e in eqs]
    seen = set()
    srcs = [s for s in srcs if not ((s["file"], s["line"]) in seen or seen.add((s["file"], s["line"])))]
    return {"architecture_ir_refs": links or None, "netron_operator_ids": sorted(set(ops)) or None,
            "source_code_refs": srcs or None, "related_equations": sorted(set(eq_ids)) or None}


def main(argv: list[str] | None = None) -> None:
    data = data_dir()
    reviews_path = data / "figures" / "reviews.json"
    reviews = json.loads(reviews_path.read_text()) if reviews_path.exists() else {}
    by_paper = {s["arxiv_id"]: mid for mid, s in SPECS.items()}
    reg = json.loads((data / "models" / "registry.json").read_text())["models"]
    for path in sorted((data / "figures").glob("*.json")):
        if not re.fullmatch(r"\d{4}\.\d{4,5}", path.stem):
            continue
        doc = json.loads(path.read_text())
        mid = by_paper.get(doc["summary"]["arxiv_id"])
        ir = json.loads((data / reg[mid]["ir"]).read_text()) if mid and reg.get(mid, {}).get("ir") else None
        n_links = 0
        for rec in doc["records"]:
            upd = link_figure(rec, mid, ir, reviews)
            rec.update(upd)
            rec["unresolved"] = [k for k in rec["unresolved"] if k not in upd] + [k for k, v in upd.items() if v is None]
            n_links += len(upd["architecture_ir_refs"] or [])
        doc["alignment"] = {"generated_utc": utc_now(), "model_id": mid, "ruleset": "detr-family-concepts/2",
                            "links": n_links, "states": "proposed until a named reviewer verifies or rejects"}
        atomic_write_json(path, doc)
        print(f"{doc['summary']['arxiv_id']:11} model={mid or '-':16} figure-to-graph links={n_links}")


if __name__ == "__main__":
    main(sys.argv[1:])
