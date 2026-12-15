"""Local model catalog: what can be loaded, in which variants, what is already on this Mac, and what fits (Plan L).

* **Splash models** are the Unsloth GGUF repositories of the families the installed Splash supports, read from
  Splash's own ``suggested-models.tsv`` and ``families.py`` (never a hand-kept list), with every variant Unsloth
  publishes: the quantized ones (IQ1 ... Q8) and the full-precision original (BF16, the "real" weights). Splash also
  needs its family's DFlash2 draft, which is counted in the download.
* **MLX-LM models** are the registry's MLX candidates: the 4-bit MLX conversion (quantized) and the original
  full-precision repository (Unsloth's copy when it exists).

Nothing is downloaded here. ``download`` runs only with ``approved=True``: the user has been shown the size and has
said yes (the app's Models page, or the prompt of ``python -m ris.llm.engine start``). Files go to the standard
Hugging Face cache, which Splash and MLX-LM both read, so a model is downloaded once.

Sizes and revisions come from the Hugging Face API, cached for a day under var/llm/catalog. Memory fit uses Splash's
published minimum for its suggested variants; for any other variant it is an estimate and says so.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import httpx

from ris.common.io import atomic_write_json
from ris.common.paths import data_dir
from ris.llm import weights as storage

HUB = "https://huggingface.co"
GB = 1e9
DISK_MARGIN = 5 * GB  # always leave this much disk free after a download
FULL = ("BF16", "F16", "F32")
SKIP = re.compile(r"(^|/)(mmproj|imatrix|dspark)|MTP|\.md$|\.png$|\.jpg$|\.gitattributes$", re.I)
QUANT = r"(?:UD-)?(?:I?Q\d[A-Za-z0-9_]*|BF16|F16|F32)"


# ------------------------------------------------------------------------------------------------ this machine
def machine() -> dict:
    """Unified memory and the disk free where the Hugging Face cache lives."""
    try:
        mem = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout.strip())
    except (OSError, ValueError):
        mem = 0
    cache = hub_cache()
    cache.mkdir(parents=True, exist_ok=True)
    return {"memory_bytes": mem, "disk_free_bytes": shutil.disk_usage(cache).free, "cache": str(cache)}


def hub_cache() -> Path:
    from huggingface_hub import constants

    return Path(constants.HF_HUB_CACHE)


# ------------------------------------------------------------------------------------------------ Hugging Face
def _cache_file(repo: str, revision: str | None = None) -> Path:
    return data_dir() / "llm" / "catalog" / (repo.replace("/", "--") + (f"@{revision}" if revision else "") + ".json")


def repo_info(repo: str, *, revision: str | None = None, max_age_s: float = 86400,
              client: httpx.Client | None = None) -> dict | None:
    """{sha, license, files: [{path, size}]} of a public repository at ``revision`` (a pinned commit) or else its
    current commit, or None if it does not exist. Cached for a day (a pinned commit for good); a network failure
    falls back to the cached copy."""
    path = _cache_file(repo, revision)
    if revision:
        max_age_s = float("inf")
    cached = json.loads(path.read_text()) if path.is_file() else None
    if cached and time.time() - cached.get("fetched", 0) < max_age_s:
        return cached["info"]
    http = client or httpx.Client(timeout=30.0, follow_redirects=True)
    try:
        r = http.get(f"{HUB}/api/models/{repo}")
        if r.status_code in (401, 404):
            info = None
        else:
            r.raise_for_status()
            meta = r.json()
            sha = revision or meta.get("sha")
            t = http.get(f"{HUB}/api/models/{repo}/tree/{sha}", params={"recursive": "1"})
            t.raise_for_status()
            info = {"sha": sha, "license": (meta.get("cardData") or {}).get("license"),
                    "files": [{"path": f["path"], "size": f.get("size", 0)} for f in t.json() if f.get("type") == "file"]}
    except httpx.HTTPError:
        if cached:
            return cached["info"]
        raise
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, {"fetched": time.time(), "info": info})
    return info


def gguf_variants(files: list[dict]) -> dict[str, dict]:
    """GGUF files grouped by variant name as Splash takes it after ':' (UD-Q4_K_M, BF16 ...)."""
    out: dict[str, dict] = {}
    for f in files:
        p = f["path"]
        if not p.endswith(".gguf") or SKIP.search(p):
            continue
        if "/" in p:
            name = p.split("/")[0]
            if not re.fullmatch(QUANT, name):  # support folders (assets, old builds) are not variants
                continue
        else:
            m = re.search(r"-(" + QUANT + r")(?:-\d{5}-of-\d{5})?\.gguf$", p)
            if not m:
                continue
            name = m.group(1)
        v = out.setdefault(name, {"files": [], "bytes": 0})
        v["files"].append(p)
        v["bytes"] += f["size"]
    return out


def weight_files(files: list[dict]) -> list[dict]:
    """The files an MLX or transformers repository needs to load (weights, config, tokenizer)."""
    return [f for f in files if not SKIP.search(f["path"])
            and re.search(r"\.(safetensors|json|model|txt|jinja|py|tiktoken)$", f["path"])]


# ------------------------------------------------------------------------------------------------ Splash families
def splash_dir() -> Path | None:
    for cand in (os.environ.get("RIS_SPLASH_LIBEXEC"), "/opt/homebrew/opt/splash/libexec", "/usr/local/opt/splash/libexec"):
        if cand and (Path(cand) / "install" / "suggested-models.tsv").is_file():
            return Path(cand)
    return None


def splash_families() -> list[dict]:
    """Unsloth repositories Splash suggests, with Splash's own minimum memory per suggested variant and the family's
    DFlash2 draft repository."""
    d = splash_dir()
    if d is None:
        return []
    fam_src = (d / "install" / "families.py").read_text()
    drafts = dict(re.findall(r'ModelFamily\(\s*"([^"]+)",\s*"([^"]+)"', fam_src))
    out: dict[str, dict] = {}
    for line in (d / "install" / "suggested-models.tsv").read_text().splitlines():
        if not line or line.startswith("#"):
            continue
        model, name, memory, size, about = (line.split("\t") + [""] * 5)[:5]
        repo, _, variant = model.partition(":")
        if not repo.startswith("unsloth/"):
            continue
        draft = drafts.get(name) or next((r for r in drafts.values() if name.lower() in r.lower()), None)
        e = out.setdefault(repo, {"key": "splash:" + name.lower(), "name": name, "repo": repo, "about": about,
                                  "runtime": "splash", "draft_repo": draft, "suggested": {}})
        e["suggested"][variant] = {"memory_gb": int(memory), "download_gb": int(size)}
    return list(out.values())


# ------------------------------------------------------------------------------------------------ catalog
def _installed(repo: str, sha: str, files: list[str]) -> bool:
    from huggingface_hub import try_to_load_from_cache

    for f in files:
        hit = try_to_load_from_cache(repo, f, revision=sha)
        if not isinstance(hit, str):
            return False
    return bool(files)


def _fit(need_disk: float, weights: float, mach: dict, *, splash_min_gb: int | None, moe: bool,
         known: list[tuple[float, int]] = ()) -> dict:
    """``known``: (bytes, minimum memory GB) of the family's variants Splash lists; a variant at most as large as one
    listed for this Mac fits, and one at least as large as one listed for a bigger Mac does not."""
    disk_ok = need_disk + DISK_MARGIN <= mach["disk_free_bytes"]
    ram = mach["memory_bytes"]
    ram_gb = ram / 2 ** 30
    above = [m for b, m in known if b >= weights and m <= ram_gb + 0.01]
    below = [m for b, m in known if b <= weights and m > ram_gb + 0.01]
    if splash_min_gb is not None:
        mem_ok, basis = splash_min_gb * 2 ** 30 <= ram * 1.001, f"Splash lists this variant for {splash_min_gb} GB Macs"
    elif above:
        mem_ok, basis = True, f"Splash lists a larger variant of this model for {min(above)} GB Macs"
    elif below:
        mem_ok, basis = False, f"Splash lists a smaller variant of this model for {min(below)} GB Macs"
    else:
        need = weights * 1.15 + 2 * GB  # weights, context cache and runtime; a guide, not a measurement
        mem_ok = need <= ram * 0.75
        basis = f"estimate: about {need / GB:.0f} GB" + (" (experts may stream from disk)" if moe else "")
    reasons = []
    if not disk_ok:
        reasons.append(f"needs {need_disk / GB:.1f} GB of disk, {mach['disk_free_bytes'] / GB:.0f} GB free "
                       f"(keeping {DISK_MARGIN / GB:.0f} GB spare)")
    if not mem_ok:
        reasons.append(f"needs more memory than this Mac's {ram / 2 ** 30:.0f} GB ({basis})")
    return {"ok": disk_ok and mem_ok, "disk_ok": disk_ok, "memory_ok": mem_ok, "memory_basis": basis,
            "reasons": reasons}


def catalog(*, refresh: bool = False) -> list[dict]:
    """Every loadable model with its variants, installed state, sizes and fit on this Mac."""
    from ris.llm import engine

    mach = machine()
    age = 0 if refresh else 86400
    out = []
    for fam in splash_families():
        info = repo_info(fam["repo"], max_age_s=age)
        if not info:
            continue
        draft = repo_info(fam["draft_repo"], max_age_s=age) if fam["draft_repo"] else None
        dfiles = weight_files(draft["files"]) if draft else []
        dbytes = sum(f["size"] for f in dfiles)
        d_inst = bool(draft) and _installed(fam["draft_repo"], draft["sha"], [f["path"] for f in dfiles])
        moe = bool(re.search(r"-A\d+B", fam["name"]))
        groups = gguf_variants(info["files"])
        known = [(groups[n]["bytes"], s["memory_gb"]) for n, s in fam["suggested"].items() if n in groups]
        variants = []
        for name, v in sorted(groups.items(), key=lambda kv: kv[1]["bytes"]):
            inst = _installed(fam["repo"], info["sha"], v["files"])
            need = (0 if inst else v["bytes"]) + (0 if d_inst else dbytes)
            sugg = fam["suggested"].get(name)
            variants.append({"id": name, "kind": "full" if name in FULL else "quantized", "bytes": v["bytes"],
                             "download_bytes": need, "installed": inst and (d_inst or not draft),
                             "suggested": bool(sugg), "files": v["files"],
                             "fit": _fit(need, v["bytes"], mach, splash_min_gb=sugg and sugg["memory_gb"], moe=moe,
                                         known=known)})
        out.append({**{k: fam[k] for k in ("key", "name", "repo", "about", "runtime", "draft_repo")},
                    "revision": info["sha"], "license": info.get("license"),
                    "draft": {"repo": fam["draft_repo"], "revision": draft and draft["sha"], "bytes": dbytes,
                              "installed": d_inst, "files": [f["path"] for f in dfiles]},
                    "variants": variants})
    external = storage.root()
    if external:
        mach = {**mach, "disk_free_bytes": shutil.disk_usage(external).free}
    for key, spec in engine.CANDIDATES.items():
        if spec["runtime"] != "mlx-lm":
            continue
        variants = []
        base = re.sub(r"-(4|8)bit$", "", spec["hf"].split("/", 1)[1])
        for kind, repo in (("quantized", spec["hf"]), ("full", None)):
            pinned = spec["revision"] if kind == "quantized" else None
            if repo is None:  # the original weights: Unsloth's copy when it exists, else the publisher's
                for cand in (f"unsloth/{base}", f"Qwen/{base}" if base.lower().startswith("qwen") else f"google/{base}"):
                    if repo_info(cand, max_age_s=age):
                        repo = cand
                        break
                if repo is None:
                    continue
            info = repo_info(repo, revision=pinned, max_age_s=age)
            if not info:
                continue
            files = weight_files(info["files"])
            size = sum(f["size"] for f in files)
            names = [f["path"] for f in files]
            inst = bool(storage.installed(repo, info["sha"], names)) or _installed(repo, info["sha"], names)
            variants.append({"id": "4bit" if kind == "quantized" and "4bit" in repo else ("8bit" if kind == "quantized" else "BF16"),
                             "kind": kind, "repo": repo, "revision": info["sha"], "bytes": size,
                             "download_bytes": 0 if inst else size, "installed": inst, "suggested": kind == "quantized",
                             "files": [f["path"] for f in files], "license": info.get("license"),
                             "fit": _fit(0 if inst else size, size, mach, splash_min_gb=None, moe=False)})
        out.append({"key": key, "name": f"{spec['family']} {spec['parameters']}", "repo": spec["hf"],
                    "about": spec["role"], "runtime": "mlx-lm", "license": spec["license"], "variants": variants})
    return out


def find(key: str, variant: str | None = None, *, refresh: bool = False) -> tuple[dict, dict]:
    """The catalog entry and variant for a key; without a variant, the installed one, else the largest suggested
    one that fits, else the smallest quantized one."""
    entry = next((e for e in catalog(refresh=refresh) if e["key"] == key), None)
    if entry is None:
        raise KeyError(f"unknown model {key!r}")
    vs = entry["variants"]
    if variant:
        v = next((x for x in vs if x["id"] == variant), None)
        if v is None:
            raise KeyError(f"{key} has no variant {variant!r}; variants: {', '.join(x['id'] for x in vs)}")
        return entry, v
    for pick in ([x for x in vs if x["installed"]], [x for x in vs if x["suggested"] and x["fit"]["ok"]][::-1],
                 [x for x in vs if x["kind"] == "quantized"]):
        if pick:
            return entry, pick[0]
    return entry, vs[0]


# ------------------------------------------------------------------------------------------------ download
_progress: dict[str, dict] = {}
_lock = threading.Lock()


def progress() -> dict[str, dict]:
    with _lock:
        return {k: dict(v) for k, v in _progress.items()}


def _cached_bytes(repo: str) -> int:
    folder = hub_cache() / ("models--" + repo.replace("/", "--")) / "blobs"
    return sum(p.stat().st_size for p in folder.glob("*")) if folder.is_dir() else 0


def download(key: str, variant: str, *, approved: bool) -> dict:
    """Download one variant (and Splash's draft) into the Hugging Face cache. Refused without approval, and refused
    when it would leave less than DISK_MARGIN free."""
    if not approved:
        raise PermissionError("downloading a model needs the user's approval of its size")
    from huggingface_hub import snapshot_download

    entry, v = find(key, variant)
    if v["installed"]:
        return {"key": key, "variant": variant, "status": "installed", "bytes": 0}
    if not v["fit"]["disk_ok"]:
        raise OSError("; ".join(v["fit"]["reasons"]))
    parts = [(v.get("repo") or entry["repo"], v.get("revision") or entry["revision"], v["files"])]
    if entry["runtime"] == "splash" and entry["draft"]["repo"] and not entry["draft"]["installed"]:
        parts.append((entry["draft"]["repo"], entry["draft"]["revision"], entry["draft"]["files"]))
    external = storage.target(*parts[0]) if entry["runtime"] == "mlx-lm" else None
    if entry["runtime"] == "mlx-lm" and not external and (data_dir() / "llm/expansion.json").exists():
        raise OSError("Reconnect the configured model drive before downloading")
    tag = f"{key}:{variant}"
    start = {repo: _cached_bytes(repo) for repo, _, _ in parts}
    with _lock:
        _progress[tag] = {"key": key, "variant": variant, "status": "downloading", "done_bytes": 0,
                          "total_bytes": v["download_bytes"], "started": time.time()}
    stop = threading.Event()

    def watch():
        while not stop.wait(2):
            done = (sum(f.stat().st_size for f in external.rglob("*") if f.is_file()) if external
                    else sum(_cached_bytes(r) - start[r] for r, _, _ in parts))
            with _lock:
                _progress[tag]["done_bytes"] = max(0, done)

    threading.Thread(target=watch, daemon=True).start()
    try:
        for repo, rev, files in parts:
            if external:
                snapshot_download(repo, revision=rev, allow_patterns=files, local_dir=external)
                storage.record(repo, rev, files, external)
            else:
                snapshot_download(repo, revision=rev, allow_patterns=files)
    except Exception as exc:  # noqa: BLE001 - reported to the user, partial files stay resumable in the cache
        with _lock:
            _progress[tag].update(status="failed", error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        stop.set()
    with _lock:
        _progress[tag].update(status="installed", done_bytes=v["download_bytes"])
    return {"key": key, "variant": variant, "status": "installed", "bytes": v["download_bytes"]}


def table() -> str:
    """The catalog as text, for the command line."""
    lines = []
    for e in catalog():
        lines.append(f"\n{e['key']}  ({e['runtime']}, {e['repo']}, license {e.get('license')})  {e['about']}")
        for v in e["variants"]:
            mark = "on this Mac" if v["installed"] else ("fits" if v["fit"]["ok"] else "does not fit")
            lines.append(f"   {v['id']:18} {v['kind']:9} {v['bytes'] / GB:6.1f} GB  "
                         f"download {v['download_bytes'] / GB:5.1f} GB  {mark}"
                         + (f"  [{'; '.join(v['fit']['reasons'])}]" if not v["fit"]["ok"] and not v["installed"] else ""))
    return "\n".join(lines)


if __name__ == "__main__":
    print(table())
