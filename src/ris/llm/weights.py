"""Optional removable storage for MLX weights. Keep local runtime and metadata on the Mac."""
import json
import re
from pathlib import Path

from ris.common.io import atomic_write_json, sha256_file
from ris.common.paths import data_dir


def root():
    config = data_dir() / "llm/expansion.json"
    if not config.is_file():
        return None
    try:
        info = json.loads(config.read_text())
        base = Path(info["root"])
        if (base.is_absolute() and len(base.parts) >= 4 and base.parts[1] == "Volumes"
                and Path(*base.parts[:3]).is_mount() and (base / ".ris-volume").read_text() == info["marker"]):
            return base
    except (OSError, ValueError, KeyError):
        pass
    return None


def target(repo, rev, files):
    base = root()
    if not base:
        return None
    if not re.fullmatch(r"[\w-][\w.-]*/[\w-][\w.-]*", repo) or not re.fullmatch("[a-f0-9]{40}", rev):
        raise ValueError("Expected a model repository and pinned revision")
    if not files or any(Path(f).is_absolute() or ".." in Path(f).parts for f in files):
        raise ValueError("Invalid model file list")
    return base / repo / rev


def manifest(repo, rev):
    return data_dir() / "llm/weights" / repo / (rev+".json")


def installed(repo, rev, files, *, verify=False):
    path = target(repo, rev, files)
    if path is None:
        return None
    try:
        records = json.loads(manifest(repo, rev).read_text())
        for name in files:
            file = path / name
            if not file.is_file() or file.stat().st_size != records[name]["bytes"]:
                return None
            if verify and sha256_file(file) != records[name]["sha256"]:
                raise RuntimeError("External model failed integrity check")
        return path
    except (OSError, ValueError, KeyError):
        return None


def record(repo, rev, files, path):
    if path != target(repo, rev, files):
        raise OSError("Model volume unavailable")
    records = {f: {"bytes": (path / f).stat().st_size, "sha256": sha256_file(path / f)} for f in files}
    atomic_write_json(manifest(repo, rev), records)
