"""Native PDF text extraction with page locators (Plan C baseline; pypdfium2).

Produces one TEXT Evidence record per non-empty page. Locator = 1-based physical page index.
``verify_locator`` re-opens the original artifact and checks the content is found at the locator,
which is the basis of the 100%-valid-locator gate (P2.10).
"""

from __future__ import annotations

import importlib.metadata as md
from dataclasses import dataclass

import pypdfium2 as pdfium

from ris.common.io import canonical_json, sha256_bytes
from ris.contracts.models import ArtifactRef, Evidence, EvidenceCategory, ExtractionInfo, PdfLocator

PROVIDER = "pypdfium2"
CONFIG = {"mode": "page_text", "normalize": "strip-trailing-whitespace"}


def _normalize(text: str) -> str:
    return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")).strip()


def extraction_info() -> ExtractionInfo:
    return ExtractionInfo(provider=PROVIDER, provider_version=md.version("pypdfium2"),
                          config_sha256=sha256_bytes(canonical_json(CONFIG).encode()))


@dataclass
class PageText:
    page: int
    text: str


def page_texts(pdf_bytes: bytes) -> list[PageText]:
    doc = pdfium.PdfDocument(pdf_bytes)
    try:
        out = []
        for i in range(len(doc)):
            page = doc[i]
            tp = page.get_textpage()
            try:
                out.append(PageText(i + 1, _normalize(tp.get_text_range())))
            finally:
                tp.close()
                page.close()
        return out
    finally:
        doc.close()


def extract_evidence(pdf_bytes: bytes, *, artifact: ArtifactRef, paper_key: str, paper_version: int,
                     source_uri: str) -> list[Evidence]:
    info = extraction_info()
    if sha256_bytes(pdf_bytes) != artifact.sha256:
        raise ValueError("pdf bytes do not match the artifact reference")
    records = []
    for pt in page_texts(pdf_bytes):
        if not pt.text:
            continue
        records.append(Evidence.build(
            category=EvidenceCategory.TEXT, paper_key=paper_key, paper_version=paper_version, artifact=artifact,
            source_uri=source_uri, locator=PdfLocator(page=pt.page), content=pt.text, extraction=info,
        ))
    return records


def verify_locator(pdf_bytes: bytes, ev: Evidence) -> bool:
    """True iff the evidence content is present at its page locator in the original artifact."""
    if sha256_bytes(pdf_bytes) != ev.artifact.sha256 or not isinstance(ev.locator, PdfLocator):
        return False
    pages = page_texts(pdf_bytes)
    if not 1 <= ev.locator.page <= len(pages):
        return False
    text = pages[ev.locator.page - 1].text
    if ev.locator.char_start is not None:
        return text[ev.locator.char_start:ev.locator.char_end] == ev.content
    return ev.content in text
