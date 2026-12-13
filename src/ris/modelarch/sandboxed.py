"""P3.19 / P3.20: graphs from official paper code, run only inside the qualified sandbox (P3.18).

Trusted side. Everything that touches the network or the shared data folder happens here, outside the sandbox:

1. The pinned clone is checked: HEAD equals the discovery commit and the tree is clean.
2. Weights are fetched from the source the official repository names, with an identity check:
   * ``readme_drive_folder``: the README links a Google Drive folder and names the checkpoint file. The folder
     listing is saved, the file id is read from it, and the download must not be an HTML page. Identity is then
     checked inside the sandbox: the checkpoint must load into the official model with no missing or unexpected
     keys.
   * ``package_table``: the package's own weight table (at the pinned commit) gives URL and MD5; the MD5 must match.
   * torch hub files that the official constructor asks for are fetched from torchvision's weight registry and must
     match the sha256 prefix in their file name.
3. The job runs in the sandbox (``ris.modelarch.sandbox_worker``): no network, reads only the clone, the runtime,
   RIS's ``src`` and the granted weight files; writes only its run folder.
4. Its output is untrusted data: ``result.json`` is size-limited, artifact files must be regular files inside the
   output folder, and every sha256 is recomputed here. Only then are artifacts moved into the model folder and the IR
   built (ONNX parsed as data; ONNX Runtime runs standard operators only).
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import types
from datetime import datetime, timezone
from pathlib import Path

from ris.modelarch.adapters import (CheckpointAdapter, Outcome, Result, SafetensorsAdapter, TensorFlowAdapter,
                                    file_record, sha256_file)
from ris.modelarch.parity import parity_ok, selection_conditioned, topk_references
from ris.modelarch.sandbox import base_policy, clean_env, run, sandbox_site, venv_python

MAX_RESULT_BYTES = 10 * 2**20
MAX_ARTIFACT_BYTES = 4 * 2**30
MAX_DOWNLOAD_BYTES = 3 * 2**30
APPROVAL = "docs/approvals/2026-12-14-sandboxed-model-code.md"


class SandboxJobError(RuntimeError):
    pass


# ------------------------------------------------------------------------------------------- clone
def ensure_clone(url: str, commit: str, dest: Path) -> Path:
    if not dest.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "clone", "-q", "--filter=blob:none", url, str(dest)],
                       check=True)
        subprocess.run(["git", "-C", str(dest), "-c", "advice.detachedHead=false", "checkout", "-q", commit],
                       check=True)
    head = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"], capture_output=True, text=True,
                          check=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(dest), "status", "--porcelain"], capture_output=True, text=True,
                           check=True).stdout.strip()
    if head != commit:
        from ris.modelarch.export import IdentityError

        raise IdentityError(f"{dest.name}: HEAD {head} is not the discovery commit {commit}")
    if dirty:
        from ris.modelarch.export import IdentityError

        raise IdentityError(f"{dest.name}: working tree has local changes; refusing to run it")
    return dest


# ------------------------------------------------------------------------------------------- downloads
def _stream(url: str, dest: Path, *, params: dict | None = None, hashes=("sha256",)) -> dict:
    """Download to ``dest`` (atomic rename). Refuses HTML responses and anything over MAX_DOWNLOAD_BYTES."""
    import httpx

    from ris.sources.http import USER_AGENT

    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    hs = {h: hashlib.new(h) for h in hashes}
    size = 0
    with httpx.stream("GET", url, params=params, follow_redirects=True, timeout=600,
                      headers={"User-Agent": USER_AGENT}) as r:
        r.raise_for_status()
        if r.headers.get("content-type", "").startswith("text/html"):
            body = r.read()[:200_000].decode(errors="replace")
            return {"html": body}
        with open(part, "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                size += len(chunk)
                if size > MAX_DOWNLOAD_BYTES:
                    f.close()
                    part.unlink()
                    raise SandboxJobError(f"{url}: download exceeds {MAX_DOWNLOAD_BYTES} bytes")
                f.write(chunk)
                for h in hs.values():
                    h.update(chunk)
    part.rename(dest)
    return {h: v.hexdigest() for h, v in hs.items()} | {"size_bytes": size}


def fetch_drive_checkpoint(model_id: str, clone: Path, file: str, data: Path) -> dict:
    from ris.modelarch.export import IdentityError

    readme = (clone / "README.md").read_text(errors="replace")
    line = next((ln for ln in readme.splitlines() if file in ln and "drive.google.com/drive/folders/" in ln), None)
    if line is None:
        raise IdentityError(f"README at the pinned commit names no Drive folder for {file}")
    folder = re.search(r"drive\.google\.com/drive/folders/([\w-]+)", line).group(1)
    dest_dir = data / "models" / "official" / model_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    listing_url = f"https://drive.google.com/embeddedfolderview?id={folder}"
    import httpx

    from ris.sources.http import USER_AGENT

    html = httpx.get(listing_url, timeout=60, headers={"User-Agent": USER_AGENT}, follow_redirects=True).text[:2_000_000]
    (dest_dir / "drive-folder-listing.html").write_text(html)
    entries = re.findall(r'<a href="https://drive\.google\.com/file/d/([\w-]+)/view[^"]*"[^>]*>.*?'
                         r'<div class="flip-entry-title">([^<]+)</div>', html, re.S)
    ids = [fid for fid, title in entries if title.strip() == file]
    if len(ids) != 1:
        raise IdentityError(f"Drive folder {folder} lists {len(ids)} files named {file}")
    dest = dest_dir / file
    if not dest.exists():
        got = _stream("https://drive.usercontent.google.com/download", dest,
                      params={"id": ids[0], "export": "download", "confirm": "t"})
        if "html" in got:  # an interstitial page: follow its form once
            action = re.search(r'<form[^>]+action="([^"]+)"', got["html"])
            inputs = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', got["html"]))
            if not action or not inputs:
                raise IdentityError("Google Drive returned an HTML page instead of the checkpoint")
            got = _stream(action.group(1).replace("&amp;", "&"), dest, params=inputs)
            if "html" in got:
                raise IdentityError("Google Drive returned an HTML page instead of the checkpoint (after confirm)")
    return {"url": f"https://drive.google.com/file/d/{ids[0]}/view", "name": file,
            "readme_folder": f"https://drive.google.com/drive/folders/{folder}",
            "folder_listing_sha256": hashlib.sha256(html.encode()).hexdigest(),
            "sha256": sha256_file(dest), "size_bytes": dest.stat().st_size, "path": dest,
            "identity": ("file named in the official README, taken from the Drive folder that README links; "
                         "the strict state-dict load into the official model is checked in the sandbox")}


def fetch_package_table(model_id: str, clone: Path, table: str, member: str, data: Path) -> dict:
    from ris.modelarch.export import IdentityError

    text = (clone / table).read_text()
    m = re.search(re.escape(member) + r'\s*=\s*ModelWeightAsset\(\s*"([^"]+)",\s*"([^"]+)",\s*"([0-9a-f]{32})"', text)
    if not m:
        raise IdentityError(f"{table} at the pinned commit has no {member} entry")
    name, url, md5 = m.groups()
    dest = data / "models" / "official" / model_id / name
    if not dest.exists():
        got = _stream(url, dest, hashes=("md5",))
        if "html" in got or got["md5"] != md5:
            dest.unlink(missing_ok=True)
            raise IdentityError(f"{url}: MD5 {got.get('md5')} != package table {md5}")
    digest_md5 = hashlib.md5(dest.read_bytes()).hexdigest()  # noqa: S324 - the publisher's own integrity hash
    if digest_md5 != md5:
        raise IdentityError(f"stored {name}: MD5 {digest_md5} != package table {md5}")
    return {"url": url, "name": name, "md5": digest_md5, "expected_md5": md5, "sha256": sha256_file(dest),
            "size_bytes": dest.stat().st_size, "path": dest,
            "identity": f"MD5 equals {member} in {table} at the pinned commit"}


def fetch_torch_hub(ref: str, data: Path) -> dict:
    """``ResNet50_Weights.IMAGENET1K_V1`` -> torchvision's URL; the file name's hash prefix must match the sha256."""
    from ris.modelarch.export import IdentityError
    import torchvision.models as tvm

    enum_name, member = ref.split(".")
    url = getattr(getattr(tvm, enum_name), member).url
    name = url.rsplit("/", 1)[1]
    prefix = re.search(r"-([0-9a-f]{8,})\.", name).group(1)
    dest = data / "models" / "official" / "torch_hub" / name
    if not dest.exists():
        got = _stream(url, dest)
        if "html" in got or not got["sha256"].startswith(prefix):
            dest.unlink(missing_ok=True)
            raise IdentityError(f"{url}: sha256 does not start with the file-name prefix {prefix}")
    digest = sha256_file(dest)
    if not digest.startswith(prefix):
        raise IdentityError(f"stored {name}: sha256 does not start with {prefix}")
    return {"ref": ref, "url": url, "name": name, "sha256": digest, "path": dest}


# ------------------------------------------------------------------------------------------- the job
def run_job(model_id: str, spec: dict, clone: Path, commit: str, weights: Path, hub: list[dict], data: Path,
            root: Path, *, timeout: float = 3600) -> tuple[dict, dict, Path]:
    sb = spec["sandboxed"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = data / "sandbox" / "runs" / f"{model_id}-{stamp}"
    out = run_dir / "out"
    out.mkdir(parents=True)
    hub_dir = run_dir / "home" / ".cache" / "torch" / "hub" / "checkpoints"
    hub_dir.mkdir(parents=True)
    for h in hub:  # read-only grant on the verified file; the link itself is inside the run folder
        (hub_dir / h["name"]).symlink_to(h["path"])
    (run_dir / "in").mkdir()
    weights_link = run_dir / "in" / weights.name
    weights_link.symlink_to(weights)
    job = {"model_id": model_id, "builder": sb["builder"], "code_root": str(clone), "config": sb.get("config"),
           "variant": sb.get("variant"), "weights": str(weights_link), "input_shape": spec["input_shape"],
           "outputs": spec["outputs"], "out_dir": str(out), "ris_root": str(root),
           "vendor_roots": {str(clone): [sb["label"], commit]}, "threads": 6}
    job_path = run_dir / "job.json"
    job_path.write_text(json.dumps(job, indent=1))
    policy = base_policy(run_dir, extra_read=[root / "src", clone],
                         read_files=[weights, *[h["path"] for h in hub]])
    env = clean_env(run_dir, pythonpath=[root / "src", sandbox_site()])
    meta = run([str(venv_python()), "-s", "-B", "-m", "ris.modelarch.sandbox_worker", str(job_path)], policy,
               env=env, cwd=run_dir, timeout=timeout, log_path=run_dir / "worker.log")
    res_path = out / "result.json"
    if not res_path.is_file() or res_path.is_symlink() or res_path.stat().st_size > MAX_RESULT_BYTES:
        raise SandboxJobError(f"sandbox job wrote no usable result.json (exit {meta['exit_code']}); "
                              f"see {meta['log']}")
    return meta, json.loads(res_path.read_text()), run_dir


def ingest(model_id: str, result: dict, run_dir: Path, data: Path) -> tuple[list[dict], Path | None, object]:
    """Move verified artifacts into the model folder; recompute every record. Returns results, onnx path, example."""
    import numpy as np

    out = (run_dir / "out").resolve()
    dest_dir = data / "models" / "exports" / model_id
    dest_dir.mkdir(parents=True, exist_ok=True)
    results, onnx_path = [], None
    for r in result.get("results", []):
        files = []
        for f in r.get("files", []):
            name = Path(str(f.get("name", ""))).name
            src = out / name
            if (not name or src.is_symlink() or not src.is_file() or src.resolve().parent != out
                    or src.stat().st_size > MAX_ARTIFACT_BYTES):
                raise SandboxJobError(f"artifact {name!r} is not a regular file inside the job output")
            if sha256_file(src) != f.get("sha256"):
                raise SandboxJobError(f"artifact {name}: sha256 differs from the job's own record")
            dest = dest_dir / name
            shutil.move(str(src), dest)
            files.append(file_record(dest, data))
            if name.endswith(".onnx"):
                onnx_path = dest
        results.append({**r, "files": files, "ran_in": "sandbox"})
    ex = out / "example.npy"
    example = np.load(ex, allow_pickle=False) if ex.is_file() and not ex.is_symlink() else None
    for ref in out.glob("reference_*.npy"):  # PyTorch outputs, kept for parity diagnostics
        if ref.is_file() and not ref.is_symlink():
            shutil.move(str(ref), dest_dir / ref.name)
    return results, onnx_path, example


# ------------------------------------------------------------------------------------------- orchestration
def export_sandboxed(model_id: str, spec: dict, paper: dict, manifest: dict, data: Path, root: Path) -> dict:
    from ris.modelarch.export import ExportContext, _artifact, _finish, fetch_hf

    sb = spec["sandboxed"]
    off = paper["official_repository"]
    commit = off["commit"]
    clone = ensure_clone(off["url"], commit, data / "vendor" / "src" / sb["clone"])
    ctx = ExportContext(model_id, spec, paper, data, root)
    artifacts: list[dict] = []
    if ctx.hf:
        manifest["source"] = {"hf_repo": spec["hf_repo"], "revision": ctx.hf["revision"],
                              "classification": ctx.hf["classification"], "reason": ctx.hf["reason"],
                              "ported_by": ctx.hf.get("ported_by"), "license": ctx.hf.get("license"),
                              "files": fetch_hf(ctx)}
        manifest["results"].append(SafetensorsAdapter().run(ctx).as_dict())
    w = sb["weights"]
    if w["kind"] == "readme_drive_folder":
        weights = fetch_drive_checkpoint(model_id, clone, w["file"], data)
    else:
        weights = fetch_package_table(model_id, clone, w["table"], w["member"], data)
    ctx.official_checkpoint = weights["path"]
    manifest["official_checkpoint"] = {k: v for k, v in weights.items() if k != "path"}
    ck = CheckpointAdapter().run(ctx)
    manifest["results"].append(ck.as_dict())
    hub = [fetch_torch_hub(ref, data) for ref in sb.get("torch_hub", [])]
    print(f"  weights            {weights['name']} sha256 {weights['sha256'][:16]} ({weights['identity'][:60]}…)")
    meta, result, run_dir = run_job(model_id, spec, clone, commit, weights["path"], hub, data, root)
    print(f"  sandbox job        exit {meta['exit_code']} in {meta['seconds']} s"
          f"{' (killed by time limit)' if meta['killed_by_timeout'] else ''}")
    graph_results, onnx_path, example = ingest(model_id, result, run_dir, data) if result.get("ok") else ([], None, None)
    dest = data / "models" / "exports" / model_id
    for r in graph_results:  # a failed plain parity on a top-k detector: check with the selection held fixed
        if (r["adapter"] == "onnx" and r["outcome"] == "ok" and not (r.get("parity") or {}).get("passed")
                and onnx_path is not None and example is not None):
            import numpy as np

            reference = {n: np.load(dest / f"reference_{n}.npy", allow_pickle=False) for n in spec["outputs"]
                         if (dest / f"reference_{n}.npy").is_file()}
            r["parity"]["selection_conditioned"] = selection_conditioned(
                onnx_path, {"pixel_values": example}, reference, topk_references(dest))
    manifest["results"] += graph_results
    for r in graph_results:
        sc = (r.get("parity") or {}).get("selection_conditioned")
        print(f"  {r['adapter']:18} {r['outcome']:11} "
              f"{'parity ' + str((r.get('parity') or {}).get('passed')) if r.get('parity') else r.get('reason', '')[:110]}"
              f"{'; selection-conditioned ' + str(sc.get('passed')) if sc else ''}")
    manifest["results"].append(TensorFlowAdapter().run(ctx).as_dict())
    manifest["results"].append(Result("openvino", Outcome.UNAVAILABLE,
                                      reason="openvino is not installed; it can convert the exported ONNX").as_dict())
    load = result.get("load") or {}
    manifest["sandbox"] = {
        "approval": APPROVAL, "qualification": "probes/sandbox/P3.18-qualification.json",
        "code": {"repository": off["url"], "commit": commit, "clone": str(clone.relative_to(data))},
        "run": str(run_dir.relative_to(data)), "exit_code": meta["exit_code"], "seconds": meta["seconds"],
        "killed_by_timeout": meta["killed_by_timeout"], "profile": str(Path(meta["profile"]).relative_to(data)),
        "log": str(Path(meta["log"]).relative_to(data)), "substitutions": result.get("substitutions", []),
        "load": load, "error": result.get("error"), "torch_hub": [{k: v for k, v in h.items() if k != "path"}
                                                                   for h in hub],
    }
    identity_ok = load.get("strict", True) is not False
    if not identity_ok:
        manifest["identity_error"] = (f"checkpoint did not load strictly: {len(load.get('missing_keys', []))} missing,"
                                      f" {len(load.get('unexpected_keys', []))} unexpected keys")
    src_label = f"{off.get('canonical') or off['url']}@{commit[:12]}"
    for r in manifest["results"]:
        if r["outcome"] != "ok":
            continue
        for f in r["files"]:
            if r["adapter"] == "safetensors":
                artifacts.append(_artifact(f, role="weights", provenance=ctx.hf["classification"],
                                           classification=ctx.hf["classification"],
                                           origin=f"{spec['hf_repo']}@{ctx.hf['revision'][:8]}", graph=False,
                                           label=f"{spec['hf_repo']}@{ctx.hf['revision'][:8]} safetensors",
                                           init="pretrained"))
            elif r["adapter"] == "pytorch-checkpoint":
                artifacts.append(_artifact(f, role="weights", provenance="official", classification="official",
                                           origin=weights["url"], graph=False, init="pretrained",
                                           label=("Official checkpoint (named in the official README)"
                                                  if w["kind"] == "readme_drive_folder"
                                                  else "Official weights (package weight table, MD5 checked)")))
            elif r.get("graph") and r.get("format") != "fx-text" and parity_ok(r):
                artifacts.append(_artifact(f, role="graph", provenance="exported", classification="exported_by_ris",
                                           graph=True, init="pretrained",
                                           origin=f"{r['config'].get('exporter', r['adapter'])} from official code "
                                                  f"{src_label}, run in the RIS sandbox",
                                           label=f"{r['format'].upper()} graph exported by RIS (official code)"
                                                 + ("" if (r.get("parity") or {}).get("passed")
                                                    else ", parity with the same top-k selection")))
    graph_ok = [r for r in graph_results if r.get("graph") and r["outcome"] == "ok" and parity_ok(r)]
    weights_ok = [r for r in manifest["results"] if not r.get("graph") and r["outcome"] == "ok"]
    if graph_ok and identity_ok:
        manifest["status"], manifest["plan"] = "graph_exported", "A+B" if weights_ok else "B"
    elif weights_ok:
        manifest["status"], manifest["plan"] = "weights_only", "A"
        manifest["status_reason"] = (manifest.get("identity_error") or result.get("error")
                                     or "no graph exporter reached output parity in the sandbox")
    else:
        manifest["status"], manifest["plan"] = "conceptual_only", "C"
        manifest["status_reason"] = result.get("error") or "no artifact could be opened"
    fin_ctx = None
    onnx_ok = any(r["adapter"] == "onnx" and r in graph_ok for r in graph_results)
    if onnx_path is not None and example is not None and onnx_ok and identity_ok:
        import torch

        fin_ctx = types.SimpleNamespace(onnx_path=onnx_path, example=torch.from_numpy(example))
    return _finish(model_id, spec, paper, manifest, artifacts, data, fin_ctx)
