"""Deterministic paper identity resolution (P1.02).

Every external identifier normalizes to one canonical paper key:
  arXiv (new 2005.12872[vN], old hep-th/9901001[vN], URLs, 'arXiv:' prefixes, arXiv DOIs) -> arxiv:<id>
  other DOIs -> doi:<lowercased doi>;  OpenAlex works -> openalex:W<n>
Versions are separate from identity: (paper_key, version).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

NEW_ID = re.compile(r"(?<![\d.])(\d{4})\.(\d{4,5})(?:v(\d+))?(?![\d])")
OLD_ID = re.compile(r"(?<![\w./-])([a-z][a-z\-]*(?:\.[A-Z]{2})?)/(\d{7})(?:v(\d+))?(?![\d])")
ARXIV_DOI = re.compile(r"^10\.48550/arxiv\.(.+)$", re.I)
DOI = re.compile(r"^10\.\d{4,9}/\S+$")
OPENALEX = re.compile(r"(?:openalex\.org/(?:works/)?|openalex:)?(W\d+)$", re.I)


class IdentityError(ValueError):
    pass


@dataclass(frozen=True)
class ArxivId:
    base: str
    version: int | None

    @property
    def paper_key(self) -> str:
        return f"arxiv:{self.base}"

    def versioned(self, version: int | None = None) -> str:
        v = version or self.version
        return f"{self.base}v{v}" if v else self.base


def _strip_arxiv_wrappers(text: str) -> str:
    s = text.strip()
    s = re.sub(r"^(?:https?://)?(?:www\.|export\.)?arxiv\.org/(?:abs|pdf|e-print|format|src)/", "", s, flags=re.I)
    s = re.sub(r"\.pdf$", "", s, flags=re.I)
    s = re.sub(r"^arxiv:\s*", "", s, flags=re.I)
    return s.strip("/ ")


def parse_arxiv(text: str) -> ArxivId:
    """Parse an arXiv identifier strictly (the whole string must be an identifier or arXiv URL)."""
    s = _strip_arxiv_wrappers(text)
    m = ARXIV_DOI.match(s)
    if m:
        s = m.group(1)
    m = re.fullmatch(r"(\d{4})\.(\d{4,5})(?:v(\d+))?", s)
    if m:
        yymm = int(m.group(1)[2:])
        if not 1 <= yymm <= 12:
            raise IdentityError(f"invalid arXiv month in {text!r}")
        if m.group(1) >= "1501" and len(m.group(2)) != 5:
            raise IdentityError(f"arXiv ids from 2015 onward have 5-digit numbers: {text!r}")
        return ArxivId(f"{m.group(1)}.{m.group(2)}", int(m.group(3)) if m.group(3) else None)
    m = re.fullmatch(r"([a-z][a-z\-]*(?:\.[A-Z]{2})?)/(\d{7})(?:v(\d+))?", s)
    if m:
        return ArxivId(f"{m.group(1)}/{m.group(2)}", int(m.group(3)) if m.group(3) else None)
    raise IdentityError(f"not an arXiv identifier: {text!r}")


def normalize_doi(text: str) -> str:
    s = text.strip()
    s = re.sub(r"^(?:https?://)?(?:dx\.)?doi\.org/", "", s, flags=re.I)
    s = re.sub(r"^doi:\s*", "", s, flags=re.I)
    s = s.lower()
    if not DOI.match(s):
        raise IdentityError(f"not a DOI: {text!r}")
    return s


def paper_key(identifier: str) -> str:
    """Canonical key for any supported identifier. Raises IdentityError if unrecognized."""
    s = identifier.strip()
    try:
        return parse_arxiv(s).paper_key
    except IdentityError:
        pass
    m = OPENALEX.search(s)
    if m and ("openalex" in s.lower() or re.fullmatch(r"W\d+", s)):
        return f"openalex:{m.group(1).upper()}"
    try:
        doi = normalize_doi(s)
    except IdentityError:
        raise IdentityError(f"unrecognized paper identifier: {identifier!r}") from None
    m = ARXIV_DOI.match(doi)
    if m:
        return parse_arxiv(m.group(1)).paper_key
    return f"doi:{doi}"


def version_of(identifier: str) -> int | None:
    try:
        return parse_arxiv(identifier).version
    except IdentityError:
        return None
