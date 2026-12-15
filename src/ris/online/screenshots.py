"""Screenshots for the user manual (docs/USER_MANUAL.md), taken from the running RIS in headless Chrome.

Run: python -m ris.online.screenshots --base http://127.0.0.1:8770 --user USER --password-file FILE
                                      [--remote https://<mac>.<tailnet>.ts.net] [--only 03-all-papers,...]

Desktop shots (1440 x 900) use --base; phone-sized shots (412 x 915) use --remote, the tailnet address. Writes
docs/images/manual/<name>.png. The account should be an engineer for the owner pages (Models, Limits, Studio).
A search shot runs a real search; everything else only reads what is already in the library.
"""
from __future__ import annotations

import argparse
import base64
import json
import time
from pathlib import Path

from ris.common.paths import repo_root
from ris.modelarch.netron_render import PipeCDP, chrome

DETR, REWARD, PROX = "arxiv:2005.12872", "arxiv:2310.02743", "arxiv:2609.07229"
VIEW_READY = "(() => { const v = document.querySelector('#view'); const t = v ? v.innerText : '';" \
             " return t.length > 120 && !/Loading…|Searching…/.test(t); })()"

SCROLL_FIG = "document.querySelector('#tab figure')?.scrollIntoView();window.scrollBy(0,-70)"
SCROLL_NETRON = ("[...document.querySelectorAll('#tab h2,#tab h3')].find(h=>/Netron/.test(h.textContent))"
                 "?.scrollIntoView();window.scrollBy(0,-90)")

CLIP = {"11-architecture": "[...document.querySelectorAll('#tab h2,#tab h3')].find(h=>/Netron/.test(h.textContent))"}

# name, base ("local" or "remote"), steps. A step is (kind, arg): open (path), hash, click (CSS selector),
# wait (JS expression), js (statement), sleep (seconds).
SHOTS = [
    ("01-sign-in", "local", [("logout", ""), ("open", "/"), ("wait", "!!document.querySelector('#login')")]),
    ("02-search", "local", [("hash", "#/search"), ("wait", "!!document.querySelector('#q')"),
                            ("js", "document.querySelector('#q').value='parameter-efficient adapters for vision "
                                   "transformers';document.querySelector('#sf').requestSubmit()"),
                            ("wait", "document.querySelectorAll('#out .hit').length>3"), ("sleep", 2)]),
    ("03-all-papers", "local", [("hash", "#/catalog"), ("wait", "document.querySelectorAll('#view .title').length>10")]),
    ("04-paper-page", "local", [("hash", f"#/paper/{REWARD}"), ("wait", VIEW_READY)]),
    ("07-full-blog", "local", [("hash", f"#/blog/{REWARD}"), ("wait", "!!document.querySelector('[data-tab=blog]')"),
                               ("click", "[data-tab=blog]"), ("sleep", 2)]),
    ("08-figures", "local", [("click", "[data-tab=figures]"),
                             ("wait", "[...document.querySelectorAll('#tab figure img')].some(i=>i.naturalWidth>0)"),
                             ("sleep", 1)]),
    ("09-versions", "local", [("click", "[data-tab=versions]"), ("sleep", 1.5)]),
    ("10-mathematics", "local", [("hash", f"#/blog/{DETR}"), ("wait", "!!document.querySelector('[data-tab=math]')"),
                                 ("click", "[data-tab=math]"), ("sleep", 2)]),
    ("11-architecture", "local", [("click", "[data-tab=arch]"), ("sleep", 1.5), ("js", SCROLL_NETRON), ("sleep", 1)]),
    ("12-implementation", "local", [("js", "window.scrollTo(0,0)"), ("click", "[data-tab=code]"), ("sleep", 1.5)]),
    ("13-results", "local", [("click", "[data-tab=results]"), ("sleep", 1.5)]),
    ("14-netron", "local", [("open", "/arch/view/detr-r50"),
                            ("wait", "document.querySelectorAll('.graph-node').length>100"), ("sleep", 2)]),
    ("15-paper-blog", "local", [("open", "/"), ("hash", "#/blog"), ("wait", "document.querySelectorAll('.post').length>2"),
                                ("sleep", 1.5)]),
    ("16-workspace", "local", [("open", "/workspace"), ("wait", "document.querySelectorAll('aside nav button').length>5"),
                               ("sleep", 2)]),
    ("17-workspace-feed", "local", [("js", "document.querySelectorAll('aside nav button')[1].click()"), ("sleep", 3)]),
    ("18-book-history", "local", [("js", "document.querySelectorAll('aside nav button')[9].click()"), ("sleep", 3)]),
    ("19-book-edition", "local", [("open", "/workspace/edition/reference-08/_book/index.html"), ("sleep", 3)]),
    ("20-models", "local", [("open", "/"), ("hash", "#/models"), ("wait", VIEW_READY), ("sleep", 1.5)]),
    ("21-limits", "local", [("hash", "#/limits"), ("wait", VIEW_READY), ("sleep", 1)]),
    ("22-studio", "local", [("open", "/studio/"), ("wait", "(document.querySelector('#view')?.innerText||'').length>300"),
                            ("sleep", 2)]),
    ("23-phone-library", "remote", [("hash", "#/catalog"),
                                    ("wait", "document.querySelectorAll('#view .title').length>10"), ("sleep", 1)]),
    ("24-phone-figures", "remote", [("hash", f"#/blog/{REWARD}"), ("wait", "!!document.querySelector('[data-tab=figures]')"),
                                    ("click", "[data-tab=figures]"),
                                    ("wait", "[...document.querySelectorAll('#tab figure img')].some(i=>i.naturalWidth>0)"),
                                    ("js", SCROLL_FIG), ("sleep", 1)]),
    ("25-phone-mac-only", "remote", [("hash", f"#/blog/{PROX}"), ("wait", "!!document.querySelector('[data-tab=figures]')"),
                                     ("click", "[data-tab=figures]"), ("sleep", 2),
                                     ("js", "document.querySelector('#tab h2,#tab h3')?.scrollIntoView();window.scrollBy(0,-70)"),
                                     ("sleep", 1)]),
]


def _session(base: str, user: str, password: str, width: int, height: int) -> PipeCDP:
    b = PipeCDP(chrome(), width, height)
    b.open(base + "/")
    _wait(b, "!!document.querySelector('#login')")
    b.eval("document.querySelector('#u').value=" + json.dumps(user) + ";document.querySelector('#p').value="
           + json.dumps(password) + ";document.querySelector('#login').requestSubmit()")
    _wait(b, "!document.querySelector('#login') || document.querySelector('#login').offsetParent===null")
    return b


def _wait(b: PipeCDP, expr: str, timeout: float = 90) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        try:
            if b.eval(expr):
                return True
        except Exception:  # noqa: BLE001 - the page is navigating
            pass
        time.sleep(0.3)
    return False


def capture(base: str, user: str, password: str, remote: str | None, out: Path, only: set[str] | None) -> list[dict]:
    out.mkdir(parents=True, exist_ok=True)
    sessions: dict[str, PipeCDP] = {}
    done = []
    try:
        for name, where, steps in SHOTS:
            if where == "remote" and not remote:
                continue
            origin = remote if where == "remote" else base
            if where not in sessions:
                sessions[where] = _session(origin, user, password, *((412, 915) if where == "remote" else (1440, 900)))
            b, ok = sessions[where], True
            for kind, arg in steps:
                if kind == "logout":  # a signed-out page in its own browser, so the main session stays signed in
                    b = PipeCDP(chrome(), 1440, 900)
                elif kind == "open":
                    b.open(origin + arg)
                elif kind == "hash":
                    b.eval(f"location.hash={json.dumps(arg)}")
                    time.sleep(0.5)
                elif kind == "click":
                    b.eval(f"document.querySelector({json.dumps(arg)})?.click()")
                elif kind == "js":
                    b.eval(arg)
                elif kind == "wait":
                    ok = _wait(b, arg) and ok
                elif kind == "sleep":
                    time.sleep(arg)
            time.sleep(0.8)
            if only is None or name in only:
                png = out / f"{name}.png"
                shot = {"format": "png"}
                if name in CLIP:  # a section below the fold: capture a window's height starting just above it
                    top = b.eval(f"(()=>{{const e={CLIP[name]};return e?e.getBoundingClientRect().top+scrollY-700:0}})()")
                    shot.update(captureBeyondViewport=True, clip={"x": 0, "y": max(0, top or 0), "width": 1440,
                                                                    "height": 900, "scale": 1})
                png.write_bytes(base64.b64decode(b.send("Page.captureScreenshot", shot)["data"]))
                done.append({"file": png.name, "ready": ok})
                print(f"  {png.name:28} {'ok' if ok else 'TIMED OUT waiting'}", flush=True)
            if b is not sessions[where]:
                b.close()
    finally:
        for b in sessions.values():
            b.close()
    return done


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m ris.online.screenshots")
    ap.add_argument("--base", default="http://127.0.0.1:8770")
    ap.add_argument("--remote")
    ap.add_argument("--user", required=True)
    ap.add_argument("--password-file", required=True)
    ap.add_argument("--only")
    ap.add_argument("--out", default=str(repo_root() / "docs" / "images" / "manual"))
    a = ap.parse_args()
    pw = Path(a.password_file).read_text().strip()
    capture(a.base.rstrip("/"), a.user, pw, a.remote.rstrip("/") if a.remote else None, Path(a.out),
            set(a.only.split(",")) if a.only else None)


if __name__ == "__main__":
    main()
