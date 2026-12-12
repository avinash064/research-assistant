"""Redaction covers every credential format RIS handles (synthetic values only)."""
import pytest

from ris.common.redact import redact

SYNTHETIC = {
    "google_standard_key": "AIza" + "B" * 35,
    "google_auth_key": "AQ." + "Ab8" + "x" * 47,
    "google_oauth_client_secret": "GOCSPX-" + "q" * 28,
    "google_refresh_token": "1//0" + "g" * 60,
    "google_access_token": "ya29." + "a" * 40,
    "huggingface": "hf_" + "C" * 34,
    "nvidia": "nvapi-" + "D" * 40,
}


@pytest.mark.parametrize("name", sorted(SYNTHETIC))
def test_secret_formats_are_redacted(name):
    secret = SYNTHETIC[name]
    out = redact(f"probe output: key={secret} done; header x-goog-api-key: {secret}")
    assert secret not in out


def test_ordinary_text_is_kept():
    text = "AQ. is a heading; 1//02 is a ratio; models/gemini-4-hydrogen listed"
    assert redact(text) == text
