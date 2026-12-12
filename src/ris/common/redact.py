"""Secret redaction applied to every string persisted by memory, evidence and logs.

Two layers:
1. Pattern-based: well-known credential formats and ``key=value`` assignments
   whose key names look sensitive.
2. Value-based: the literal values of environment variables whose *names* look
   sensitive are replaced wherever they appear.
"""

from __future__ import annotations

import os
import re

REDACTED = "<REDACTED>"

_SENSITIVE_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|PRIVATE|AUTH)", re.I)

_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"AIza[0-9A-Za-z_\-]{35}"),                 # Google API key (standard)
    re.compile(r"\bAQ\.[0-9A-Za-z_\-]{30,}"),              # Google API key (authorization key, 2026+)
    re.compile(r"\bGOCSPX-[0-9A-Za-z_\-]{20,}"),           # Google OAuth client secret
    re.compile(r"\b1//0[0-9A-Za-z_\-]{30,}"),              # Google OAuth refresh token
    re.compile(r"nvapi-[A-Za-z0-9_\-]{20,}"),              # NVIDIA API catalog key
    re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"),                # Hugging Face token
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),         # GitHub tokens
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}\b"),
    re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_\-]{20,}\b"),  # OpenAI/Anthropic style
    re.compile(r"\bya29\.[0-9A-Za-z_\-]{20,}"),            # Google OAuth access token
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s\"']+"),
]

_ASSIGNMENT = re.compile(
    r"(?i)\b([A-Z0-9_\-]*(?:api[_\-]?key|token|secret|password|passwd|credential)[A-Z0-9_\-]*)"
    r"(\s*[=:]\s*)([\"']?)([^\s\"']{6,})\3"
)


def _sensitive_env_values() -> list[str]:
    values = []
    for name, value in os.environ.items():
        if _SENSITIVE_NAME.search(name) and value and len(value) >= 8:
            values.append(value)
    # Longest first so overlapping values are fully replaced.
    return sorted(set(values), key=len, reverse=True)


def redact(text: str) -> str:
    if not text:
        return text
    out = text
    for value in _sensitive_env_values():
        out = out.replace(value, REDACTED)
    for pat in _PATTERNS:
        if pat.groups:
            out = pat.sub(lambda m: m.group(1) + REDACTED, out)
        else:
            out = pat.sub(REDACTED, out)
    out = _ASSIGNMENT.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}{REDACTED}{m.group(3)}", out)
    return out


def redact_obj(obj):
    """Recursively redact strings inside JSON-like structures."""
    if isinstance(obj, str):
        return redact(obj)
    if isinstance(obj, dict):
        return {k: redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact_obj(v) for v in obj]
    return obj
