"""Plan L, L01: the machine's inference resources, read from the system (no estimates).

Run: python -m ris.llm.hardware        # writes docs/qualification/plan-l-hardware.{json,md}
"""
from __future__ import annotations

import json
import platform
import re
import shutil
import subprocess

from ris.common.io import atomic_write_json, atomic_write_text, utc_now
from ris.common.paths import data_dir, repo_root


def _run(*cmd: str) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def memory_available_bytes() -> int:
    """Free + inactive + purgeable + speculative pages: what macOS can hand to a new process without swapping."""
    vm = _run("vm_stat")
    page = int(re.search(r"page size of (\d+)", vm).group(1)) if "page size" in vm else 16384
    pages = {k: int(v) for k, v in re.findall(r"Pages (free|inactive|purgeable|speculative):\s+(\d+)", vm)}
    return page * sum(pages.values())


def probe() -> dict:
    hw = _run("system_profiler", "SPHardwareDataType", "SPDisplaysDataType")
    get = lambda k: (re.search(rf"{k}:\s*(.+)", hw) or [None, None])[1]  # noqa: E731
    disk = shutil.disk_usage(data_dir())
    gpu = _run("nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader")
    return {"generated_utc": utc_now(), "machine": get("Model Name"), "model_identifier": get("Model Identifier"),
            "chip": get("Chip"), "cores": get("Total Number of Cores"), "memory_bytes": int(_run("sysctl", "-n", "hw.memsize") or 0),
            "memory_available_bytes": memory_available_bytes(), "metal": get("Metal Support"),
            "macos": platform.mac_ver()[0], "arch": platform.machine(),
            "disk_free_bytes": disk.free, "disk_total_bytes": disk.total, "data_dir": str(data_dir()),
            "nvidia": gpu.strip() or "not present on this machine (no nvidia-smi)",
            "engines": {t: shutil.which(t) for t in ("splash", "ollama", "llama-server", "mlx_lm.server", "vllm")}}


def main() -> None:
    p = probe()
    out = repo_root() / "docs" / "qualification" / "plan-l-hardware"
    atomic_write_json(out.with_suffix(".json"), p)
    gb = lambda b: f"{b / 2**30:.1f} GiB"  # noqa: E731
    md = ["# Plan L hardware (L01)\n", f"Read from the system at {p['generated_utc']} by `python -m ris.llm.hardware`.\n",
          "| Item | Value |", "|---|---|", f"| Machine | {p['machine']} ({p['model_identifier']}) |", f"| Chip | {p['chip']}, {p['cores']} |",
          f"| Unified memory | {gb(p['memory_bytes'])} ({gb(p['memory_available_bytes'])} available now) |",
          f"| GPU | {p['metal']} |", f"| macOS | {p['macos']} ({p['arch']}) |",
          f"| Free disk (data folder) | {gb(p['disk_free_bytes'])} of {gb(p['disk_total_bytes'])} |",
          f"| NVIDIA | {p['nvidia']} |", f"| Engines installed | {json.dumps(p['engines'])} |"]
    atomic_write_text(out.with_suffix(".md"), "\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
