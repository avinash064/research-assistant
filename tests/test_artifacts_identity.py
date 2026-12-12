import os

import pytest

from ris.artifacts.store import ArtifactStore, IntegrityError
from ris.identity.paper_id import IdentityError, normalize_doi, paper_key, parse_arxiv, version_of


# ------------------------------------------------------------------ P1.01 artifact store
def test_put_is_content_addressed_idempotent_and_immutable(tmp_path):
    s = ArtifactStore(tmp_path)
    a = s.put(b"%PDF-1.7 hello", media_type="application/pdf", source_uri="https://arxiv.org/pdf/2005.12872v3")
    b = s.put(b"%PDF-1.7 hello", media_type="application/pdf", source_uri="https://mirror/x.pdf")
    assert a.sha256 == b.sha256 and a.uri == f"cas://sha256/{a.sha256}"
    assert s.get(a.sha256) == b"%PDF-1.7 hello"
    assert s.sources(a.sha256) == ["https://arxiv.org/pdf/2005.12872v3", "https://mirror/x.pdf"]
    assert not os.access(s.path(a.sha256), os.W_OK)
    assert s.verify_all() == {"objects": 1, "corrupt_or_missing": [], "ok": True}


def test_corruption_is_detected(tmp_path):
    s = ArtifactStore(tmp_path)
    ref = s.put(b"original bytes", media_type="text/plain")
    p = s.path(ref.sha256)
    os.chmod(p, 0o644)
    p.write_bytes(b"tampered bytes")
    with pytest.raises(IntegrityError):
        s.get(ref.sha256)
    assert not s.verify_all()["ok"]
    with pytest.raises(IntegrityError):
        s.put(b"original bytes", media_type="text/plain")


def test_store_survives_reopen(tmp_path):
    ref = ArtifactStore(tmp_path).put(b"x" * 100, media_type="application/octet-stream")
    s2 = ArtifactStore(tmp_path)
    assert s2.has(ref.sha256) and s2.verify_all()["objects"] == 1


# ------------------------------------------------------------------ P1.02 identity
@pytest.mark.parametrize("raw,key,version", [
    ("2005.12872", "arxiv:2005.12872", None),
    ("2005.12872v3", "arxiv:2005.12872", 3),
    ("arXiv:2005.12872v3", "arxiv:2005.12872", 3),
    ("https://arxiv.org/abs/2005.12872v3", "arxiv:2005.12872", 3),
    ("https://arxiv.org/pdf/2005.12872v3.pdf", "arxiv:2005.12872", 3),
    ("http://export.arxiv.org/abs/2010.04159", "arxiv:2010.04159", None),
    ("10.48550/arXiv.2203.03605", "arxiv:2203.03605", None),
    ("https://doi.org/10.48550/ARXIV.2304.08069", "arxiv:2304.08069", None),
    ("hep-th/9901001v2", "arxiv:hep-th/9901001", 2),
    ("math.GT/0309136", "arxiv:math.GT/0309136", None),
    ("0704.0001", "arxiv:0704.0001", None),
    ("https://doi.org/10.1007/978-3-030-58452-8_13", "doi:10.1007/978-3-030-58452-8_13", None),
    ("doi:10.1109/CVPR.2016.91", "doi:10.1109/cvpr.2016.91", None),
    ("https://openalex.org/W3033566098", "openalex:W3033566098", None),
    ("W3033566098", "openalex:W3033566098", None),
])
def test_identifiers_normalize_to_one_canonical_key(raw, key, version):
    assert paper_key(raw) == key
    assert version_of(raw) == version


@pytest.mark.parametrize("bad", ["2013.12345", "1501.1234", "not-an-id", "12345", "arxiv.org/abs/", ""])
def test_invalid_identifiers_rejected(bad):
    with pytest.raises(IdentityError):
        paper_key(bad)


def test_versioned_rendering_and_doi_normalization():
    a = parse_arxiv("2005.12872v3")
    assert a.versioned() == "2005.12872v3" and a.versioned(1) == "2005.12872v1"
    assert normalize_doi("HTTPS://DX.DOI.ORG/10.1145/ABC") == "10.1145/abc"
