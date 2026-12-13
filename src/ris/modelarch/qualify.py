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
        graph_parity = {k: r["parity"] for k, r in results.items() if r.get("parity")}
        checks["parity"] = {k: {"passed": v["passed"], "max_abs_diff": v["max_abs_diff"]} for k, v in graph_parity.items()}
        if not all(v["passed"] for v in graph_parity.values()):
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
    if checks["netron"]["opened"] != checks["netron"]["artifacts"]:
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
        par = "✓" if c.get("parity") and all(v["passed"] for v in c["parity"].values()) else "–"
        rs = c.get("runtime_shapes") or {}
        aln = ", ".join(f"{k} {v}" for k, v in (c.get("alignment") or {}).items()) or "–"
        md.append(f"| {r['label']} | {r['plan']} | {'yes' if r['counted'] else 'no'} | {'yes' if r['graph_inspected'] else 'no'} | "
                  f"{c['netron']['opened']}/{c['netron']['artifacts']} | {par} | "
                  f"{str(rs.get('verified')) + '/' + str(rs.get('checked')) if rs else '–'} | {aln} | {(r['reason'] or '').split('. ')[0][:120]} |")
    md.append(f"\n**Summary:** {report['summary']['counted']}/{len(rows)} models counted, "
              f"{report['summary']['graph_inspected']} with an inspected computational graph, "
              f"{report['summary']['problems']} failed checks.\n")
    atomic_write_text(root / "docs/qualification/architecture-qualification-v1.md", "\n".join(md))
    for r in rows:
        print(f"{r['model']:16} plan={r['plan']:4} counted={r['counted']!s:5} graph={r['graph_inspected']!s:5} "
              f"netron={r['checks']['netron']['opened']}/{r['checks']['netron']['artifacts']} problems={r['problems']}")
    sys.exit(0 if report["summary"]["problems"] == 0 else 1)


if __name__ == "__main__":
    main()
