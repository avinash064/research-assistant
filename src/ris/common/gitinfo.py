"""Read-only inspection of the repository's actual Git state."""

from __future__ import annotations

import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class GitState:
    available: bool
    branch: str | None = None
    commit: str | None = None
    dirty: bool = False
    modified: list[str] = field(default_factory=list)
    untracked: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _git(root: Path, *args: str) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        timeout=30,
    )
    return proc.returncode, proc.stdout.strip()


def git_state(root: str | Path) -> GitState:
    root = Path(root)
    rc, inside = _git(root, "rev-parse", "--is-inside-work-tree")
    if rc != 0 or inside != "true":
        return GitState(available=False)
    _, branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
    rc, commit = _git(root, "rev-parse", "HEAD")
    if rc != 0:
        commit = None  # repository without commits yet
    _, status = _git(root, "status", "--porcelain=v1", "--untracked-files=all")
    modified, untracked = [], []
    for line in status.splitlines():
        if not line:
            continue
        code, path = line[:2], line[3:]
        (untracked if code == "??" else modified).append(path)
    return GitState(
        available=True,
        branch=branch or None,
        commit=commit,
        dirty=bool(modified or untracked),
        modified=modified,
        untracked=untracked,
    )


def short(commit: str | None) -> str:
    return commit[:12] if commit else "uncommitted"
