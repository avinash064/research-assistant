"""Plan L engine management and model registry (L04, L05, L11).

Engines are separate processes on loopback, started from their own environments (MLX-LM in var/engines/mlx-lm;
Splash, Ollama and llama.cpp as installed binaries), never from the shared research environment. One model is
loaded at a time unless the registry's measured footprints fit the memory available together; ``stop`` releases a
model's memory. The registry lists candidates with facts from their model cards and repositories, and measured
values (peak memory, speed, quality) only once a qualification has produced them; nothing is filled in by estimate.

Run: python -m ris.llm.engine start qwen3.5-4b      # serve on 127.0.0.1:8090 until stopped
     python -m ris.llm.engine stop
     python -m ris.llm.engine status
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time

from ris.common.io import atomic_write_json
from ris.common.paths import data_dir

PORT = 8090
# Candidates (L05). Sizes are the 4-bit MLX weights on Hugging Face; revision pins the exact upstream commit.
CANDIDATES: dict[str, dict] = {
    "qwen3.5-4b": {"family": "Qwen3.5", "hf": "mlx-community/Qwen3.5-4B-4bit",
                   "revision": "0e7ffd5c629ef7719d4cbc04069232580bfa9d9c", "parameters": "4B", "quantization": "MLX 4-bit",
                   "runtime": "mlx-lm", "modalities": ["text"], "weights_gb": 3.0, "license": "apache-2.0",
                   "role": "small: extraction, metadata, quick summaries"},
    "qwen3.5-9b": {"family": "Qwen3.5", "hf": "mlx-community/Qwen3.5-9B-4bit", "revision": None, "parameters": "9B",
                   "quantization": "MLX 4-bit", "runtime": "mlx-lm", "modalities": ["text"], "weights_gb": 6.0,
                   "license": "apache-2.0", "role": "medium: technical summaries, method explanation, blogs"},
    "qwen3-14b": {"family": "Qwen3", "hf": "mlx-community/Qwen3-14B-4bit", "revision": None, "parameters": "14B",
                  "quantization": "MLX 4-bit", "runtime": "mlx-lm", "modalities": ["text"], "weights_gb": 8.3,
                  "license": "apache-2.0", "role": "larger: mathematics, multi-paper synthesis"},
    "gemma3-12b": {"family": "Gemma 3", "hf": "mlx-community/gemma-3-12b-it-4bit", "revision": None,
                   "parameters": "12B", "quantization": "MLX 4-bit", "runtime": "mlx-lm", "modalities": ["text", "image"],
                   "weights_gb": 8.0, "license": "gemma", "role": "alternative family for controlled comparisons"},
    "qwen3.6-35b-a3b-q2": {"family": "Qwen3.6 (MoE, 3B active)", "hf": "unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q2_K_XL",
                           "revision": None, "parameters": "35B (3B active)", "quantization": "GGUF UD-Q2_K_XL",
                           "runtime": "splash", "modalities": ["text", "image"], "weights_gb": 14.0,
                           "license": "apache-2.0", "role": "Splash-compatible larger model (needs 14 GB of disk)"},
}


def state_path():
    return data_dir() / "llm" / "engine.json"


def registry_path():
    return data_dir() / "llm" / "registry.json"


def registry() -> dict:
    """Candidates with measured results merged in (from qualification runs)."""
    measured = json.loads(registry_path().read_text()) if registry_path().is_file() else {}
    return {k: {**v, "measured": measured.get(k, {}).get("measured"),
                "status": measured.get(k, {}).get("status", "candidate")} for k, v in CANDIDATES.items()}


def record(model_key: str, *, status: str, measured: dict) -> None:
    reg = json.loads(registry_path().read_text()) if registry_path().is_file() else {}
    reg[model_key] = {"status": status, "measured": measured}
    registry_path().parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(registry_path(), reg)


def running() -> dict | None:
    st = json.loads(state_path().read_text()) if state_path().is_file() else None
    if st and st.get("pid"):
        try:
            os.kill(st["pid"], 0)
            return st
        except OSError:
            return None
    return None


def start(model_key: str, *, wait_s: float = 600) -> dict:
    from ris.llm.local import LocalOpenAI

    spec = CANDIDATES[model_key]
    if spec["runtime"] != "mlx-lm":
        raise SystemExit(f"{model_key} runs on {spec['runtime']}; start that engine with its own command")
    st = running()
    if st and st["model_key"] == model_key:
        return st
    if st:
        stop()  # one model at a time: never two models whose footprints together exceed the memory
    from huggingface_hub import snapshot_download

    path = snapshot_download(spec["hf"], revision=spec["revision"])
    py = data_dir() / "engines" / "mlx-lm" / "bin" / "python"
    (data_dir() / "llm").mkdir(parents=True, exist_ok=True)
    log = open(data_dir() / "llm" / "engine.log", "ab")
    proc = subprocess.Popen([str(py), "-m", "mlx_lm.server", "--model", path, "--host", "127.0.0.1",
                             "--port", str(PORT), "--chat-template-args", json.dumps({"enable_thinking": False})],
                            stdout=log, stderr=log, start_new_session=True)
    st = {"pid": proc.pid, "model_key": model_key, "model_path": path, "port": PORT, "started_utc": time.time()}
    atomic_write_json(state_path(), st)
    probe = LocalOpenAI(path, base_url=f"http://127.0.0.1:{PORT}")
    t0 = time.monotonic()
    while time.monotonic() - t0 < wait_s:
        if proc.poll() is not None:
            raise SystemExit(f"engine exited with {proc.returncode}; see {data_dir() / 'llm' / 'engine.log'}")
        if probe.healthy():
            st["ready_s"] = round(time.monotonic() - t0, 1)
            atomic_write_json(state_path(), st)
            return st
        time.sleep(1)
    stop()
    raise SystemExit("engine did not become ready")


def stop() -> None:
    st = running()
    if st:
        os.killpg(os.getpgid(st["pid"]), signal.SIGTERM)
    state_path().unlink(missing_ok=True)


def provider(model_key: str | None = None):
    """The Plan L provider for the running engine, or None when no engine is ready (callers fall back to Plan C)."""
    from importlib.metadata import version

    from ris.llm.local import LocalOpenAI

    st = running()
    if not st or (model_key and st["model_key"] != model_key):
        return None
    spec = CANDIDATES[st["model_key"]]
    try:
        rv = subprocess.run([str(data_dir() / "engines" / "mlx-lm" / "bin" / "python"), "-c",
                             "import mlx_lm;print(mlx_lm.__version__)"], capture_output=True, text=True).stdout.strip()
    except OSError:
        rv = None
    p = LocalOpenAI(st["model_path"], base_url=f"http://127.0.0.1:{st['port']}", runtime=spec["runtime"],
                    revision=spec["revision"], quantization=spec["quantization"], runtime_version=f"mlx-lm {rv}",
                    pid=st["pid"], extra_body={"chat_template_kwargs": {"enable_thinking": False}})
    p.key = st["model_key"]
    _ = version  # imported for callers that report package versions
    return p if p.healthy() else None


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "status"
    if cmd == "start":
        print(json.dumps(start(argv[1] if len(argv) > 1 else "qwen3.5-4b")))
    elif cmd == "stop":
        stop()
        print("stopped")
    elif cmd == "registry":
        print(json.dumps(registry(), indent=1))
    elif cmd == "report":
        from ris.common.io import atomic_write_text
        from ris.common.paths import repo_root

        atomic_write_text(repo_root() / "docs" / "qualification" / "plan-l-registry.md", report())
        print(report())
    else:
        print(json.dumps(running() or {"running": False}))



# ------------------------------------------------------------------------------------------- routing (L06)
TIERS = {"small": ["qwen3.5-4b"], "medium": ["qwen3.5-9b", "gemma3-12b"], "large": ["qwen3-14b", "qwen3.6-35b-a3b-q2"]}
TASK_TIER = {"metadata": "small", "entities": "small", "summary.s1": "small", "summary.s2": "medium",
             "summary.s3": "medium", "blog.v3": "medium", "math": "large", "synthesis": "large", "figures": "multimodal"}


def route(task: str) -> dict:
    """The model a task runs on: the smallest qualified model of its tier or a larger tier, else Plan C. A model
    counts only once a qualification run has recorded it (``status`` not ``candidate``); a smaller tier is never
    promoted to a larger task, so an unqualified tier answers with Plan C and says why."""
    reg = registry()
    tier = TASK_TIER.get(task, "medium")
    if tier == "multimodal":
        return {"task": task, "plan": "c", "reason": "no multimodal local model is qualified"}
    order = ["small", "medium", "large"]
    for t in order[order.index(tier):]:
        for key in TIERS[t]:
            if reg[key]["status"] not in ("candidate", "tested"):
                return {"task": task, "plan": "l", "model": key, "tier": t}
    return {"task": task, "plan": "c", "reason": f"no qualified local model at the {tier} tier or above"}


def report() -> str:
    """Registry and routing as Markdown (docs/qualification/plan-l-registry.md)."""
    reg = registry()
    rows = ["| Model | Family | Parameters | Quantization | Runtime | Weights GB | License | Status | Measured |",
            "|---|---|---|---|---|---|---|---|---|"]
    for k, v in reg.items():
        rows.append(f"| {k} (`{v['hf']}`) | {v['family']} | {v['parameters']} | {v['quantization']} | {v['runtime']} | "
                    f"{v['weights_gb']} | {v['license']} | {v['status']} | {json.dumps(v['measured']) if v['measured'] else '–'} |")
    routes = ["| Task | Route |", "|---|---|"] + [f"| {t} | {json.dumps(route(t))} |" for t in TASK_TIER]
    return "\n".join(["# Plan L model registry and routing (L05, L06)\n",
                      "Candidates come from their model cards; measured values appear only after a qualification run "
                      "(`python -m ris.llm.qualify`). Routing uses the smallest qualified model of a task's tier or "
                      "above, otherwise Plan C.\n", *rows, "", *routes]) + "\n"


if __name__ == "__main__":
    main()
