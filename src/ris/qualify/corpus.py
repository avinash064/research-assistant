"""P0.09: establish and freeze the development and held-out corpora (Modern Transformer-Based Object Detection).

Run: python -m ris.qualify.corpus
Every identifier is verified against the live arXiv API. An entry is accepted only if the returned title
contains the expected distinctive phrase, so nothing is assumed. RF-DETR has no pre-assigned id; it is
resolved by title search and accepted only on an unambiguous match. Dev-set PDFs are downloaded at their
latest version, hashed and recorded. Writes docs/qualification/corpus-v1.json and exits 0 iff every entry
verified and the sets are disjoint.
"""

from __future__ import annotations

import json
import sys

from ris.artifacts.store import ArtifactStore
from ris.common.io import atomic_write_json, utc_now
from ris.common.paths import data_dir, repo_root
from ris.sources.arxiv import ArxivClient

# (arxiv id or None, expected title phrase, chapter hint)
DEV = [
    ("2005.12872", "End-to-End Object Detection with Transformers", "DETR"),
    ("2010.04159", "Deformable DETR", "Deformable DETR"),
    ("2203.03605", "DINO: DETR with Improved DeNoising Anchor Boxes", "DINO and denoising"),
    ("2304.08069", "DETRs Beat YOLOs on Real-time Object Detection", "RT-DETR / efficient detectors"),
    (None, "RF-DETR: Neural Architecture Search for Real-Time Detection Transformers",
     "RF-DETR and foundation-model backbones"),
]
HELD_OUT = [
    ("1706.03762", "Attention Is All You Need", "attention foundations"),
    ("2108.06152", "Conditional DETR", "query design"),
    ("2201.12329", "DAB-DETR", "anchor queries"),
    ("2203.01305", "DN-DETR", "denoising"),
    ("2207.13080", "Hybrid Matching", "one-to-many matching"),
    ("2207.13085", "Group DETR", "one-to-many matching"),
    ("2211.12860", "Collaborative Hybrid Assignments", "Co-DETR"),
    ("2410.13842", "D-FINE", "real-time refinement"),
]


def main() -> None:
    store = ArtifactStore(data_dir() / "artifacts")
    client = ArxivClient(store=store)
    problems: list[str] = []

    rf_hits = [e for e in client.search('ti:"RF-DETR"', max_results=10) if "rf-detr" in e.title.lower()]
    print(f"RF-DETR title search: {[(e.arxiv.base, e.title) for e in rf_hits]}")
    rf_id = None
    # Accept only the method-defining paper: title must start with the full expected title (application
    # papers that merely use RF-DETR, e.g. "RF-DETR for Robust Mitotic Figure Detection", are rejected).
    rf_title = next(phrase for pid, phrase, _ in DEV if pid is None).lower()
    exact = [e for e in rf_hits if e.title.lower().startswith(rf_title)]
    if len(exact) == 1:
        rf_id = exact[0].arxiv.base
    else:
        problems.append(f"RF-DETR not resolved unambiguously ({len(exact)} title matches); excluded, not guessed")

    def verify(spec: list[tuple], label: str, download: bool) -> list[dict]:
        resolved = [(rf_id if pid is None else pid, phrase, hint) for pid, phrase, hint in spec]
        resolved = [r for r in resolved if r[0]]
        entries, snap = client.metadata([r[0] for r in resolved])
        by_id = {e.arxiv.base: e for e in entries}
        out = []
        for pid, phrase, hint in resolved:
            e = by_id[pid]
            ok = phrase.lower() in e.title.lower()
            if not ok:
                problems.append(f"{label} {pid}: title {e.title!r} lacks expected phrase {phrase!r}")
            rec = {"paper_key": e.arxiv.paper_key, "arxiv_id": pid, "latest_version": e.latest_version,
                   "title": e.title, "first_author": e.authors[0] if e.authors else None,
                   "published": e.published.date().isoformat(), "primary_category": e.primary_category,
                   "chapter_hint": hint, "title_verified": ok, "metadata_snapshot_sha256": snap.sha256 if snap else None}
            if download and ok:
                ref = client.pdf(pid, e.latest_version)
                rec["pdf"] = {"version": e.latest_version, "sha256": ref.sha256, "size_bytes": ref.size_bytes,
                              "source_uri": ref.source_uri}
            print(f"{label:8} {'OK ' if ok else 'BAD'} {pid}v{e.latest_version} {e.title[:70]}"
                  + (f"  pdf {rec['pdf']['sha256'][:12]} {rec['pdf']['size_bytes']}B" if "pdf" in rec else ""))
            out.append(rec)
        return out

    dev = verify(DEV, "dev", download=True)
    held = verify(HELD_OUT, "heldout", download=False)
    overlap = {d["paper_key"] for d in dev} & {h["paper_key"] for h in held}
    if overlap:
        problems.append(f"dev/held-out overlap: {sorted(overlap)}")
    manifest = {
        "corpus_id": "transformer-detection-v1",
        "frozen_utc": utc_now(),
        "domain": "Modern Transformer-Based Object Detection",
        "policy": "dev = 5-paper development subset; held_out = disjoint evaluation set, never used for tuning. "
                  "Versions frozen at latest-as-of-freeze; PDFs content-addressed in $RIS_DATA_DIR/artifacts.",
        "development": dev,
        "held_out": held,
        "problems": problems,
    }
    atomic_write_json(repo_root() / "docs" / "qualification" / "corpus-v1.json", manifest)
    print(json.dumps({"dev": len(dev), "held_out": len(held), "problems": problems}, indent=2))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
