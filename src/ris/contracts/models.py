"""Canonical domain contracts v1 (provisional; ADR-0001).

Provider-independent. Every adapter (Plan A/B/C) produces and consumes these models.
Derived from master prompt sections 14-16 pending reconciliation with the blueprint
contracts (task P0.03).
"""

from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ris.common.io import canonical_json, sha256_bytes

SCHEMA_VERSION = "1.0.0-provisional"

Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$", description="lowercase hex SHA-256")]
GitSha = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$", description="full 40-hex Git commit SHA")]
PaperKey = Annotated[
    str,
    Field(pattern=r"^(arxiv:(\d{4}\.\d{4,5}|[a-z\-]+(\.[A-Z]{2})?/\d{7})|doi:10\.\d{4,9}/\S+|openalex:W\d+)$",
          description="canonical paper key: arxiv:<id without version> | doi:<lowercase doi> | openalex:W<id>"),
]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)
    schema_version: Literal["1.0.0-provisional"] = SCHEMA_VERSION


# --------------------------------------------------------------------------- artifacts
class ArtifactRef(Contract):
    """Reference to an immutable, content-addressed original artifact. Large bytes never travel inline."""

    sha256: Sha256
    size_bytes: int = Field(ge=0)
    media_type: str
    source_uri: str | None = None
    retrieved_utc: datetime | None = None

    @property
    def uri(self) -> str:
        return f"cas://sha256/{self.sha256}"


# --------------------------------------------------------------------------- papers
class Author(Contract):
    name: str
    affiliation: str | None = None


class PaperVersion(Contract):
    paper_key: PaperKey
    version: int = Field(ge=1)
    title: str
    authors: list[Author] = Field(default_factory=list)
    abstract: str = ""
    published_utc: datetime | None = None
    updated_utc: datetime | None = None
    categories: list[str] = Field(default_factory=list)
    doi: str | None = None
    pdf: ArtifactRef | None = None
    source_archive: ArtifactRef | None = None
    metadata_snapshot: ArtifactRef | None = None


class Paper(Contract):
    paper_key: PaperKey
    arxiv_id: str | None = None
    doi: str | None = None
    openalex_id: str | None = None
    hf_paper_id: str | None = None
    title: str
    latest_version: int | None = Field(default=None, ge=1)


# --------------------------------------------------------------------------- discovery
class DiscoverySource(StrEnum):
    HF_DAILY = "hf_daily"
    HF_WEEKLY = "hf_weekly"
    HF_MONTHLY = "hf_monthly"
    OPENALEX_BACKFILL = "openalex_backfill"
    MANUAL = "manual"


class DiscoveryRecord(Contract):
    """One paper observed in one source listing. Identity: (source, period, paper_key)."""

    source: DiscoverySource
    period: str = Field(description="YYYY-MM-DD (daily), YYYY-Www (weekly), YYYY-MM (monthly) or free text")
    paper_key: PaperKey
    title: str
    rank: int | None = Field(default=None, ge=1)
    upvotes: int | None = Field(default=None, ge=0)
    github_repo: str | None = None
    snapshot: ArtifactRef = Field(description="the raw listing response this record was parsed from")
    observed_utc: datetime

    @field_validator("period")
    @classmethod
    def _period_format(cls, v: str, info) -> str:
        src = info.data.get("source")
        patterns = {
            DiscoverySource.HF_DAILY: r"^\d{4}-\d{2}-\d{2}$",
            DiscoverySource.HF_WEEKLY: r"^\d{4}-W\d{2}$",
            DiscoverySource.HF_MONTHLY: r"^\d{4}-\d{2}$",
        }
        if src in patterns and not re.match(patterns[src], v):
            raise ValueError(f"period {v!r} does not match {src} format")
        return v

    @property
    def identity(self) -> str:
        return f"{self.source}|{self.period}|{self.paper_key}"


# --------------------------------------------------------------------------- evidence (REB v1)
class EvidenceCategory(StrEnum):
    TEXT = "TEXT"
    EQUATION = "EQUATION"
    FIGURE = "FIGURE"
    TABLE = "TABLE"
    ARCHITECTURE = "ARCHITECTURE"
    CODE = "CODE"
    METRIC = "METRIC"
    CLAIM = "CLAIM"
    CITATION = "CITATION"
    LIMITATION = "LIMITATION"
    EXPERIMENT = "EXPERIMENT"


class VerificationStatus(StrEnum):
    UNVERIFIED = "UNVERIFIED"          # extracted, not yet checked
    LOCATOR_VERIFIED = "LOCATOR_VERIFIED"  # content re-found at the locator in the original artifact
    HUMAN_VERIFIED = "HUMAN_VERIFIED"
    REJECTED = "REJECTED"


class EpistemicStatus(StrEnum):
    """Kept separate per invariant 8: never merge these categories."""

    DOCUMENTED = "DOCUMENTED"                      # stated in the source artifact
    AUTHOR_REPORTED_RESULT = "AUTHOR_REPORTED_RESULT"
    INDEPENDENTLY_REPRODUCED = "INDEPENDENTLY_REPRODUCED"
    INFERRED = "INFERRED"                          # derived by RIS; never presented as fact
    HYPOTHESIS = "HYPOTHESIS"                      # proposed by RIS; never presented as established


class PdfLocator(Contract):
    kind: Literal["pdf"] = "pdf"
    page: int = Field(ge=1, description="1-based physical page index")
    bbox: tuple[float, float, float, float] | None = Field(default=None, description="x0,y0,x1,y1 in PDF points")
    char_start: int | None = Field(default=None, ge=0)
    char_end: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _span(self):
        if (self.char_start is None) != (self.char_end is None):
            raise ValueError("char_start and char_end must be given together")
        if self.char_start is not None and self.char_end < self.char_start:
            raise ValueError("char_end < char_start")
        return self


class LatexLocator(Contract):
    kind: Literal["latex"] = "latex"
    file: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    label: str | None = None

    @model_validator(mode="after")
    def _lines(self):
        if self.line_end < self.line_start:
            raise ValueError("line_end < line_start")
        return self


class CodeLocator(Contract):
    kind: Literal["code"] = "code"
    repo_url: str
    commit_sha: GitSha
    path: str
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    symbol: str | None = None
    provenance: Literal["official", "third_party", "generated_educational"]

    @model_validator(mode="after")
    def _lines(self):
        if self.line_end < self.line_start:
            raise ValueError("line_end < line_start")
        return self


Locator = Annotated[Union[PdfLocator, LatexLocator, CodeLocator], Field(discriminator="kind")]


class ExtractionInfo(Contract):
    provider: str = Field(description="e.g. pypdfium2, docling, latex-native, nemotron-parse, python-ast")
    provider_version: str
    config_sha256: Sha256 = Field(description="hash of the canonical extraction configuration")


class Evidence(Contract):
    evidence_id: str = Field(pattern=r"^ev:[0-9a-f]{32}$")
    category: EvidenceCategory
    paper_key: PaperKey
    paper_version: int = Field(ge=1)
    artifact: ArtifactRef
    source_uri: str
    locator: Locator
    section: str | None = None
    content: str = Field(min_length=1)
    content_sha256: Sha256
    extraction: ExtractionInfo
    verification: VerificationStatus = VerificationStatus.UNVERIFIED
    epistemic_status: EpistemicStatus = EpistemicStatus.DOCUMENTED
    topics: list[str] = Field(default_factory=list)
    method: str | None = None
    provenance: list[str] = Field(default_factory=list, description="upstream evidence ids or job ids")
    confidence: float | None = Field(default=None, ge=0, le=1)
    calibration_ref: str | None = Field(default=None, description="required when confidence is set")

    @model_validator(mode="after")
    def _checks(self):
        if self.content_sha256 != sha256_bytes(self.content.encode("utf-8")):
            raise ValueError("content_sha256 does not match content")
        if self.confidence is not None and not self.calibration_ref:
            raise ValueError("confidence may only be reported with a calibration_ref (uncalibrated scores are not allowed)")
        if self.category == EvidenceCategory.CODE and not isinstance(self.locator, CodeLocator):
            raise ValueError("CODE evidence requires a code locator")
        expected = Evidence.compute_id(self.paper_key, self.paper_version, self.artifact.sha256, self.category,
                                       self.locator, self.content_sha256, self.extraction)
        if self.evidence_id != expected:
            raise ValueError("evidence_id is not the deterministic id of this record")
        return self

    @staticmethod
    def compute_id(paper_key: str, paper_version: int, artifact_sha256: str, category: EvidenceCategory | str,
                   locator: BaseModel, content_sha256: str, extraction: ExtractionInfo) -> str:
        basis = {
            "paper_key": paper_key, "paper_version": paper_version, "artifact": artifact_sha256,
            "category": str(category), "locator": locator.model_dump(mode="json"), "content": content_sha256,
            "provider": extraction.provider, "config": extraction.config_sha256,
        }
        return "ev:" + sha256_bytes(canonical_json(basis).encode())[:32]

    @classmethod
    def build(cls, **kw) -> "Evidence":
        """Construct with derived content hash and deterministic id."""
        kw["content_sha256"] = sha256_bytes(kw["content"].encode("utf-8"))
        locator = kw["locator"]
        if isinstance(locator, dict):
            locator = {"pdf": PdfLocator, "latex": LatexLocator, "code": CodeLocator}[locator["kind"]](**locator)
            kw["locator"] = locator
        extraction = kw["extraction"]
        if isinstance(extraction, dict):
            extraction = kw["extraction"] = ExtractionInfo(**extraction)
        artifact = kw["artifact"]
        art_sha = artifact["sha256"] if isinstance(artifact, dict) else artifact.sha256
        kw["evidence_id"] = cls.compute_id(kw["paper_key"], kw["paper_version"], art_sha, kw["category"], locator,
                                           kw["content_sha256"], extraction)
        return cls(**kw)


# --------------------------------------------------------------------------- figures (F03)
class FigureCategory(StrEnum):
    ARCHITECTURE = "architecture"
    METHODOLOGY = "methodology"
    MODULE = "module"
    MATH_ILLUSTRATION = "math_illustration"
    WORKFLOW = "workflow"
    BENCHMARK_PLOT = "benchmark_plot"
    ABLATION_PLOT = "ablation_plot"
    QUALITATIVE_RESULTS = "qualitative_results"
    ATTENTION_VISUALIZATION = "attention_visualization"
    DATASET_ILLUSTRATION = "dataset_illustration"
    UNKNOWN = "unknown"


class FigureExtraction(StrEnum):
    LATEX_ASSET = "latex_asset"            # Plan A: the author's own file from the arXiv source
    PDF_VECTOR_REGION = "pdf_vector_region"  # Plan B: the figure region of the PDF, kept as vector PDF
    PDF_PAGE_CROP = "pdf_page_crop"        # Plan C: the region rendered from the page at a recorded resolution
    PAGE_LINK = "page_link"                # nothing extracted: a link to the source page


class FigureArtifact(Contract):
    role: Literal["original", "extracted", "display"]
    method: FigureExtraction
    uri: str = Field(description="cas://sha256/<hex> for stored bytes, or the source page URL for page_link")
    sha256: Sha256 | None = None
    media_type: str | None = None
    size_bytes: int | None = Field(default=None, ge=0)
    width_px: int | None = None
    height_px: int | None = None
    dpi: float | None = Field(default=None, description="render resolution for raster crops and renders")
    source_path: str | None = Field(default=None, description="member path inside the arXiv source archive")


class FigureLicense(Contract):
    url: str | None = None
    name: str | None = None
    source: str = Field(description="where the license was read, e.g. arXiv OAI-PMH")
    reuse: Literal["attribution_required", "permission_required", "unknown"]
    publication_allowed: bool = Field(description="false until reuse rights are verified for publication")


class FigureRecord(Contract):
    """One original figure of a paper version. Unresolved fields are null and named in ``unresolved``."""

    figure_schema: Literal["ris.figure-record/1"] = "ris.figure-record/1"
    figure_id: str = Field(pattern=r"^fig:.+:[0-9A-Za-z]+$")
    paper_key: PaperKey
    paper_version: int = Field(ge=1)
    printed_number: str = Field(description="the number as printed: '3', or 'A' for appendix figures")
    figure_number: int | None = Field(description="numeric figure number; null for lettered appendix figures")
    label: str | None = Field(default=None, description="LaTeX label")
    category: FigureCategory
    category_basis: str | None = Field(default=None, description="rule and caption words that decided the category")
    multi_panel: bool | None = None
    panels: int | None = None
    caption: str | None = Field(default=None, description="the author's caption as printed in the PDF")
    caption_latex: str | None = None
    page: int | None = Field(default=None, ge=1, description="1-based physical page of the figure")
    bbox: list[float] | None = Field(default=None, description="[left, bottom, right, top] in PDF points, origin bottom-left")
    original_artifacts: list[FigureArtifact] = Field(default_factory=list)
    extracted_artifacts: list[FigureArtifact] = Field(default_factory=list)
    display: FigureArtifact | None = None
    extraction_method: FigureExtraction
    related_sections: list[str] | None = None
    related_equations: list[str] | None = None
    architecture_ir_refs: list[dict] | None = None
    netron_operator_ids: list[str] | None = None
    source_code_refs: list[dict] | None = None
    license: FigureLicense
    attribution: str
    verification: dict = Field(default_factory=dict)
    verification_status: VerificationStatus
    unresolved: list[str] = Field(default_factory=list)


EXPORTED = {
    "artifact_ref": ArtifactRef,
    "paper": Paper,
    "paper_version": PaperVersion,
    "discovery_record": DiscoveryRecord,
    "evidence": Evidence,
    "figure_record": FigureRecord,
}
