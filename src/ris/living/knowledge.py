"""Disposable, deterministic typed projection over RIS evidence, paper figures and exported graphs."""

import json
import re
from collections import Counter

from ris.artifacts.store import ArtifactStore
from ris.common.io import atomic_write_json, sha256_file
from ris.common.paths import data_dir, repo_root
from ris.contracts.models import ArtifactRef, FigureRecord
from ris.extraction.pdf_native import extract_evidence
from ris.modelarch.book import ORDER
from ris.modelarch.specs import SPECS

CONCEPTS = {
    "set prediction": (
        "set prediction|set of predictions",
        "A detector returns an unordered collection of boxes and labels. Permuting the predictions leaves the scene unchanged.",
    ),
    "backbone": (
        "backbone",
        "A visual backbone turns pixels into spatial feature maps. Each location summarizes a receptive field. Downsampling reduces the token count but also removes spatial detail.",
    ),
    "position": (
        "positional encod|position embedding",
        "Attention can mix tokens regardless of their order. Position features let two similar patches contribute different location information.",
    ),
    "dense attention": (
        "self.attention|multi.head attention",
        "Dense self-attention compares every token with every other token. Doubling both spatial dimensions gives four times as many tokens and sixteen times as many pairwise scores.",
    ),
    "multi-scale features": (
        "multi.scale",
        "A coarse map represents wide context while a fine map preserves small structures. Keeping a separate coordinate system for each level makes sampling across resolutions possible.",
    ),
    "deformable attention": (
        "deformable attention",
        "A query predicts offsets and weights around a reference point. Sampling a small set of locations per level limits how many feature values each query reads.",
    ),
    "object queries": (
        "object quer|detection quer",
        "A query is a prediction slot. The decoder updates its state from the image and other queries. A slot may predict no object.",
    ),
    "matching": (
        "hungarian|bipartite matching",
        "One-to-one matching assigns each labeled object to a distinct slot. A duplicate prediction cannot claim the same target a second time.",
    ),
    "losses": (
        "giou|box loss|set loss",
        "Classification penalizes incorrect labels. Coordinate error and overlap terms constrain matched boxes. Their relative weights change the optimization problem.",
    ),
    "denoising": (
        "denoising",
        "Perturbed targets create training examples with known correspondences. Isolating them prevents the inference queries from reading the answers.",
    ),
    "refinement": (
        "box refinement|box prediction|box update",
        "A later layer can predict a correction to an earlier box. The choice of gradient path determines which earlier predictions receive credit.",
    ),
    "efficient encoding": (
        "hybrid encoder|cross.scale feature fusion",
        "An encoder can reserve expensive token interactions for coarse features and use a separate path to fuse scales.",
    ),
    "foundation backbones": (
        "dinov2|foundation model|pre.trained vit",
        "Pretraining changes the starting visual representation. An architecture comparison must also account for the pretraining data and fine-tuning schedule.",
    ),
    "training and inference": (
        "inference",
        "Matching and target-dependent losses require labels during training. A prediction graph can omit those operations while retaining learned decoder weights.",
    ),
}
TYPES = {
    "Paper",
    "ResearchField",
    "Method",
    "Concept",
    "Equation",
    "Module",
    "Operator",
    "Figure",
    "Symbol",
    "Dataset",
    "Experiment",
    "Claim",
    "Chapter",
}


def build(data):
    papers = json.loads(
        (repo_root() / "docs/qualification/corpus-v1.json").read_text()
    )["development"]
    reg = json.loads((data / "models/registry.json").read_text())["models"]
    store = ArtifactStore(data / "artifacts")
    nodes, edges, evidence, audit = {}, [], {}, []

    def node(kind, key, **props):
        if kind not in TYPES:
            raise ValueError(kind)
        uid = kind + ":" + str(key)
        nodes[uid] = {"type": kind, **props}
        return uid

    def link(a, b, rel, source, state="verified"):
        if (
            not source
            or a not in nodes
            or b not in nodes
            or state not in {"verified", "proposed", "rejected"}
        ):
            raise ValueError((a, b, state))
        edges.append(
            dict(subject=a, object=b, relation=rel, source=source, state=state)
        )

    for mid in ORDER:
        aid = SPECS[mid]["arxiv_id"]
        paper = next(p for p in papers if p["arxiv_id"] == aid)
        pdf = paper["pdf"]
        art = ArtifactRef(
            sha256=pdf["sha256"],
            size_bytes=pdf["size_bytes"],
            media_type="application/pdf",
        )
        pages = extract_evidence(
            store.get(art.sha256),
            artifact=art,
            paper_key=paper["paper_key"],
            paper_version=pdf["version"],
            source_uri=pdf["source_uri"],
        )
        for e in pages:
            evidence[e.evidence_id] = e.model_dump(mode="json")
        p = node("Paper", mid, title=paper["title"], version=pdf["version"], aid=aid)
        method = node("Method", mid, label=reg[mid]["label"])
        link(p, method, "describes", pages[0].evidence_id, "proposed")
        link(
            p,
            node("ResearchField", "Computer Vision"),
            "in_field",
            pages[0].evidence_id,
            "proposed",
        )
        for concept, (pattern, _) in CONCEPTS.items():
            ev = next((e for e in pages if re.search(pattern, e.content, re.I)), None)
            if ev:
                key = node("Concept", concept)
                link(p, key, "mentions", ev.evidence_id, "proposed")
                link(
                    node("Chapter", "foundations"),
                    key,
                    "explains",
                    ev.evidence_id,
                    "proposed",
                )
        for ev in pages:
            if not re.search(r"\bCOCO\b", ev.content):
                continue
            dataset = node("Dataset", "COCO")
            link(p, dataset, "mentions", ev.evidence_id)
            sentence = next(
                (
                    s
                    for s in re.split(r"(?<=[.!?])\s+", ev.content)
                    if s.count("\n") <= 4
                    and "COCO" in s
                    and "AP" in s
                    and re.search(r"\d+\.\d+", s)
                    and len(s) < 450
                ),
                None,
            )
            if sentence:
                claim = node(
                    "Claim",
                    ev.evidence_id,
                    text=sentence,
                    status="AUTHOR_REPORTED_RESULT",
                )
                exp = node("Experiment", mid + ":" + str(ev.locator.page))
                link(exp, claim, "reports", ev.evidence_id, "proposed")
                link(exp, dataset, "uses", ev.evidence_id, "proposed")
                link(p, exp, "describes", ev.evidence_id, "proposed")
                break
        path = data / reg[mid]["ir"]
        ir = json.loads(path.read_text())
        origin = ir["ir_id"] + "@" + sha256_file(path)
        for eq in ir["equations"]:
            link(
                p,
                node(
                    "Equation",
                    mid + ":" + eq["id"],
                    locator=eq["locator"],
                    latex=eq["latex"],
                ),
                "contains",
                origin + "#" + eq["id"],
            )
        mods = {
            m["path"]: node("Module", mid + ":" + m["path"], label=m.get("class"))
            for m in ir["graph"]["modules"]
        }
        ops = {}
        for mod in mods.values():
            link(method, mod, "exported_module", origin)
        for n in ir["graph"]["nodes"]:
            op = ops[n["id"]] = node(
                "Operator",
                mid + ":" + n["id"],
                op=n["op_type"],
                provenance=n.get("provenance"),
            )
            link(
                mods.get(n.get("module_path"), method),
                op,
                "exports",
                origin + "#" + n["id"],
            )
        for a in ir["alignments"]:
            if a["status"] == "unaligned":
                audit.append([mid, a["id"], "unaligned", a.get("reason")])
                continue
            ok = all(o in ops for o in a["operators"]) and all(
                m["path"] in mods for m in a["modules"]
            )
            audit.append([mid, a["id"], a["status"], ok, len(a["source"])])
            if not ok:
                raise ValueError(a["id"])
            concept = node("Concept", a["concept"].replace("_", " "))
            src = origin + "#" + a["id"]
            link(method, concept, "candidate_component", src, a["status"])
            for eid in a["paper"]["equations"]:
                eq = "Equation:" + mid + ":" + eid
                if eq in nodes:
                    link(concept, eq, "expressed_by", src, a["status"])
            for m in a["modules"]:
                link(concept, mods[m["path"]], "aligned_to", src, a["status"])
            for s in a["source"]:
                sym = node(
                    "Symbol",
                    f"{s['repository']}@{s['revision']}:{s['file']}:{s['line']}",
                    label=s.get("symbol"),
                )
                link(concept, sym, "implemented_by", src, a["status"])
        file = data / "figures" / (aid + ".json")
        for r in json.loads(file.read_text())["records"]:
            FigureRecord.model_validate(r)
            fig = node(
                "Figure", r["figure_id"], sha256=r["display"]["sha256"], page=r["page"]
            )
            loc = sha256_file(file) + "#" + r["figure_id"]
            link(p, fig, "includes", loc)
            for ref in r["architecture_ir_refs"] or []:
                if (
                    ref["ir_id"] != ir["ir_id"]
                    or ref["evidence"]["caption_phrase"] not in r["caption"]
                ):
                    raise ValueError(loc)
                audit.append(
                    [
                        mid,
                        r["figure_id"],
                        ref["concept"],
                        ref["state"],
                        ref["evidence"]["caption_phrase"],
                    ]
                )
                for m in ref["modules"]:
                    link(
                        fig,
                        mods[m],
                        "illustrates",
                        loc + "|" + origin + "#" + ref["alignment_id"],
                        ref["state"],
                    )
                for op in ref["operators"]:
                    link(
                        fig,
                        ops[op],
                        "illustrates",
                        loc + "|" + origin + "#" + ref["alignment_id"],
                        ref["state"],
                    )
    for concept, prereqs in {
        "matching": ["set prediction"],
        "losses": ["matching"],
        "refinement": ["object queries"],
        "deformable attention": ["multi-scale features", "dense attention", "position"],
        "denoising": ["matching", "object queries"],
        "efficient encoding": ["multi-scale features"],
        "foundation backbones": ["backbone"],
    }.items():
        ev = next(
            (
                e["source"]
                for e in edges
                if e["relation"] == "mentions" and e["object"] == "Concept:" + concept
            ),
            None,
        )
        if ev:
            for req in prereqs:
                if "Concept:" + req in nodes:
                    link(
                        "Concept:" + concept,
                        "Concept:" + req,
                        "prerequisite",
                        ev,
                        "proposed",
                    )
    graph = dict(
        schema_version="1.0", nodes=nodes, edges=edges, evidence=evidence, audit=audit
    )
    atomic_write_json(data / "knowledge/detectors.json", graph)
    print(
        dict(Counter(n["type"] for n in nodes.values())),
        len(edges),
        "edges",
        len(evidence),
        "page records",
    )
    return graph


if __name__ == "__main__":
    g = build(data_dir())
    print(*g["audit"], sep="\n")
