"""README screenshots of RIS Studio, taken from the running local server with headless Chrome.

Run: python -m ris.api.screenshots [--base http://127.0.0.1:8765] [--out docs/images/studio] [stem ...]

Every image is a real capture of the page as served; nothing is mocked. Netron views are captured only after
Netron reports the graph as shown and its node count is stable. Pages are read-only, so taking screenshots changes
nothing.
"""
from __future__ import annotations

import base64
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from ris.common.paths import repo_root
from ris.modelarch.netron_render import PipeCDP, chrome

READY_JS = """(() => {
  const v = document.getElementById('view');
  if (!v) return JSON.stringify({ready: null});
  if (!v.children.length || /^Loading/.test(v.textContent.trim())) return JSON.stringify({ready: false});
  const f = document.querySelector('iframe.netron');
  if (!f) return JSON.stringify({ready: true, netron: null});
  const d = f.contentDocument;
  const body = d && d.body;
  return JSON.stringify({ready: !!body && body.classList.contains('default'),
                         netron: d ? d.querySelectorAll('.graph-node').length : 0});
})()"""

NETRON_READY_JS = """(() => {
  const b = document.body;
  return JSON.stringify({ready: !!b && b.classList.contains('default'),
                         netron: document.querySelectorAll('.graph-node').length});
})()"""

# In Netron's own window: zoom out, centre the first operator of a type and optionally click it, which opens the
# properties sidebar (inputs and outputs with tensor types and shapes, attributes, metadata).
FOCUS_JS = """((type, click, zoomOuts) => {
  for (let i = 0; i < zoomOuts; i++) window.__view__.zoomOut();
  const el = [...document.querySelectorAll('.node-item-type')].find((e) => {
    const t = e.querySelector('text');  // the <title> beside it holds the node name
    return t && t.textContent.trim() === type;
  });
  if (!el) return 'missing ' + type;
  el.scrollIntoView({block: 'center', inline: 'center'});
  if (click) el.dispatchEvent(new MouseEvent('click', {bubbles: true}));
  return 'focused ' + type;
})"""

# stem, target ("#/route", "/path" or "netron:<model id>"), actions before capture, caption
SHOTS = [
    ("01-overview", "#/overview", [], "Overview: evidence-verified progress, phases, waiting decisions"),
    ("02-tasks", "#/tasks", [], "Tasks & gates: every ledger task with state, dependencies and evidence"),
    ("03-discovery", "#/discovery", [], "Discovery feed: Hugging Face weekly papers"),
    ("04-blog", "#/blog", [], "Paper blog: plain-language posts, numbers checked against the PDF"),
    ("05-blog-post", "#/blog/{first_post}", [], "A blog post"),
    ("06-architectures", "#/arch", [], "Architectures: one card per corpus model with its plan"),
    ("07-detr-netron", "#/arch/detr-r50", [], "DETR graph in the self-hosted Netron"),
    ("08-detr-alignment", "#/arch/detr-r50", [("click", '[data-tab="align"]')],
     "Paper alignment: equation to module to operator"),
    ("09-detr-ir", "#/arch/detr-r50", [("click", '[data-tab="ir"]')],
     "IR explorer: module tree, operators, shapes, source"),
    ("10-detr-checks", "#/arch/detr-r50", [("click", '[data-tab="checks"]')], "Artifacts and checks"),
    ("11-rtdetr-netron", "#/arch/rt-detr-r50vd", [], "RT-DETR graph in Netron"),
    ("12-arch-book", "/arch-book/detr-r50.html",
     [("js", "(document.getElementById('architecture-at-a-glance') || document.body).scrollIntoView(); 'scrolled'")],
     "Generated architecture book: the DETR chapter's stage diagram"),
    ("12b-arch-book-comparison", "/arch-book/comparison.html", [],
     "Generated architecture book: comparing the architectures"),
    ("13-providers", "#/providers", [], "Providers: Plans A, B and C"),
    ("14-netron-attention", "netron:detr-r50", [("js", FOCUS_JS + "('Softmax', false, 3)")],
     "DETR encoder self-attention in Netron, zoomed out"),
    ("15-netron-operator", "netron:detr-r50", [("js", FOCUS_JS + "('Softmax', true, 0)")],
     "Operator inspection: the attention Softmax with tensor shapes and attributes"),
    ("16-netron-deformable", "netron:deformable-detr", [("js", FOCUS_JS + "('GridSample', true, 1)")],
     "Deformable DETR: a GridSample sampling operator in Netron"),
]


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as r:  # noqa: S310 - local Studio only
        return json.loads(r.read())


def _netron_url(base: str, art: dict) -> str:
    path = urllib.parse.quote(f"/models/{art['id']}/{art['name']}", safe="")
    return f"{base}/netron/index.html?url={path}&identifier={urllib.parse.quote(art['name'])}"


def capture(base: str, out: Path, width: int = 1440, height: int = 900, only: list[str] | None = None) -> list[dict]:
    browser = chrome()
    if not browser:
        raise SystemExit("no headless Chrome found (Quarto's chrome-headless-shell)")
    posts = _get(f"{base}/api/blog").get("posts", [])
    arch = {m["id"]: m for m in _get(f"{base}/api/architectures").get("models", [])}
    fill = {"first_post": posts[0]["id"] if posts else ""}
    out.mkdir(parents=True, exist_ok=True)
    done = []
    for stem, target, actions, caption in SHOTS:
        if only and stem not in only:
            continue
        netron = target.startswith("netron:")
        if netron:
            art = next(a for a in arch[target[7:]]["artifacts"] if a["name"].endswith(".onnx"))
            url = _netron_url(base, art)
        else:
            url = base + "/" + target.format(**fill) if target.startswith("#") else base + target
        ready_js = NETRON_READY_JS if netron else READY_JS
        cdp = PipeCDP(browser, width, height)
        try:
            cdp.open(url)
            state = _wait(cdp, 120, ready_js)
            note = ""
            for kind, arg in actions:
                if kind == "click":
                    cdp.eval(f"document.querySelector('{arg}') && document.querySelector('{arg}').click()")
                else:
                    note = cdp.eval(arg) or ""
                time.sleep(0.6)
                state = _wait(cdp, 120, ready_js)
            time.sleep(1.0)  # fonts, transitions, sidebar animation
            png = out / f"{stem}.png"
            png.write_bytes(base64.b64decode(cdp.send("Page.captureScreenshot", {"format": "png"})["data"]))
            done.append({"file": png.name, "url": url, "caption": caption, "action": note, **state})
            print(f"  {png.name:26} netron_nodes={state.get('netron')} ready={state.get('ready')} {note}")
        finally:
            cdp.close()
    return done


def _wait(cdp: PipeCDP, timeout: float, ready_js: str = READY_JS) -> dict:
    t0, last, stable, state = time.monotonic(), -1, 0, {}
    while time.monotonic() - t0 < timeout:
        time.sleep(0.5)
        try:
            state = json.loads(cdp.eval(ready_js) or "{}")
        except Exception:  # noqa: BLE001 - page still navigating
            continue
        if state.get("ready") is None:  # not a Studio page (e.g. the Quarto book): wait for load only
            if cdp.eval("document.readyState") == "complete":
                return {"ready": True, "netron": None}
            continue
        if state.get("ready"):
            n = state.get("netron")
            if n is None:
                return state
            stable = stable + 1 if n == last and n > 0 else 0
            last = n
            if stable >= 2:
                return state
    return {**state, "timed_out": True}


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    base = argv[argv.index("--base") + 1] if "--base" in argv else "http://127.0.0.1:8765"
    out = Path(argv[argv.index("--out") + 1]) if "--out" in argv else repo_root() / "docs" / "images" / "studio"
    only = [a for a in argv if not a.startswith("--") and a not in (base, str(out))]
    shots = capture(base, out, only=only or None)
    bad = [s["file"] for s in shots if s.get("timed_out") or s.get("action", "").startswith("missing")]
    print(f"{len(shots)} screenshots in {out}" + (f"; problems: {bad}" if bad else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
