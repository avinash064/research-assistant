"""Repository and data-directory resolution.

Runtime data (artifact store, ingestion DB, downloaded corpora, tool binaries)
lives under ``RIS_DATA_DIR`` (default ``<repo>/var``), which is gitignored.
Engineering memory lives under ``<repo>/.agent`` and is committed.
"""

from __future__ import annotations

import os
from pathlib import Path


def repo_root() -> Path:
    env = os.environ.get("RIS_REPO_ROOT")
    if env:
        return Path(env).resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "pyproject.toml").exists() and (parent / "src" / "ris").exists():
            return parent
    return Path.cwd().resolve()


def agent_dir(root: Path | None = None) -> Path:
    return (root or repo_root()) / ".agent"


def data_dir(root: Path | None = None) -> Path:
    env = os.environ.get("RIS_DATA_DIR")
    path = Path(env).resolve() if env else (root or repo_root()) / "var"
    path.mkdir(parents=True, exist_ok=True)
    return path
