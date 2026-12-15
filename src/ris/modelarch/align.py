"""N06 paper-to-graph alignment (P3.15): paper -> equation -> module -> operator -> source, and back.

Paper side: equations come from the arXiv LaTeX source (locator: e-print sha256, file, line range, label,
section). Passages come from the PDF text (page and quote). Graph side: modules and operators come from the
Architecture IR; source lines come from the exporter's own metadata.

A rule table (``CONCEPTS``) names DETR-family concepts. For each, it gives a cue that must occur in the paper, the
module classes that implement it and the operator types expected inside them. A concept is aligned only when both
sides are present. Otherwise it is recorded as unaligned with the reason:

* ``training_only``: matching, losses and denoising run during training and are absent from an inference export;
* ``not_in_graph``: no module of that kind exists in this implementation's export;
* ``folded_at_export``: the module exists but its operators became constants (static input shape).

Mappings are never guessed beyond the rule table. Every alignment stays ``proposed`` until a named human reviews it
(``ris-mem evidence ... --kind review``).
"""
from __future__ import annotations

import gzip
import io
import re
import tarfile
from collections import Counter

RULESET = "detr-family-concepts/2"
MAX_MEMBER, MAX_TOTAL = 5 * 2**20, 40 * 2**20

CONCEPTS: list[dict] = [
    {"id": "backbone", "name": "CNN or ViT backbone",
     "paper_cue": r"\bbackbone\b", "module_class": r"(ConvModel|ConvEncoder|Backbone|ResNetBackbone)$"},
    {"id": "positional_encoding", "name": "Positional encoding",
     "paper_cue": r"positional (encoding|embedding)s?", "module_class": r"PositionEmbedding\w*$"},
    {"id": "multi_head_attention", "name": "Multi-head attention (self and cross)",
     "paper_cue": r"multi-?head (self-)?attention|\\mathrm\{softmax\}|\\text\{softmax\}|softmax\(",
     "module_class": r"(DetrAttention|MultiheadAttention)$", "ops": ["Softmax", "MatMul"]},
    {"id": "deformable_attention", "name": "Multi-scale deformable attention",
     "paper_cue": r"deformable attention|sampling offsets?",
     "module_class": r"Multi[sS]caleDeformableAttention$", "ops": ["GridSample", "Softmax"]},
    {"id": "box_prediction", "name": "Box prediction FFN with sigmoid",
     "paper_cue": r"normali[sz]ed (center )?coordinates|\bsigmoid\b|bounding box(es)? (prediction|regression)",
     "module_class": r"(MLPPredictionHead|PredictionHead)$", "ops": ["Sigmoid", "MatMul"]},
    {"id": "hungarian_matching", "name": "Bipartite (Hungarian) matching",
     "paper_cue": r"hungarian|bipartite matching|\\argmin", "training_only": True},
    {"id": "set_loss", "name": "Set prediction loss (classification, L1, GIoU)",
     "paper_cue": r"\\mathcal\{L\}_\{?\\?(rm )?(box|iou|Hungarian|match)|generali[sz]ed iou|giou", "training_only": True},
    {"id": "denoising", "name": "(Contrastive) denoising training",
     "paper_cue": r"denois", "training_only": True},
]


# Model-specific concepts. module_class None: the implementation does not name the component, so no class is
# claimed (a reviewer may map it). config_flag: the concept is switched by a flag in the checkpoint's config.
EXTRA: dict[str, list[dict]] = {
    "deformable-detr": [
        {"id": "two_stage", "name": "Two-stage proposal generation", "paper_cue": r"two-stage", "config_flag": "two_stage",
         "module_class": r"^$"},
        {"id": "box_refinement", "name": "Iterative bounding box refinement",
         "paper_cue": r"iterative (bounding )?box refinement", "config_flag": "with_box_refine", "module_class": r"^$"},
    ],
    "rt-detr-r50vd": [
        {"id": "hybrid_encoder", "name": "Efficient hybrid encoder", "paper_cue": r"hybrid encoder",
         "module_class": r"RTDetrHybridEncoder$",
         "class_evidence": "transformers docstring of RTDetrHybridEncoder cites the paper (2304.08069)"},
        {"id": "aifi", "name": "Attention-based intra-scale feature interaction (AIFI)",
         "paper_cue": r"\bAIFI\b|intra-scale feature interaction", "module_class": None},
        {"id": "ccff", "name": "CNN-based cross-scale feature fusion (CCFF)",
         "paper_cue": r"\bCCFF\b|cross-scale feature fusion", "module_class": None},
        {"id": "query_selection", "name": "Uncertainty-minimal query selection",
         "paper_cue": r"uncertainty-minimal query selection", "module_class": None},
    ],
    "dino-4scale": [
        {"id": "mixed_query_selection", "name": "Mixed query selection", "paper_cue": r"mixed query selection",
         "module_class": None},
        {"id": "look_forward_twice", "name": "Look forward twice", "paper_cue": r"look forward twice",
         "training_only": True},
    ],
    "rf-detr-base": [
        {"id": "weight_sharing_nas", "name": "Weight-sharing neural architecture search",
         "paper_cue": r"weight-sharing|neural architecture search", "training_only": True},
        {"id": "dinov2_backbone", "name": "DINOv2 backbone", "paper_cue": r"DINOv2", "module_class": None},
    ],
}


# How paper repositories name a concept's component, per model. Each entry cites the pinned code that is its
# evidence. module_path narrows a generic class (e.g. DINO's MLP is used for both boxes and query positions).
NAMING: dict[str, dict[str, dict]] = {
    "dino-4scale": {
        "deformable_attention": {
            "module_class": r"\.MSDeformAttn$",
            "class_evidence": "IDEA-Research/DINO models/dino/ops/modules/ms_deform_attn.py defines MSDeformAttn"},
        "box_prediction": {
            "module_class": r"\.MLP$", "module_path": r"(^|\.)(bbox_embed\.\d+|enc_out_bbox_embed)$",
            "class_evidence": "IDEA-Research/DINO models/dino/dino.py builds bbox_embed from MLP(hidden_dim, "
                              "hidden_dim, 4, 3) and applies .sigmoid() to its output"},
    },
    "rf-detr-base": {
        "deformable_attention": {
            "module_class": r"\.MSDeformAttn$",
            "class_evidence": "roboflow/rf-detr src/rfdetr/models/ops/modules/ms_deform_attn.py defines MSDeformAttn"},
        "box_prediction": {
            "module_class": r"\.MLP$", "module_path": r"(^|\.)bbox_embed$",
            "class_evidence": "roboflow/rf-detr src/rfdetr/models/lwdetr.py: self.bbox_embed = MLP(hidden_dim, "
                              "hidden_dim, 4, 3)"},
        "dinov2_backbone": {
            "module_class": r"\.DinoV2$",
            "class_evidence": "roboflow/rf-detr src/rfdetr/models/backbone/dinov2.py defines DinoV2, the windowed "
                              "DINOv2 encoder"},
    },
}

# ------------------------------------------------------------------------------------------- LaTeX equations
def tex_files(blob: bytes) -> dict[str, str]:
    """``.tex`` members of an arXiv e-print, read in memory with size limits (untrusted archive, never extracted)."""
    out: dict[str, str] = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as tar:
            total = 0
            for m in tar.getmembers():
                if not m.isfile() or not m.name.endswith(".tex") or m.size > MAX_MEMBER:
                    continue
                total += m.size
                if total > MAX_TOTAL:
                    break
                f = tar.extractfile(m)
                if f is not None:
                    out[m.name] = f.read().decode("utf-8", errors="replace")
    except tarfile.ReadError:  # a single gzip-compressed .tex file
        data = gzip.decompress(blob) if blob[:2] == b"\x1f\x8b" else blob
        if len(data) <= MAX_MEMBER:
            out["main.tex"] = data.decode("utf-8", errors="replace")
    return out


_ENV = re.compile(r"\\begin\{(equation\*?|align\*?|eqnarray\*?|gather\*?|multline\*?)\}(.*?)\\end\{\1\}", re.S)
# \[ ... \] display maths; "\\[1.5mm]" (a line break with spacing) is not, so a backslash before it is excluded
_DISPLAY = re.compile(r"(?<!\\)\\\[(.*?)(?<!\\)\\\]", re.S)
# Structure that never sits inside an equation: a match containing it is a mis-paired delimiter, not maths
_NOT_MATH = re.compile(r"\\(begin\{document\}|(sub)*section\*?\{|author\{|maketitle|title\{|chapter\{)")
_SECTION = re.compile(r"\\(?:sub)*section\*?\{([^}]*)\}")
_COMMENT = re.compile(r"(?<!\\)%.*")


def _prose(tex: str) -> str:
    tex = re.sub(r"\\(cite|ref|eqref|label)\{[^}]*\}", "", tex)
    tex = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?", " ", tex)
    return re.sub(r"\s+", " ", tex.replace("{", "").replace("}", "")).strip()


def equations(files: dict[str, str], eprint_sha256: str) -> list[dict]:
    out = []
    for name, raw in sorted(files.items()):
        text = "\n".join(_COMMENT.sub("", line) for line in raw.split("\n"))  # keeps line numbers
        spans = [(m.start(), m.end(), m.group(2), m.group(1)) for m in _ENV.finditer(text)]
        spans += [(m.start(), m.end(), m.group(1), "display") for m in _DISPLAY.finditer(text)]
        prev_end = 0
        for start, end, body, env in sorted(spans):
            if _NOT_MATH.search(body) or body.count("\n") > 80:
                continue
            window_start, prev_end = max(prev_end, start - 500), end  # context belongs to this equation only
            label = re.search(r"\\label\{([^}]*)\}", body)
            sections = _SECTION.findall(text[:start])
            line = text[:start].count("\n") + 1
            out.append({
                "id": f"eq:{name}:{line}", "latex": re.sub(r"\\label\{[^}]*\}", "", body).strip()[:1500],
                "environment": env, "label": label.group(1) if label else None,
                "section": sections[-1] if sections else None,
                "context_before": _prose(text[window_start:start])[-300:],
                "context_after": _prose(text[end:end + 300])[:200],
                "locator": {"eprint_sha256": eprint_sha256, "file": name, "line_start": line,
                            "line_end": text[:end].count("\n") + 1},
            })
    return out


# ------------------------------------------------------------------------------------------- passages
def passages(pages: list[tuple[int, str]], cue: str, limit: int = 3) -> list[dict]:
    rx = re.compile(cue, re.I)
    out = []
    for page, text in pages:
        # pdfium writes a line-break soft hyphen as U+FFFE ("pre\ufffe\ndiction"): rejoin the word
        flat = re.sub(r"\s+", " ", re.sub(r"[\ufffe\u00ad]\s*", "", text))
        m = rx.search(flat)
        if m:
            out.append({"page": page, "quote": flat[max(0, m.start() - 140): m.end() + 140].strip()})
            if len(out) >= limit:
                break
    return out


# ------------------------------------------------------------------------------------------- alignment
def align(ir: dict, eqs: list[dict], pages: list[tuple[int, str]], *, model_id: str,
          config: dict | None = None) -> list[dict]:
    g = ir["graph"]
    by_module: dict[str, list[dict]] = {}
    for n in g["nodes"]:
        by_module.setdefault(n.get("module_path") or "", []).append(n)
    records = []
    config = config or {}
    for c in CONCEPTS + EXTRA.get(model_id, []):
        c = {**c, **NAMING.get(model_id, {}).get(c["id"], {})}
        rx = re.compile(c["paper_cue"], re.I)
        eq_hits = [e["id"] for e in eqs if rx.search(e["latex"]) or rx.search(e["context_before"])][:6]
        pas = passages(pages, c["paper_cue"])
        if not eq_hits and not pas:
            continue  # the paper never mentions it: nothing to align
        rec = {"id": f"aln:{model_id}:{c['id']}", "concept": c["id"], "name": c["name"], "ruleset": RULESET,
               "paper": {"equations": eq_hits, "passages": pas}, "modules": [], "operators": [],
               "operator_count": 0, "op_types": {}, "source": [], "reviewer": None}
        if c.get("training_only"):
            rec.update(status="unaligned", reason="training_only",
                       note="runs during training only; an inference export contains no operators for it")
            records.append(rec)
            continue
        if c.get("config_flag") and config.get(c["config_flag"]) is False:
            rec.update(status="unaligned", reason="disabled_in_checkpoint",
                       note=f"the checkpoint's config sets {c['config_flag']}=false")
            records.append(rec)
            continue
        if c.get("module_class") is None:
            rec.update(status="unaligned", reason="no_naming_evidence",
                       note="the implementation does not name this component; a reviewer may map it")
            records.append(rec)
            continue
        if c.get("class_evidence"):
            rec["class_evidence"] = c["class_evidence"]
        mrx = re.compile(c["module_class"])
        prx = re.compile(c["module_path"]) if c.get("module_path") else None
        mods = [m for m in g["modules"] if m.get("class") and mrx.search(m["class"])
                and (prx is None or prx.search(m["path"]))]
        # keep the outermost matches (a nested match would double count)
        paths = sorted(m["path"] for m in mods)
        outer = [p for p in paths if not any(p != q and p.startswith(q + ".") for q in paths)]
        rec["modules"] = [{"path": p, "class": next(m["class"] for m in mods if m["path"] == p)} for p in outer]
        if not outer:
            rec.update(status="unaligned", reason="not_in_graph",
                       note="no module of this kind in the exported implementation")
            records.append(rec)
            continue
        wanted = set(c.get("ops", []))
        nodes = [n for p in outer for mp, ns in by_module.items() if mp == p or mp.startswith(p + ".") for n in ns]
        hit = [n for n in nodes if not wanted or n["op_type"] in wanted]
        # one hop downstream: an expected operator applied by the parent to this module's output (DETR applies the
        # box sigmoid in DetrForObjectDetection.forward, outside bbox_predictor)
        inside = {n["id"] for n in nodes}
        produced = {o: p for p in outer for mp, ns in by_module.items() if mp == p or mp.startswith(p + ".")
                    for n in ns for o in n["outputs"]}

        def ancestor(mp: str, p: str) -> bool:  # the parent applies the op to its child's output
            return mp == "" or p.startswith(mp + ".")

        hop = [n for n in g["nodes"] if n["id"] not in inside and n["op_type"] in wanted
               and any(i in produced and ancestor(n.get("module_path") or "", produced[i]) for i in n["inputs"])]
        for n in hop:
            n.setdefault("alignment_via", {})[c["id"]] = "consumes the module output"
        hit += hop
        if not nodes:
            rec.update(status="unaligned", reason="folded_at_export",
                       note="the module exists but its operators were folded into constants at export")
            records.append(rec)
            continue
        rec["operators"] = [n["id"] for n in hit][:400]
        rec["operator_count"] = len(hit)
        rec["op_types"] = dict(Counter(n["op_type"] for n in nodes).most_common(10))
        seen, src = set(), []
        for n in hit:
            s = n.get("source")
            if s and (s["file"], s["line"]) not in seen:
                seen.add((s["file"], s["line"]))
                src.append(s)
        rec["source"] = src[:20]
        rec.update(status="proposed", reason=None, note="both sides present; awaits human review")
        records.append(rec)
    # write the links back onto the graph for navigation in both directions
    for n in g["nodes"]:
        n["alignments"] = []
    node_index = {n["id"]: n for n in g["nodes"]}
    mod_index = {m["path"]: m for m in g["modules"]}
    for r in records:
        for nid in r["operators"]:
            node_index[nid]["alignments"].append(r["id"])
        for m in r["modules"]:
            mod_index[m["path"]].setdefault("alignments", []).append(r["id"])
    return records


def conceptual(eqs: list[dict], pages: list[tuple[int, str]], *, model_id: str, extra: list[dict] | None = None) -> dict:
    """Plan C: the architecture as the paper states it, with locators. Provenance ``conceptual`` throughout."""
    concepts = []
    for c in CONCEPTS + EXTRA.get(model_id, []) + (extra or []):
        rx = re.compile(c["paper_cue"], re.I)
        eq_hits = [e["id"] for e in eqs if rx.search(e["latex"]) or rx.search(e["context_before"])][:6]
        pas = passages(pages, c["paper_cue"])
        if eq_hits or pas:
            concepts.append({"id": f"concept:{model_id}:{c['id']}", "concept": c["id"], "name": c["name"],
                             "training_only": bool(c.get("training_only")), "equations": eq_hits, "passages": pas,
                             "provenance": "conceptual"})
    return {"concepts": concepts, "ruleset": RULESET}


# ------------------------------------------------------------------------------------------- driver
def main(argv: list[str] | None = None) -> None:
    """python -m ris.modelarch.align [model_id ...]: equations from LaTeX, alignment or Plan C concepts."""
    import json
    import sys

    from ris.artifacts.store import ArtifactStore
    from ris.common.io import atomic_write_json, utc_now
    from ris.common.paths import data_dir, repo_root
    from ris.extraction.pdf_native import page_texts
    from ris.modelarch.ir import summarize
    from ris.modelarch.specs import SPECS
    from ris.sources.arxiv import ArxivClient

    argv = sys.argv[1:] if argv is None else argv
    root, data = repo_root(), data_dir()
    store = ArtifactStore(data / "artifacts")
    corpus = {p["arxiv_id"]: p for p in json.loads((root / "docs/qualification/corpus-v1.json").read_text())["development"]}
    disc = {p["arxiv_id"]: p for p in json.loads((root / "docs/qualification/model-artifacts-v1.json").read_text())["papers"]}
    reg_path = data / "models" / "registry.json"
    reg = json.loads(reg_path.read_text())
    client = ArxivClient(store=store)
    for mid in [a for a in argv if not a.startswith("-")] or list(SPECS):
        spec = SPECS[mid]
        paper = corpus[spec["arxiv_id"]]
        pages = [(pt.page, pt.text) for pt in page_texts(store.get(paper["pdf"]["sha256"]))]
        ref = client.source(paper["arxiv_id"], paper["pdf"]["version"])
        eqs = equations(tex_files(store.get(ref.sha256)), ref.sha256)
        hf = next((m for m in disc[spec["arxiv_id"]]["huggingface"] if m["id"] == spec.get("hf_repo")), {})
        entry = reg["models"][mid]
        if entry.get("ir"):
            ir_path = data / entry["ir"]
            ir = json.loads(ir_path.read_text())
            recs = align(ir, eqs, pages, model_id=mid, config=hf.get("config"))
            ir["equations"], ir["alignments"] = eqs, recs
            ir["paper_source"] = {"arxiv_id": paper["arxiv_id"], "version": paper["pdf"]["version"],
                                  "eprint_sha256": ref.sha256, "pdf_sha256": paper["pdf"]["sha256"]}
            ir["summary"] = summarize(ir)
            ir["summary"]["alignments"] = dict(Counter(r["status"] for r in recs))
            atomic_write_json(ir_path, ir)
            entry["ir_summary"] = ir["summary"]
            entry["alignment"] = ir["summary"]["alignments"]
            print(f"{mid:16} equations={len(eqs):3} alignments={dict(Counter((r['status'], r['reason']) for r in recs))}")
        else:
            concept = conceptual(eqs, pages, model_id=mid)
            doc = {"schema_version": "ris.architecture-concepts/1", "model_id": mid, "generated_utc": utc_now(),
                   "paper_source": {"arxiv_id": paper["arxiv_id"], "version": paper["pdf"]["version"],
                                    "eprint_sha256": ref.sha256, "pdf_sha256": paper["pdf"]["sha256"]},
                   "equations": eqs, **concept}
            path = data / "models" / "ir" / f"{mid}.concepts.json"
            atomic_write_json(path, doc)
            entry["concepts"] = str(path.relative_to(data))
            entry["concepts_summary"] = {"concepts": len(concept["concepts"]), "equations": len(eqs)}
            if entry.get("status") == "blocked":
                entry["plan"] = "C"
            print(f"{mid:16} equations={len(eqs):3} conceptual concepts={len(concept['concepts'])} (Plan C)")
    reg["generated_utc"] = utc_now()
    atomic_write_json(reg_path, reg)


if __name__ == "__main__":
    main()
