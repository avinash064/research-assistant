"""Minimal ``.env`` loader for local secrets (no third-party dependency).

* Reads ``<repo>/.env`` (gitignored). Format: ``KEY=VALUE`` per line; ``#`` comments; optional ``export``;
  optional single or double quotes around the value.
* Never overrides a variable already present in the process environment.
* Never logs values. Lines that are not ``KEY=VALUE`` are reported by line number only.
* Secrets loaded here are protected by ``ris.common.redact`` (value-based redaction of sensitive names).
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from ris.common.paths import repo_root

_LINE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
_loaded: set[str] = set()


def parse_env(text: str) -> tuple[dict[str, str], list[int]]:
    values, bad = {}, []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            bad.append(n)
            continue
        value = m.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif value.startswith("#"):
            value = ""  # `KEY=   # comment` means an empty value, never the comment text
        else:
            value = re.sub(r"\s+#.*$", "", value)  # trailing comment on unquoted values
        values[m.group(1)] = value
    return values, bad


def load_env(path: str | Path | None = None, *, warn: bool = True) -> list[str]:
    """Load .env into os.environ without overriding. Returns the names newly set (never values)."""
    p = Path(path) if path else repo_root() / ".env"
    if not p.is_file():
        return []
    values, bad = parse_env(p.read_text(encoding="utf-8", errors="replace"))
    if bad and warn:
        print(f"warning: {p.name}: ignored non KEY=VALUE line(s) {bad}", file=sys.stderr)
    mode = p.stat().st_mode & 0o077
    if mode and warn:
        print(f"warning: {p.name} is readable by group/others; run: chmod 600 {p.name}", file=sys.stderr)
    newly = []
    for k, v in values.items():
        if k not in os.environ and v:
            os.environ[k] = v
            newly.append(k)
    _loaded.update(newly)
    return newly


def loaded_names() -> list[str]:
    return sorted(_loaded)
