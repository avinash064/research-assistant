"""Native extraction tests on a real dev-corpus PDF (skipped if the corpus has not been downloaded)."""

import json

import pytest

from ris.artifacts.store import ArtifactStore
from ris.common.paths import data_dir, repo_root
from ris.contracts.models import ArtifactRef, PdfLocator
from ris.extraction.pdf_native import extract_evidence, verify_locator


@pytest.fixture(scope="module")
def detr():
    corpus = json.loads((repo_root() / "docs" / "qualification" / "corpus-v1.json").read_text())
    paper = next(p for p in corpus["development"] if p["paper_key"] == "arxiv:2005.12872")
    store = ArtifactStore(data_dir() / "artifacts")
    if not store.has(paper["pdf"]["sha256"]):
        pytest.skip("dev corpus PDFs not downloaded (run python -m ris.qualify.corpus)")
    pdf = paper["pdf"]
    art = ArtifactRef(sha256=pdf["sha256"], size_bytes=pdf["size_bytes"], media_type="application/pdf",
                      source_uri=pdf["source_uri"])
    return store.get(pdf["sha256"]), art, pdf


def test_page_evidence_has_valid_locators_and_stable_ids(detr):
    data, art, pdf = detr
    ev = extract_evidence(data, artifact=art, paper_key="arxiv:2005.12872", paper_version=pdf["version"],
                          source_uri=pdf["source_uri"])
    assert len(ev) > 10
    assert all(verify_locator(data, e) for e in ev)
    assert "set prediction" in " ".join(e.content for e in ev).lower()
    again = extract_evidence(data, artifact=art, paper_key="arxiv:2005.12872", paper_version=pdf["version"],
                             source_uri=pdf["source_uri"])
    assert [e.evidence_id for e in ev] == [e.evidence_id for e in again]


def test_wrong_locator_is_rejected(detr):
    data, art, pdf = detr
    ev = extract_evidence(data, artifact=art, paper_key="arxiv:2005.12872", paper_version=pdf["version"],
                          source_uri=pdf["source_uri"])[0]
    moved = ev.model_copy(update={"locator": PdfLocator(page=ev.locator.page + 5)})
    assert not verify_locator(data, moved)
    assert not verify_locator(b"%PDF-other", ev)


def test_artifact_mismatch_refused(detr):
    data, art, pdf = detr
    with pytest.raises(ValueError, match="do not match"):
        extract_evidence(data + b"x", artifact=art, paper_key="arxiv:2005.12872", paper_version=1, source_uri="u")
