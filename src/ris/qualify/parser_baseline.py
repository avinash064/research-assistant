"""P0.10: document-parser baseline on the frozen development corpus.

Run: python -m ris.qualify.parser_baseline [--skip-docling]
Native (pypdfium2): every dev PDF -> page TEXT evidence; every locator re-verified against the original.
Docling: default PDF pipeline per paper; counts of tables/formulas/pictures and wall time are recorded.
These counts are descriptive. Accuracy needs the human-labelled set (P2.06).
Exit 0 iff native extraction succeeded with 100% verified locators on every dev paper (Docling outcomes are
recorded either way, per the P0.10 acceptance criteria).
"""

from __future__ import annotations

import argparse
import json
import time
import traceback

from ris.artifacts.store import ArtifactStore
from ris.common.io import atomic_write_json, utc_now
from ris.common.paths import data_dir, repo_root
from ris.contracts.models import ArtifactRef
from ris.extraction.pdf_native import extract_evidence, page_texts, verify_locator


def run_docling(pdf_path) -> dict:
    from docling.document_converter import DocumentConverter

    started = time.monotonic()
    result = DocumentConverter().convert(str(pdf_path))
    doc = result.document
    labels: dict[str, int] = {}
    for item, _level in doc.iterate_items():
        lab = str(getattr(item, "label", "unknown")).split(".")[-1].lower()
        labels[lab] = labels.get(lab, 0) + 1
    return {"status": str(result.status).split(".")[-1], "seconds": round(time.monotonic() - started, 1),
            "pages": len(doc.pages), "tables": len(doc.tables), "pictures": len(doc.pictures),
            "formulas": labels.get("formula", 0), "item_labels": dict(sorted(labels.items())),
            "markdown_chars": len(doc.export_to_markdown())}


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-docling", action="store_true")
    args = ap.parse_args(argv)
    corpus = json.loads((repo_root() / "docs" / "qualification" / "corpus-v1.json").read_text())
    store = ArtifactStore(data_dir() / "artifacts")
    rows, native_ok = [], True
    for paper in corpus["development"]:
        pdf = paper["pdf"]
        data = store.get(pdf["sha256"])
        art = ArtifactRef(sha256=pdf["sha256"], size_bytes=pdf["size_bytes"], media_type="application/pdf",
                          source_uri=pdf["source_uri"])
        t0 = time.monotonic()
        pages = page_texts(data)
        evidence = extract_evidence(data, artifact=art, paper_key=paper["paper_key"], paper_version=pdf["version"],
                                    source_uri=pdf["source_uri"])
        native_s = time.monotonic() - t0
        verified = sum(verify_locator(data, ev) for ev in evidence)
        ids_unique = len({e.evidence_id for e in evidence}) == len(evidence)
        rerun_same = [e.evidence_id for e in extract_evidence(
            data, artifact=art, paper_key=paper["paper_key"], paper_version=pdf["version"],
            source_uri=pdf["source_uri"])] == [e.evidence_id for e in evidence]
        ok = bool(evidence) and verified == len(evidence) and ids_unique and rerun_same
        native_ok &= ok
        row = {"paper_key": paper["paper_key"], "version": pdf["version"], "title": paper["title"][:60],
               "native": {"pages": len(pages), "nonempty_pages": len(evidence),
                          "chars": sum(len(e.content) for e in evidence), "seconds": round(native_s, 2),
                          "locators_verified": f"{verified}/{len(evidence)}", "deterministic_ids": rerun_same,
                          "ok": ok}}
        if not args.skip_docling:
            try:
                row["docling"] = run_docling(store.path(pdf["sha256"]))
            except Exception as exc:  # recorded, not fatal: fallback is native extraction
                row["docling"] = {"status": "ERROR", "error": f"{type(exc).__name__}: {exc}",
                                  "trace_tail": traceback.format_exc()[-1200:]}
        print(json.dumps(row))
        rows.append(row)
    report = {"run_utc": utc_now(), "corpus_id": corpus["corpus_id"], "papers": rows,
              "native_all_ok": native_ok,
              "note": "Docling counts are descriptive; accuracy requires the human-labelled set (P2.06)."}
    atomic_write_json(repo_root() / "docs" / "experiments" / "parser-baseline-v1.json", report)
    print(f"native extraction ok on {sum(r['native']['ok'] for r in rows)}/{len(rows)} dev papers")
    raise SystemExit(0 if native_ok else 1)


if __name__ == "__main__":
    main()
