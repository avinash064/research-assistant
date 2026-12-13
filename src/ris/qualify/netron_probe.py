"""P3.10 (N01): verify the Netron source-audit claims against the pinned clone.

Run: python -m ris.qualify.netron_probe
Every claim the RIS integration relies on is checked in the source itself, with the file and the text matched,
so an upgrade that changes one of them fails here instead of silently. Nothing from the clone is executed.
Exit 0: all claims hold. Exit 1: a claim failed. Exit 3: the pinned clone is missing.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from ris.common.io import atomic_write_json, utc_now
from ris.common.paths import data_dir

REPO = "https://github.com/lutzroeder/netron"
TAG = "v9.4.0"
COMMIT = "66395848d534d2488f1e1bc7ae27d46b37e38063"

# (claim id, file under source/, text that must be present, why RIS depends on it)
CLAIMS = [
    ("unpackaged_version", "index.html", '<meta name="version" content="0.0.0">',
     "served from source the app is unpackaged, so telemetry never starts"),
    ("no_build_date", "index.html", '<meta name="date" content="">',
     "empty date: the 180-day 'please update' lock never triggers"),
    ("telemetry_gated", "browser.js", "if (this._environment.packaged) {",
     "Google Analytics start is gated on a packaged build"),
    ("send_needs_session", "base.js", "if (this._session) {",
     "events are dropped while no telemetry session exists"),
    ("consent_cookie_skips_ipinfo", "browser.js", "if (this._getCookie('consent') || this._getCookie('_ga')) {",
     "a pre-set consent cookie skips the ipinfo.io lookup and the cookie dialog"),
    ("url_parameter", "browser.js", "const url = hash ? hash : params.get('url');",
     "models open from a same-origin URL parameter; no other embedding API is assumed"),
    ("identifier_parameter", "browser.js", "const identifier = params.get('identifier') || null;",
     "the file name hint selects the parser for extension-less URLs"),
    ("page_csp", "index.html", "script-src 'self'; frame-src 'none'",
     "the page only runs its own scripts"),
    ("worker_relative", "browser.js", "return new window.Worker(`${id}.js`, { type: 'module' });",
     "the layout worker loads from the same origin"),
    ("onnx_format", "view.js", "this.register('./onnx', ['.onnx'", "ONNX parser registered"),
    ("pytorch_formats", "view.js", "'.pt2', '.pyt'", "TorchScript .pt and torch.export .pt2 registered"),
    ("safetensors_format", "view.js", "this.register('./safetensors', ['.safetensors'", "safetensors registered"),
    ("openvino_format", "view.js", "this.register('./openvino', ['.xml', '.bin']);", "OpenVINO IR registered"),
    ("tf_format", "view.js", "this.register('./tf', ['.pb'", "TensorFlow registered"),
    ("python_server_enables_telemetry", "server.py", "<meta name=\"version\" content=\"' + __version__ + '\">",
     "the pip/Python server rewrites the version, which turns telemetry on: not used by RIS"),
]
MIT_FIRST_LINE = "MIT License"


def clone_dir() -> Path:
    return data_dir() / "vendor" / "src" / "netron"


def main() -> None:
    root = clone_dir()
    report: dict = {"task": "P3.10", "repo": REPO, "tag": TAG, "expected_commit": COMMIT, "checked_utc": utc_now(),
                    "clone": str(root), "claims": [], "problems": []}
    if not (root / ".git").exists():
        print(f"pinned clone missing: git clone --depth 1 --branch {TAG} {REPO} {root}")
        raise SystemExit(3)
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True).stdout
    report["commit"], report["clean"] = head, not dirty.strip()
    if head != COMMIT:
        report["problems"].append(f"HEAD {head} != pinned {COMMIT}")
    if dirty.strip():
        report["problems"].append("clone has local modifications")
    lic = (root / "LICENSE").read_text()
    report["license"] = {"spdx": "MIT" if lic.startswith(MIT_FIRST_LINE) else "UNKNOWN",
                         "sha256": hashlib.sha256(lic.encode()).hexdigest()}
    if report["license"]["spdx"] != "MIT":
        report["problems"].append("LICENSE is not MIT")
    for cid, rel, needle, why in CLAIMS:
        text = (root / "source" / rel).read_text(errors="replace")
        line = next((i + 1 for i, ln in enumerate(text.splitlines()) if needle in ln), None)
        report["claims"].append({"id": cid, "file": f"source/{rel}", "line": line, "holds": line is not None,
                                 "why": why})
        if line is None:
            report["problems"].append(f"{cid}: not found in source/{rel}")
    out = data_dir() / "probes" / "netron" / "P3.10-report.json"
    atomic_write_json(out, report)
    for c in report["claims"]:
        print(f"{'OK ' if c['holds'] else 'BAD'} {c['id']:34} {c['file']}:{c['line']}")
    print(json.dumps({"commit": head[:12], "license": report["license"]["spdx"], "problems": report["problems"],
                      "report": str(out)}))
    sys.exit(0 if not report["problems"] else 1)


if __name__ == "__main__":
    main()
