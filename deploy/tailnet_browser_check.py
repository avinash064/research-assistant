"""Remote reader in a real browser over the tailnet's HTTPS address (TS09): sign in, open a blog with figures and its
Netron link, render an exported graph in Netron, and confirm the Studio is not there.

    python deploy/tailnet_browser_check.py https://<mac>.<tailnet>.ts.net <user> <password-file>

Uses the local Chrome through ris.modelarch.netron_render. The password is read from a file.
"""
import json
import sys
import time

from ris.modelarch.netron_render import PipeCDP, chrome

base, user, pw = sys.argv[1].rstrip("/"), sys.argv[2], open(sys.argv[3]).read().strip()
PAPER = "arxiv:2310.02743"  # shareable figures, an exported graph and a trained-model drawing


def wait(b, expr, tries=300):
    for _ in range(tries):
        v = b.eval(expr)
        if v:
            return v
        time.sleep(0.2)
    raise SystemExit(f"timed out: {expr}")


out = {"base": base}
b = PipeCDP(chrome())
try:
    t0 = time.monotonic()
    b.open(base + "/")
    wait(b, "!!document.querySelector('#login')")
    b.eval("document.querySelector('#u').value=" + json.dumps(user) + ";document.querySelector('#p').value="
           + json.dumps(pw) + ";document.querySelector('#login').requestSubmit()")
    wait(b, "!document.querySelector('#login') || document.querySelector('#login').offsetParent===null")
    out["signed_in_s"] = round(time.monotonic() - t0, 2)
    out["secure_cookie_only"] = b.eval("document.cookie.indexOf('ris_session')<0")  # HttpOnly: invisible to scripts
    t0 = time.monotonic()
    b.eval(f"location.hash='#/blog/{PAPER}'")
    wait(b, "document.querySelectorAll('#view figure img').length>0 && "
            "[...document.querySelectorAll('#view figure img')].every(i=>i.complete)")
    out["blog"] = {"s": round(time.monotonic() - t0, 2),
                   "figures": b.eval("document.querySelectorAll('#view figure img').length"),
                   "figures_loaded": b.eval("[...document.querySelectorAll('#view figure img')].filter(i=>i.naturalWidth>0).length"),
                   "netron_links": b.eval("[...document.querySelectorAll('#view a')].map(a=>a.getAttribute('href')).filter(h=>h&&h.startsWith('/arch/')).length"),
                   "studio_links": b.eval("[...document.querySelectorAll('#view a')].map(a=>a.getAttribute('href')).filter(h=>h&&h.startsWith('/studio')).length")}
    t0 = time.monotonic()
    b.open(base + "/arch/view/detr-r50")
    nodes = wait(b, "document.querySelectorAll('.graph-node').length", tries=600)
    out["netron_detr"] = {"nodes": nodes, "s": round(time.monotonic() - t0, 2), "url": b.eval("location.pathname")}
    b.open(base + "/studio/")
    time.sleep(1.5)
    out["studio_page"] = b.eval("document.body.innerText.slice(0,80)")
finally:
    b.close()
print(json.dumps(out, indent=1))
