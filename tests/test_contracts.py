import json

import pytest
from pydantic import ValidationError

from ris.common.io import sha256_bytes
from ris.common.paths import repo_root
from ris.contracts.export import render
from ris.contracts.models import (
    ArtifactRef, CodeLocator, DiscoveryRecord, Evidence, EvidenceCategory, PaperVersion, PdfLocator,
)

ART = {"sha256": "a" * 64, "size_bytes": 10, "media_type": "application/pdf"}
EXT = {"provider": "pypdfium2", "provider_version": "5.15.2", "config_sha256": "b" * 64}


def ev(**over):
    kw = dict(category=EvidenceCategory.TEXT, paper_key="arxiv:2005.12872", paper_version=3, artifact=ART,
              source_uri="https://arxiv.org/pdf/2005.12872v3", locator={"kind": "pdf", "page": 2},
              content="DETR casts detection as direct set prediction.", extraction=EXT)
    kw.update(over)
    return Evidence.build(**kw)


def test_evidence_id_is_deterministic_and_verified():
    a, b = ev(), ev()
    assert a.evidence_id == b.evidence_id and a.evidence_id.startswith("ev:")
    assert ev(locator={"kind": "pdf", "page": 3}).evidence_id != a.evidence_id
    forged = a.model_dump()
    forged["content"] = "something else"
    with pytest.raises(ValidationError, match="content_sha256"):
        Evidence(**forged)
    forged = a.model_dump()
    forged["evidence_id"] = "ev:" + "0" * 32
    with pytest.raises(ValidationError, match="deterministic id"):
        Evidence(**forged)


def test_uncalibrated_confidence_rejected():
    with pytest.raises(ValidationError, match="calibration_ref"):
        ev(confidence=0.9)
    assert ev(confidence=0.9, calibration_ref="cal:v1").confidence == 0.9


def test_code_evidence_requires_pinned_code_locator():
    loc = {"kind": "code", "repo_url": "https://github.com/facebookresearch/detr", "commit_sha": "c" * 40,
           "path": "models/matcher.py", "line_start": 12, "line_end": 80, "symbol": "HungarianMatcher",
           "provenance": "official"}
    assert isinstance(ev(category="CODE", locator=loc).locator, CodeLocator)
    with pytest.raises(ValidationError, match="code locator"):
        ev(category="CODE")
    with pytest.raises(ValidationError):
        ev(category="CODE", locator={**loc, "commit_sha": "main"})


def test_locator_validation():
    with pytest.raises(ValidationError):
        PdfLocator(page=0)
    with pytest.raises(ValidationError, match="together"):
        PdfLocator(page=1, char_start=5)


def test_paper_keys_and_discovery_periods():
    snap = ArtifactRef(**{**ART, "media_type": "application/json"})
    ok = DiscoveryRecord(source="hf_weekly", period="2026-W50", paper_key="arxiv:2501.00001", title="t",
                         snapshot=snap, observed_utc="2026-12-13T00:00:00Z")
    assert ok.identity == "hf_weekly|2026-W50|arxiv:2501.00001"
    with pytest.raises(ValidationError, match="period"):
        DiscoveryRecord(source="hf_daily", period="2026-W50", paper_key="arxiv:2501.00001", title="t",
                        snapshot=snap, observed_utc="2026-12-13T00:00:00Z")
    with pytest.raises(ValidationError):
        PaperVersion(paper_key="arxiv:2005.12872v3", version=3, title="versioned key is not canonical")
    PaperVersion(paper_key="arxiv:hep-th/9901001", version=1, title="old-style id")


def test_contracts_are_frozen_and_strict():
    a = ev()
    with pytest.raises(ValidationError):
        a.content = "mutate"
    with pytest.raises(ValidationError):
        ArtifactRef(**ART, unexpected=1)


def test_exported_schemas_are_current():
    root = repo_root() / "contracts"
    for fname, text in render().items():
        assert (root / fname).read_text() == text, f"{fname} stale: run python -m ris.contracts.export"
        schema = json.loads(text)
        assert schema["$id"].endswith("1.0.0-provisional")
    assert sha256_bytes(b"") == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
