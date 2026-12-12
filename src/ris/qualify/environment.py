"""P0.04: capture hardware, OS, runtime, tool and dependency versions (no secrets).

Run: python -m ris.qualify.environment
Writes .agent/evidence/environment/environment.json and prints it. Exit 0 on success.
"""

from __future__ import annotations

import importlib.metadata as md
import os
import platform
import shutil
import subprocess
import sys

from ris.common.io import atomic_write_json, pretty_json, utc_now
from ris.common.paths import agent_dir, data_dir, repo_root

TOOLS = ["git", "uv", "sqlite3", "gh", "quarto", "pandoc", "gcloud", "docker", "ollama", "xelatex", "tectonic",
         "latexmk", "node", "brew", "nvidia-smi"]
PROVIDER_ENV = ["GOOGLE_API_KEY", "GEMINI_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_PROJECT",
                "NVIDIA_API_KEY", "NGC_API_KEY", "HF_TOKEN", "OPENALEX_EMAIL"]


def _run(argv: list[str]) -> str | None:
    try:
        out = subprocess.run(argv, capture_output=True, text=True, timeout=20)
        return (out.stdout or out.stderr).strip().splitlines()[0] if (out.stdout or out.stderr) else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _sysctl(key: str) -> str | None:
    return _run(["sysctl", "-n", key]) if sys.platform == "darwin" else None


def accelerators() -> dict:
    info: dict = {"cuda": False, "mps": False, "torch": None}
    try:
        import torch  # optional; present in the shared venv

        info["torch"] = torch.__version__
        info["cuda"] = bool(torch.cuda.is_available())
        info["mps"] = bool(getattr(torch.backends, "mps", None) and torch.backends.mps.is_available())
        if info["mps"]:
            x = torch.ones(4, device="mps")
            info["mps_smoke"] = float((x * 2).sum().item()) == 8.0
    except Exception as exc:  # pragma: no cover - environment dependent
        info["torch_error"] = f"{type(exc).__name__}: {exc}"
    return info


def sqlite_features() -> dict:
    import sqlite3

    con = sqlite3.connect(":memory:")
    try:
        con.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        fts5 = True
    except sqlite3.OperationalError:
        fts5 = False
    return {"sqlite_version": sqlite3.sqlite_version, "fts5": fts5}


def collect() -> dict:
    root = repo_root()
    total, used, free = shutil.disk_usage(data_dir())
    mem = _sysctl("hw.memsize")
    return {
        "captured_utc": utc_now(),
        "os": {"platform": platform.platform(), "system": platform.system(), "release": platform.release(),
               "machine": platform.machine(), "macos": platform.mac_ver()[0] or None},
        "cpu": {"brand": _sysctl("machdep.cpu.brand_string") or platform.processor(), "logical_cores": os.cpu_count()},
        "memory_gib": round(int(mem) / 2**30, 1) if mem and mem.isdigit() else None,
        "data_dir": {"path": str(data_dir()), "free_gib": round(free / 2**30, 1), "total_gib": round(total / 2**30, 1)},
        "python": {"version": sys.version.split()[0], "executable": os.path.relpath(sys.executable, root),
                   "venv": os.path.relpath(sys.prefix, root)},
        "accelerators": accelerators(),
        "sqlite": sqlite_features(),
        "tools": {t: (_run([t, "--version"]) if shutil.which(t) else None) for t in TOOLS},
        "provider_credentials_present": {k: bool(os.environ.get(k)) for k in PROVIDER_ENV},
        "packages": {d.metadata["Name"].lower(): d.version for d in md.distributions()},
    }


def main() -> None:
    env = collect()
    atomic_write_json(agent_dir() / "evidence" / "environment" / "environment.json", env)
    summary = {k: env[k] for k in ("os", "cpu", "memory_gib", "data_dir", "python", "accelerators", "sqlite", "tools",
                                   "provider_credentials_present")}
    print(pretty_json(summary))
    print(f"packages captured: {len(env['packages'])}")


if __name__ == "__main__":
    main()
