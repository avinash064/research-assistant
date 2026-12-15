"""Plan L engine management and model registry (L04, L05, L11).

Engines are separate processes on loopback, started from their own environments (MLX-LM in var/engines/mlx-lm;
Splash, Ollama and llama.cpp as installed binaries), never from the shared research environment. One model is
loaded at a time unless the registry's measured footprints fit the memory available together; ``stop`` releases a
model's memory. The registry lists candidates with facts from their model cards and repositories, and measured
values (peak memory, speed, quality) only once a qualification has produced them; nothing is filled in by estimate.

A model that is not on this Mac is never downloaded silently: ``start`` raises ``NeedsDownload`` with its variants
(quantized and full precision, sizes, what fits), and the caller asks the user, the command line with a prompt and
the app on its Models page. Only an approved download goes ahead (ris.llm.catalog.download).

Run: python -m ris.llm.engine start qwen3.5-4b                  # serve on 127.0.0.1:8090 until stopped
     python -m ris.llm.engine start splash:qwen3.8-27b UD-IQ3_XXS
     python -m ris.llm.engine catalog                            # every model and variant, and what fits
     python -m ris.llm.engine stop
     python -m ris.llm.engine serve [model]                    # foreground, for launchd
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
    out = {k: {**v, "measured": measured.get(k, {}).get("measured"),
                "status": measured.get(k, {}).get("status", "candidate")} for k, v in CANDIDATES.items()}
    from ris.llm import weights

    for item in out.values():
        item.update(scientific_accuracy=None, human_reviewed=False, context_tokens=32768)
        if item.get("revision") and item.get("hf"):
            manifest = weights.manifest(item["hf"], item["revision"])
            if manifest.is_file():
                item["files"] = json.loads(manifest.read_text())
                item["storage"] = "Expansion" if weights.root() else "Expansion offline"
    return out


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


class NeedsDownload(Exception):
    """The model is not on this Mac. ``options`` are its variants (id, kind, sizes, fit) for the user to choose from;
    nothing has been downloaded."""

    def __init__(self, key: str, entry: dict, variant: dict):
        self.key, self.entry, self.variant = key, entry, variant
        self.options = [{k: v[k] for k in ("id", "kind", "bytes", "download_bytes", "fit", "suggested")}
                        for v in entry["variants"]]
        super().__init__(f"{key} ({variant['id']}) is not on this Mac: {variant['download_bytes'] / 1e9:.1f} GB to "
                         f"download; choose a variant and approve the download")


def spec_of(st: dict) -> dict:
    """Runtime, revision and quantization of a running engine (from its state; the registry for older states)."""
    if "runtime" in st:
        return {k: st.get(k) for k in ("runtime", "revision", "quantization", "repo", "variant")}
    c = CANDIDATES[st["model_key"]]
    return {"runtime": c["runtime"], "revision": c["revision"], "quantization": c["quantization"], "repo": c["hf"],
            "variant": None}


def start(model_key: str, variant: str | None = None, *, download: bool = False, wait_s: float = 1800) -> dict:
    """Serve one model on loopback. Without ``download=True`` (the user's approval), a model that is not on this Mac
    raises NeedsDownload instead of being fetched."""
    from ris.llm import catalog
    from ris.llm.local import LocalOpenAI

    entry, v = catalog.find(model_key, variant)
    st = running()
    if st and st["model_key"] == model_key and st.get("variant", v["id"]) == v["id"]:
        return st
    if not v["installed"]:
        if not download:
            raise NeedsDownload(model_key, entry, v)
        if not v["fit"]["ok"]:
            raise SystemExit(f"{model_key} {v['id']} does not fit this Mac: {'; '.join(v['fit']['reasons'])}")
        catalog.download(model_key, v["id"], approved=True)
        entry, v = catalog.find(model_key, v["id"])
    if st:
        stop()  # one model at a time: never two models whose footprints together exceed the memory
    (data_dir() / "llm").mkdir(parents=True, exist_ok=True)
    log = open(data_dir() / "llm" / "engine.log", "ab")
    cmd, st = _launch(model_key, entry, v)
    proc = subprocess.Popen(cmd, stdout=log, stderr=log, start_new_session=True)
    st["pid"] = proc.pid
    atomic_write_json(state_path(), st)
    path = st["model_path"]
    probe = LocalOpenAI(path, base_url=f"http://127.0.0.1:{PORT}")
    t0 = time.monotonic()
    while time.monotonic() - t0 < wait_s:
        if proc.poll() is not None:
            state_path().unlink(missing_ok=True)
            raise SystemExit(f"engine exited with {proc.returncode}; see {data_dir() / 'llm' / 'engine.log'}")
        if probe.healthy():
            st["ready_s"] = round(time.monotonic() - t0, 1)
            st["served_model"] = probe.models()[0]
            atomic_write_json(state_path(), st)
            return st
        time.sleep(1)
    stop()
    raise SystemExit("engine did not become ready")


def _launch(model_key: str, entry: dict, v: dict) -> tuple[list[str], dict]:
    """The engine command for an installed variant, and its state record (without the pid). Never downloads."""
    repo, rev = v.get("repo") or entry["repo"], v.get("revision") or entry["revision"]
    if entry["runtime"] == "mlx-lm":
        from huggingface_hub import snapshot_download

        from ris.llm import weights

        try:
            external = weights.installed(repo, rev, v["files"], verify=True)
        except RuntimeError:
            external = None
        path = str(external) if external else snapshot_download(
            repo, revision=rev, allow_patterns=v["files"], local_files_only=True)
        manifest = weights.manifest(repo, rev)
        if not external and manifest.is_file():
            from pathlib import Path
            from ris.common.io import sha256_file

            records = json.loads(manifest.read_text())
            if any(sha256_file(Path(path)/name) != records[name]["sha256"] for name in v["files"]):
                raise OSError("Internal model integrity check failed")
        py = data_dir() / "engines" / "mlx-lm" / "bin" / "python"
        cmd = [str(py), "-m", "mlx_lm.server", "--model", path, "--host", "127.0.0.1", "--port", str(PORT),
               "--chat-template-args", json.dumps({"enable_thinking": False})]
        quant = CANDIDATES[model_key]["quantization"] if v["kind"] == "quantized" else "BF16 (full precision)"
    else:  # Splash, offline: everything it needs was downloaded with approval
        path = f"{repo}:{v['id']}"
        cmd = ["splash", "serve", "--model", path, "--revision", rev, "--host", "127.0.0.1", "--port", str(PORT),
               "--no-webui", "--language-only", "--offline", "--reasoning-effort", "none"]
        if entry["draft"]["revision"]:
            cmd += ["--draft-revision", entry["draft"]["revision"]]
        quant = f"GGUF {v['id']}"
    return cmd, {"model_key": model_key, "variant": v["id"], "model_path": path, "port": PORT,
                 "runtime": entry["runtime"], "repo": repo, "revision": rev, "quantization": quant,
                 "started_utc": time.time()}


def serve_foreground(model_key: str | None = None) -> int:
    """Run one installed model in the foreground, for a service manager (launchd: deploy/launchd). The engine runs
    as a child in this process group; ``stop`` (which signals the group) or SIGTERM ends both and returns 0, so the
    service is not restarted after a deliberate stop. If the engine dies on its own, its exit code is returned and
    the service manager restarts it. A model that is not on this Mac is refused: nothing is downloaded."""
    from ris.llm import catalog
    from ris.llm.local import LocalOpenAI

    last = json.loads(state_path().read_text()).get("model_key") if state_path().is_file() else None
    key = model_key or os.environ.get("RIS_PLAN_L_MODEL") or last or DEFAULT_MODEL
    if running():  # started outside the service (Models page, Plan L on demand): leave it; exit 0, so no restart loop
        print(f"an engine already runs ({running()['model_key']}); the service leaves it alone", flush=True)
        return 0
    entry, v = catalog.find(key, None)
    if not v["installed"]:
        print(f"{key} is not on this Mac; download it with approval first (python -m ris.llm.engine start {key})",
              file=sys.stderr)
        return 4
    cmd, st = _launch(key, entry, v)
    proc = subprocess.Popen(cmd)  # same process group as this wrapper
    st["pid"] = proc.pid
    atomic_write_json(state_path(), st)
    stopping = []

    def _term(signum, _frame):
        stopping.append(signum)
        if proc.poll() is None:
            proc.terminate()

    signal.signal(signal.SIGTERM, _term)
    signal.signal(signal.SIGINT, _term)
    probe, t0 = LocalOpenAI(st["model_path"], base_url=f"http://127.0.0.1:{PORT}"), time.monotonic()
    while proc.poll() is None and not stopping:
        if probe.healthy():
            st["ready_s"], st["served_model"] = round(time.monotonic() - t0, 1), probe.models()[0]
            atomic_write_json(state_path(), st)
            print(f"{key} ready on 127.0.0.1:{PORT} after {st['ready_s']} s", flush=True)
            break
        time.sleep(1)
    try:
        code = proc.wait()
    except KeyboardInterrupt:
        code = proc.wait()
    current = json.loads(state_path().read_text()) if state_path().is_file() else {}
    if current.get("pid") == proc.pid:  # a model started since then keeps its own state
        state_path().unlink(missing_ok=True)
    return 0 if stopping else (code or 1)


DEFAULT_MODEL = "qwen3.5-4b"
_start_lock = __import__("threading").Lock()


def ensure_running(key: str | None = None) -> bool:
    """Plan L on demand: when no model runs, start one that is already on this Mac (RIS_PLAN_L_MODEL, else the last
    one loaded, else the default). Never downloads: a model that is not installed is skipped. True when ready."""
    if provider() is not None:
        return True
    with _start_lock:
        if provider() is not None:
            return True
        last = json.loads(state_path().read_text()).get("model_key") if state_path().is_file() else None
        tried = set()
        for k in (key, os.environ.get("RIS_PLAN_L_MODEL"), last, DEFAULT_MODEL):
            if not k or k in tried:
                continue
            tried.add(k)
            try:
                start(k, wait_s=180)
                if provider() is not None:
                    return True
            except (NeedsDownload, SystemExit, KeyError, OSError):
                continue
    return False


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
    spec = spec_of(st)
    p = LocalOpenAI(st.get("served_model") or st["model_path"], base_url=f"http://127.0.0.1:{st['port']}",
                    runtime=spec["runtime"], revision=spec["revision"], quantization=spec["quantization"],
                    runtime_version=runtime_version(spec["runtime"]), pid=st["pid"],
                    extra_body={"chat_template_kwargs": {"enable_thinking": False}} if spec["runtime"] == "mlx-lm"
                    else None)
    p.key = st["model_key"]
    _ = version  # imported for callers that report package versions
    return p if p.healthy() else None


_VERSIONS: dict[str, str] = {}


def runtime_version(runtime: str) -> str:
    if runtime not in _VERSIONS:
        try:
            if runtime == "mlx-lm":
                out = subprocess.run([str(data_dir() / "engines" / "mlx-lm" / "bin" / "python"), "-c",
                                      "import mlx_lm;print(mlx_lm.__version__)"], capture_output=True, text=True).stdout
                _VERSIONS[runtime] = f"mlx-lm {out.strip()}"
            else:
                out = subprocess.run(["splash", "--version"], capture_output=True, text=True).stdout
                _VERSIONS[runtime] = out.strip() or runtime
        except OSError:
            _VERSIONS[runtime] = runtime
    return _VERSIONS[runtime]


def _ask_and_start(key: str, variant: str | None, assume_yes: bool) -> dict:
    """The command line's download prompt: show the variants, ask whether to download and which one."""
    try:
        return start(key, variant)
    except NeedsDownload as need:
        opts = need.options
        print(f"\n{need.entry['name']} ({need.entry['repo']}) is not on this Mac.")
        for kind, title in (("quantized", "Quantized (smaller and faster, slightly less accurate)"),
                            ("full", "Full precision (the original weights)")):
            group = [o for o in opts if o["kind"] == kind]
            if group:
                print(f"\n  {title}:")
            for o in group:
                n = opts.index(o) + 1
                print(f"   {n:3}. {o['id']:16} {o['bytes'] / 1e9:6.1f} GB, download {o['download_bytes'] / 1e9:5.1f} GB  "
                      + ("fits this Mac" if o["fit"]["ok"] else "does not fit: " + "; ".join(o["fit"]["reasons"]))
                      + ("  (recommended)" if o["suggested"] else ""))
        if assume_yes and variant:
            choice = need.variant
        elif not sys.stdin.isatty():
            raise SystemExit(f"{need}. Run in a terminal to choose, or pass a variant and --yes.") from None
        else:
            if input("\nDownload it? [y/N] ").strip().lower() not in ("y", "yes"):
                raise SystemExit("not downloaded") from None
            kind = "full" if input("Quantized or full precision? [q/f] ").strip().lower().startswith("f") else "quantized"
            group = [o for o in opts if o["kind"] == kind]
            if not group:
                raise SystemExit(f"no {kind} variant is published") from None
            default = next((o for o in reversed(group) if o["fit"]["ok"] and o["suggested"]),
                           next((o for o in reversed(group) if o["fit"]["ok"]), group[0]))
            pick = input(f"Number of the variant [{opts.index(default) + 1}]: ").strip()
            choice = opts[int(pick) - 1] if pick.isdigit() and 0 < int(pick) <= len(opts) else default
            if not choice["fit"]["ok"]:
                raise SystemExit(f"{choice['id']} does not fit: {'; '.join(choice['fit']['reasons'])}") from None
            if input(f"Download {choice['download_bytes'] / 1e9:.1f} GB ({choice['id']}) from Hugging Face? "
                     "[y/N] ").strip().lower() not in ("y", "yes"):
                raise SystemExit("not downloaded") from None
        return start(key, choice["id"], download=True)


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "status"
    if cmd == "start":
        args = [a for a in argv[1:] if a != "--yes"]
        print(json.dumps(_ask_and_start(args[0] if args else "qwen3.5-4b", args[1] if len(args) > 1 else None,
                                        "--yes" in argv)))
    elif cmd == "catalog":
        from ris.llm import catalog

        print(catalog.table())
    elif cmd == "stop":
        stop()
        print("stopped")
    elif cmd == "serve":  # foreground, for launchd: serve [model_key]
        raise SystemExit(serve_foreground(argv[1] if len(argv) > 1 else None))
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
