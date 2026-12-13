"""N04/N08 render probe: open every registered artifact in the self-hosted Netron (headless) and inspect it.

Run: python -m ris.modelarch.netron_render [--base http://127.0.0.1:8765] [model_id ...]
Needs RIS Studio running (it serves /netron/ and /models/). Uses Quarto's chrome-headless-shell or $RIS_CHROME.

Per artifact the rendered DOM is inspected: ``graph-node`` elements are counted and Netron's message text is read.
An artifact passes when Netron shows no error and renders at least one node. An ONNX graph must render exactly as
many nodes as the Architecture IR has operators. The primary graph is also screenshotted as visual evidence.
Results go to the registry (``netron_ok``) and $RIS_DATA_DIR/probes/netron/render-report.json.
Exit 0: every artifact passed. Exit 1: one failed. Exit 3: no browser or studio.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

import httpx

from ris.common.io import atomic_write_json, utc_now
from ris.common.paths import data_dir

ERROR_WORDS = re.compile(r"error|unsupported|invalid|failed|unknown|cannot", re.I)


def chrome() -> str | None:
    cand = [os.environ.get("RIS_CHROME"),
            str(Path.home() / "Library/Application Support/quarto/chrome-headless-shell/"
                "chrome-headless-shell-mac-arm64/chrome-headless-shell"),
            shutil.which("chrome-headless-shell"), shutil.which("chromium"), shutil.which("google-chrome")]
    return next((c for c in cand if c and Path(c).exists()), None)


def netron_url(base: str, art: dict) -> str:
    return (f"{base}/netron/index.html?url={quote(f'/models/{art['id']}/{art['name']}', safe='')}"
            f"&identifier={quote(art['name'], safe='')}")


def _run(browser: str, url: str, args: list[str], budget_ms: int) -> str:
    with tempfile.TemporaryDirectory() as prof:
        proc = subprocess.run([browser, "--headless", "--disable-gpu", "--hide-scrollbars", "--window-size=1600,1000",
                               f"--virtual-time-budget={budget_ms}", f"--user-data-dir={prof}", *args, url],
                              capture_output=True, text=True, timeout=budget_ms / 1000 + 180)
    return proc.stdout


def inspect(browser: str, url: str, budget_ms: int = 120_000) -> dict:
    dom = _run(browser, url, ["--dump-dom"], budget_ms)
    message = " ".join(m.strip() for m in re.findall(r'id="message-text"[^>]*>([^<]*)', dom)).strip()
    nodes = len(re.findall(r'class="node graph-node"', dom))
    error = message if message and ERROR_WORDS.search(message) else None
    return {"graph_nodes": nodes, "message": message or None, "error": error, "dom_bytes": len(dom)}


class PipeCDP:
    """Chrome DevTools Protocol over --remote-debugging-pipe (fd 3 in, fd 4 out): no websocket library needed.

    ``--screenshot`` returns before Netron finishes loading, so the screenshot waits in real time until Netron
    reports the graph as shown (``body.default``) and the node count is stable.
    """

    def __init__(self, browser: str, width: int = 1600, height: int = 1000):
        self._prof = tempfile.TemporaryDirectory()
        cmd_r, self._cmd_w = os.pipe()
        self._res_r, res_w = os.pipe()

        def child():  # runs in the browser process before exec: put the pipes on fds 3 and 4
            a, b = os.dup(cmd_r), os.dup(res_w)  # temporary copies: a pipe may already sit on fd 3 or 4
            os.dup2(a, 3)
            os.dup2(b, 4)
            os.set_inheritable(3, True)
            os.set_inheritable(4, True)

        self.proc = subprocess.Popen([browser, "--headless", "--disable-gpu", "--hide-scrollbars",
                                      "--remote-debugging-pipe", f"--user-data-dir={self._prof.name}",
                                      f"--window-size={width},{height}", "about:blank"],
                                     preexec_fn=child, close_fds=False, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        os.close(cmd_r)
        os.close(res_w)
        self._buf, self._id, self.session = b"", 0, None
        self.size = (width, height)

    def send(self, method: str, params: dict | None = None, *, session: bool = True, timeout: float = 120) -> dict:
        import select

        self._id += 1
        msg = {"id": self._id, "method": method, "params": params or {}}
        if session and self.session:
            msg["sessionId"] = self.session
        os.write(self._cmd_w, json.dumps(msg).encode() + b"\0")
        deadline = time.monotonic() + timeout
        while True:
            while b"\0" in self._buf:
                raw, self._buf = self._buf.split(b"\0", 1)
                reply = json.loads(raw)
                if reply.get("id") == self._id:
                    if "error" in reply:
                        raise RuntimeError(f"{method}: {reply['error']}")
                    return reply.get("result", {})
            if time.monotonic() > deadline:
                raise TimeoutError(method)
            ready, _, _ = select.select([self._res_r], [], [], 1.0)
            if ready:
                chunk = os.read(self._res_r, 1 << 20)
                if not chunk:
                    raise RuntimeError("browser closed the pipe")
                self._buf += chunk

    def open(self, url: str) -> None:
        tid = self.send("Target.createTarget", {"url": "about:blank"}, session=False)["targetId"]
        self.session = self.send("Target.attachToTarget", {"targetId": tid, "flatten": True}, session=False)["sessionId"]
        w, h = self.size
        self.send("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": False})
        self.send("Page.enable")
        self.send("Page.navigate", {"url": url})

    def eval(self, expr: str):
        return self.send("Runtime.evaluate", {"expression": expr, "returnByValue": True})["result"].get("value")

    def close(self) -> None:
        try:
            self.send("Browser.close", session=False, timeout=10)
        except Exception:  # noqa: BLE001
            pass
        self.proc.wait(timeout=20)
        self._prof.cleanup()


STATE_JS = ("JSON.stringify({cls: document.body ? document.body.className : '', "
            "nodes: document.querySelectorAll('.graph-node').length, "
            "msg: ((document.getElementById('message-text') || {}).textContent || '').trim()})")


def render_live(browser: str, url: str, png: Path | None = None, svg: Path | None = None,
                timeout_s: float = 240.0) -> dict:
    """Open url, wait until Netron shows the graph (body.default, stable node count), then capture."""
    cdp = PipeCDP(browser)
    try:
        cdp.open(url)
        t0, last, stable, state = time.monotonic(), -1, 0, {}
        while time.monotonic() - t0 < timeout_s:
            time.sleep(0.5)
            state = json.loads(cdp.eval(STATE_JS) or "{}")
            if state.get("msg") and ERROR_WORDS.search(state["msg"]):
                break
            if "default" in state.get("cls", "").split() and state.get("nodes", 0) > 0:
                stable = stable + 1 if state["nodes"] == last else 0
                last = state["nodes"]
                if stable >= 2:
                    break
        state["seconds"] = round(time.monotonic() - t0, 1)
        state["shown"] = "default" in state.get("cls", "").split()
        if png is not None and state["shown"]:
            import base64

            png.parent.mkdir(parents=True, exist_ok=True)
            png.write_bytes(base64.b64decode(cdp.send("Page.captureScreenshot", {"format": "png"})["data"]))
            state["screenshot"] = str(png)
        if svg is not None and state["shown"]:
            markup = cdp.eval("(document.querySelector('#target svg') || {}).outerHTML || ''")
            if markup:
                svg.parent.mkdir(parents=True, exist_ok=True)
                svg.write_text(markup)
                state["svg"] = str(svg)
        return state
    finally:
        cdp.close()


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    base = "http://127.0.0.1:8765"
    if "--base" in argv:
        base = argv[argv.index("--base") + 1]
    wanted = [a for a in argv if not a.startswith("--") and a != base]
    browser = chrome()
    if not browser:
        print("no headless Chrome (install Quarto's chrome-headless-shell or set RIS_CHROME)")
        raise SystemExit(3)
    try:
        httpx.get(f"{base}/api/architectures", timeout=10).raise_for_status()
    except httpx.HTTPError:
        print(f"RIS Studio is not reachable at {base}; start it with `ris studio`")
        raise SystemExit(3)
    data = data_dir()
    reg_path = data / "models" / "registry.json"
    reg = json.loads(reg_path.read_text())
    report = {"checked_utc": utc_now(), "base": base, "browser": Path(browser).name, "artifacts": []}
    failed = 0
    for mid, m in reg["models"].items():
        if wanted and mid not in wanted:
            continue
        ir_nodes = (m.get("ir_summary") or {}).get("nodes")
        for a in m.get("artifacts", []):
            url = netron_url(base, a)
            r = inspect(browser, url)
            expect_exact = a["name"].endswith(".onnx") and ir_nodes
            ok = r["error"] is None and r["graph_nodes"] >= 1 and (not expect_exact or r["graph_nodes"] == ir_nodes)
            r.update(model=mid, artifact=a["name"], sha256=a["sha256"], expected_nodes=ir_nodes if expect_exact else None,
                     ok=ok)
            if ok and a.get("graph") and a["name"].endswith(".onnx"):
                shot = data / "probes" / "netron" / f"{mid}-{a['name']}.png"
                live = render_live(browser, url, png=shot, svg=shot.with_suffix(".svg"))
                r["live"] = {k: live.get(k) for k in ("shown", "nodes", "seconds", "msg")}
                if live.get("screenshot"):
                    r["screenshot"] = str(shot.relative_to(data))
                ok = ok and bool(live.get("shown")) and live.get("nodes") == r["graph_nodes"]
                r["ok"] = ok
            # The pinned Netron's own parser lacks an operator: a viewer gap, recorded but not counted as a pipeline
            # failure. Never for an ONNX file (the IR is built from it and must open with the same node count).
            unsupported = (not ok and not a["name"].endswith(".onnx")
                           and bool(re.search(r"Unknown operator type", r["error"] or r.get("message") or "")))
            r["outcome"] = "ok" if ok else "viewer_unsupported" if unsupported else "failed"
            a["netron_ok"] = ok
            a["netron"] = {k: r[k] for k in ("graph_nodes", "message", "error", "ok", "outcome")} | {
                "checked_utc": report["checked_utc"]}
            report["artifacts"].append(r)
            failed += not ok and not unsupported
            print(f"{'OK ' if ok else 'N/A' if unsupported else 'BAD'} {mid:16} {a['name']:28} nodes={r['graph_nodes']:5}"
                  f"{f' (IR {ir_nodes})' if expect_exact else ''} {r['error'] or ''}")
        m.setdefault("checks", {})["netron_render"] = {
            "checked_utc": report["checked_utc"],
            "opened": sum(1 for a in m.get("artifacts", []) if a.get("netron_ok")), "artifacts": len(m.get("artifacts", []))}
    atomic_write_json(reg_path, reg)
    atomic_write_json(data / "probes" / "netron" / "render-report.json", report)
    sys.exit(0 if failed == 0 and report["artifacts"] else 1)


if __name__ == "__main__":
    main()
