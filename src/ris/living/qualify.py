"""Recheck local artifacts and PDF locations without inferring scientific validity."""

import json
import re
import sys
from collections import Counter

from ris.common.io import sha256_file
from ris.common.paths import data_dir
from ris.contracts.models import Evidence
from ris.living.discovery import Preferences, feed, snapshot
from ris.living.illustrate import verify
from ris.living.knowledge import CONCEPTS
from ris.living.updates import chapters


def check(job):
    data = data_dir()
    folder = data / "editions" / job
    s = folder / "source"
    plan = json.loads((folder / "plan.json").read_text())
    manifest = json.loads((folder / "manifest.json").read_text())
    assert chapters(s) == manifest["chapters"]
    for item in manifest["outputs"].values():
        assert sha256_file(folder / item["file"]) == item["sha256"]
    g = json.loads((data / "knowledge/detectors.json").read_text())
    for edge in g["edges"]:
        assert (
            edge["object"] in g["nodes"]
            and edge["subject"] in g["nodes"]
            and edge["source"]
        )
        assert edge["state"] in ("verified", "proposed", "rejected")
    for ev in g["evidence"].values():
        Evidence.model_validate(ev)
    print(Counter(n["type"] for n in g["nodes"].values()))
    for name, ids in plan["concept_evidence"].items():
        for eid in ids:
            ev = g["evidence"][eid]
            assert re.search(CONCEPTS[name][0], ev["content"], re.I)
            assert (
                ev["source_uri"] + "#page=" + str(ev["locator"]["page"])
                in (s / "foundations.qmd").read_text()
            )
    assert len(plan["concept_evidence"]) == 14
    assets = list((s / "figures").glob("fig-paper-*"))
    assert len(assets) == 44
    verify(s, assets)
    for path in assets:
        assert sha256_file(path) == sha256_file(s / "_book/figures" / path.name)
    assert len(list((s / "figures").glob("*-stages.svg"))) == 5
    for mid in plan["selection"]["papers"]:
        text = (s / (mid + ".qmd")).read_text()
        assert "/netron/index.html" in text
        assert ("Conditional parity" in text) == (
            mid in ["rf-detr-base", "dino-4scale"]
        )
    import pypdfium2 as pdfium

    with pdfium.PdfDocument(folder / manifest["outputs"]["pdf"]["file"]) as doc:
        text = ""
        for page in doc:
            tp = page.get_textpage()
            text += tp.get_text_range()
            tp.close()
            page.close()
        assert "390625" in text and "??" not in text
        print("PDF", len(doc), "pages", text.count("Reuse policy"), "reuse statements")
    print(
        "Verified draft",
        job,
        "with 14 concepts, anchored source pages and five model chapters",
    )


def classification():
    raw = [r for r in snapshot(data_dir()) if r["period"] == "2026-W49"]
    rows = feed(raw, Preferences(interests=["Computer Vision", "Object detection"]))
    assert len(rows) == 398
    assert {(r["paper_key"], r["rank"], r["upvotes"]) for r in rows} == {
        (r["paper_key"], r["rank"], r["upvotes"]) for r in raw
    }
    # Small author-coded title sanity sample. Never used as a population accuracy estimate.
    labels = {
        1: "Deep Learning",
        61: "Multimodal AI",
        81: "Computer Vision",
        101: "Computer Vision",
        121: "Multimodal AI",
        161: "Agentic AI",
        201: "Computer Vision",
        221: "Agentic AI",
        261: "Computer Vision",
        281: "Agentic AI",
        301: "ML Systems",
        341: "Deep Learning",
    }
    hits = sum(labels[r["rank"]] in r["labels"] for r in rows if r["rank"] in labels)
    print(
        "398 papers,",
        sum(bool(r["labels"]) for r in rows),
        "classified,",
        hits,
        "of 12 title checks",
    )
    print("No gold standard or claim of calibrated accuracy")


if __name__ == "__main__":
    classification()
    if len(sys.argv) > 1:
        check(sys.argv[1])
