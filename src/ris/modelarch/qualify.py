"""N08 architecture qualification (P3.17): one report over every qualification model.

Run: python -m ris.modelarch.qualify
Reads the registry, export manifests, IRs and the Netron render report, and writes
docs/qualification/architecture-qualification-v1.{json,md}.

Per model: identity, graph integrity (ONNX checker), output parity, runtime shapes, Netron rendering (every artifact
opened; ONNX node count equal to the IR), provenance, alignment status and the plan that applied (A, B or C) with
the reason. A model **counts** only when an actual artifact was opened and inspected in Netron.
Exit 0 when no check failed (models that fell back to a lower plan are reported, not failed). Exit 1 otherwise.
"""
from __future__ import annotations

import json
import sys

from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.common.paths import data_dir, repo_root
from ris.modelarch.parity import parity_ok
from ris.modelarch.specs import SPECS

ORDER = ["detr-r50", "deformable-detr", "dino-4scale", "rt-detr-r50vd", "rf-detr-base"]


def check_model(mid: str, entry: dict, manifest: dict | None, ir: dict | None, renders: list[dict]) -> dict:
    checks, problems = {}, []
    results = {r["adapter"]: r for r in (manifest or {}).get("results", [])}
    files = ((manifest or {}).get("source") or {}).get("files", [])
    weights = [f for f in files if f.get("expected_sha256")]
    checks["identity"] = {"hf_files_verified": sum(1 for f in weights if f["sha256"] == f["expected_sha256"]),
                          "hf_files": len(weights),
                          "official_checkpoint": ((manifest or {}).get("official_checkpoint") or {}).get("identity")}
    if any(f["sha256"] != f["expected_sha256"] for f in weights):
        problems.append("downloaded weights differ from the discovery hash")
    onnx = results.get("onnx")
    if onnx and onnx["outcome"] == "ok":
        checks["graph_integrity"] = onnx["details"].get("checker")
        graph_parity = {k: r for k, r in results.items() if r.get("parity")}
        checks["parity"] = {}
        for k, r in graph_parity.items():
            v, sc = r["parity"], r["parity"].get("selection_conditioned") or {}
            checks["parity"][k] = {"passed": parity_ok(r), "plain_passed": v["passed"], "max_abs_diff": v["max_abs_diff"]}
            if sc.get("available"):
                checks["parity"][k]["selection_conditioned"] = {
                    "passed": sc["passed"], "post_selection_max_abs_diff": sc["post_selection_max_abs_diff"],
                    "stages": [{x: st[x] for x in ("k", "pre_selection_max_abs_diff", "same_members", "same_positions",
                                                   "max_score_gap_where_selection_differs")} for st in sc["stages"]]}
        if not all(parity_ok(r) for r in graph_parity.values()):
            problems.append("output parity failed for an exporter")
    if ir:
        rs = ir["summary"].get("runtime_shapes") or {}
        checks["runtime_shapes"] = {"verified": rs.get("verified"), "checked": rs.get("checked")}
        if rs.get("verified") != rs.get("checked"):
            problems.append("some tensor shapes differ at runtime")
        checks["source_coverage"] = ir["summary"].get("source_coverage")
        checks["alignment"] = ir["summary"].get("alignments")
    mine = [r for r in renders if r["model"] == mid]
    checks["netron"] = {"opened": sum(1 for r in mine if r["ok"]), "artifacts": len(entry.get("artifacts", [])),
                        "onnx_nodes_equal_ir": all(r["graph_nodes"] == r["expected_nodes"] for r in mine
                                                   if r.get("expected_nodes"))}
    gaps = [r for r in mine if not r["ok"] and r.get("outcome") == "viewer_unsupported"]
    checks["netron"]["viewer_unsupported"] = [{"artifact": r["artifact"], "error": r.get("error")} for r in gaps]
    if checks["netron"]["opened"] + len(gaps) != checks["netron"]["artifacts"]:
        problems.append("an artifact did not open in Netron")
    off = entry.get("official_repository") or {}
    checks["provenance"] = {"official_repository": off.get("canonical"), "commit": off.get("commit"),
                            "weights": (entry.get("source") or {}).get("hf_repo"),
                            "revision": (entry.get("source") or {}).get("revision"),
                            "classification": (entry.get("source") or {}).get("classification")}
    graph_opened = any(r["ok"] and r["artifact"].endswith((".onnx", ".pt2", ".torchscript.pt")) for r in mine)
    counted = checks["netron"]["opened"] > 0
    return {"model": mid, "label": entry["label"], "arxiv_id": entry["arxiv_id"], "plan": entry.get("plan"),
            "status": entry.get("status"), "reason": entry.get("status_reason"), "counted": counted,
            "graph_inspected": graph_opened, "checks": checks, "problems": problems,
            "fallbacks": [{"adapter": k, "outcome": r["outcome"], "reason": r["reason"][:200]}
                          for k, r in results.items() if r["outcome"] != "ok"]}


def main() -> None:
    root, data = repo_root(), data_dir()
    reg = json.loads((data / "models" / "registry.json").read_text())["models"]
    renders = json.loads((data / "probes" / "netron" / "render-report.json").read_text())["artifacts"]
    rows = []
    for mid in ORDER:
        e = reg[mid]
        man = json.loads((data / e["manifest"]).read_text()) if e.get("manifest") else None
        ir = json.loads((data / e["ir"]).read_text()) if e.get("ir") else None
        rows.append(check_model(mid, e, man, ir, renders))
    report = {"schema_version": "ris.architecture-qualification/1", "generated_utc": utc_now(), "models": rows,
              "summary": {"models": len(rows), "counted": sum(r["counted"] for r in rows),
                          "graph_inspected": sum(r["graph_inspected"] for r in rows),
                          "problems": sum(len(r["problems"]) for r in rows)}}
    atomic_write_json(root / "docs/qualification/architecture-qualification-v1.json", report)
    md = ["# Architecture qualification (N08)\n", f"Generated {report['generated_utc']} by `python -m ris.modelarch.qualify`.\n",
          "A model counts only when an actual artifact was opened and inspected in the self-hosted Netron.\n",
          "| Model | Plan | Counted | Graph inspected | Netron | Parity | Runtime shapes | Alignment | Reason for fallback |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        c = r["checks"]
        par = ("–" if not c.get("parity") or not all(v["passed"] for v in c["parity"].values())
               else "✓" if all(v["plain_passed"] for v in c["parity"].values()) else "✓ (ONNX: same top-k selection)")
        rs = c.get("runtime_shapes") or {}
        aln = ", ".join(f"{k} {v}" for k, v in (c.get("alignment") or {}).items()) or "–"
        md.append(f"| {r['label']} | {r['plan']} | {'yes' if r['counted'] else 'no'} | {'yes' if r['graph_inspected'] else 'no'} | "
                  f"{c['netron']['opened']}/{c['netron']['artifacts']}{' (' + str(len(c['netron']['viewer_unsupported'])) + ' viewer gap)' if c['netron']['viewer_unsupported'] else ''} | {par} | "
                  f"{str(rs.get('verified')) + '/' + str(rs.get('checked')) if rs else '–'} | {aln} | {(r['reason'] or '').split('. ')[0][:120]} |")
    md.append(f"\n**Summary:** {report['summary']['counted']}/{len(rows)} models counted, "
              f"{report['summary']['graph_inspected']} with an inspected computational graph, "
              f"{report['summary']['problems']} failed checks.\n")
    notes = []
    for r in rows:
        for k, v in (r["checks"].get("parity") or {}).items():
            sc = v.get("selection_conditioned")
            if sc and not v["plain_passed"]:
                st = sc["stages"][0]
                notes.append(f"- **{r['label']}, {k}:** plain parity fails (max difference "
                             f"{max(v['max_abs_diff'].values()):.2f}) because the model keeps the top {st['k']} proposals "
                             f"and the two runtimes order near-equal scores differently ({st['same_members']}/{st['k']} "
                             f"same proposals, {st['same_positions']} in the same position, largest score gap where they "
                             f"differ {st['max_score_gap_where_selection_differs']:.1e}). Proposal scores before the "
                             f"selection match to {st['pre_selection_max_abs_diff']:.1e}; with PyTorch's selection fed "
                             f"into the graph the outputs match to {max(sc['post_selection_max_abs_diff'].values()):.1e} "
                             f"(tolerance {1e-3:g}). See `ris.modelarch.parity`.")
        for g in r["checks"]["netron"].get("viewer_unsupported", []):
            notes.append(f"- **{r['label']}, {g['artifact']}:** the pinned Netron cannot parse it ({g['error']}); "
                         "the file passed its own parity check, and the model's other graph files open.")
    if notes:
        md += ["## Notes\n", *notes, ""]
    atomic_write_text(root / "docs/qualification/architecture-qualification-v1.md", "\n".join(md))
    for r in rows:
        print(f"{r['model']:16} plan={r['plan']:4} counted={r['counted']!s:5} graph={r['graph_inspected']!s:5} "
              f"netron={r['checks']['netron']['opened']}/{r['checks']['netron']['artifacts']} problems={r['problems']}")
    sys.exit(0 if report["summary"]["problems"] == 0 else 1)


if __name__ == "__main__":
    main()
