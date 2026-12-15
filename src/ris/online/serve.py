"""RIS as a private research and inference server (TS02, TS04, TS08): one process, three loopback listeners.

* 8770: the full app for this Mac (desktop app, browser on the Mac): search, reader, Workspace, the Studio and the
  admin pages for engineers. Never proxied.
* 8771: the research gateway for other devices, behind Tailscale Serve (https://<mac>.<tailnet>.ts.net/). Same
  library, same accounts and permissions, no Studio or engineering pages (``create_app(remote=True)``).
* 8780: the OpenAI-compatible local inference gateway, behind Tailscale Serve on :8443 (``ris.llm.gateway``).

One process, so that RIS's own Plan L analyses and gateway clients share one queue for the local model
(``ris.llm.scheduler``). Every listener binds 127.0.0.1: other devices reach only what Tailscale Serve forwards, and
PostgreSQL stays on loopback. Proxy headers are not trusted anywhere (``proxy_headers=False``): each request keeps its
real peer address, and the remote listener never treats anything as local.

Run: python -m ris.online.serve [--port 8770] [--remote-port 8771] [--gateway-port 8780]   (0 turns one off)
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys

TAILSCALE = ("/Applications/Tailscale.app/Contents/MacOS/Tailscale", "tailscale")


def tailnet_names() -> list[str]:
    """This Mac's MagicDNS name and Tailscale addresses (for the remote listener's Host check), or [] when
    Tailscale is not running. RIS_PUBLIC_HOSTS (comma-separated) adds names."""
    names = [h.strip() for h in os.environ.get("RIS_PUBLIC_HOSTS", "").split(",") if h.strip()]
    for exe in TAILSCALE:
        if not (os.path.exists(exe) or shutil.which(exe)):
            continue
        try:
            # The app bundle's binary acts as the command-line tool only when TERM is set (launchd sets none).
            env = {**os.environ, "TERM": os.environ.get("TERM") or "xterm"}
            out = subprocess.run([exe, "status", "--json"], capture_output=True, text=True, timeout=10,
                                 env=env).stdout
            me = json.loads(out).get("Self") or {}
        except (OSError, subprocess.TimeoutExpired, ValueError):
            continue
        if me.get("DNSName"):
            names.append(me["DNSName"].rstrip("."))
        names += me.get("TailscaleIPs") or []
        break
    return names


def _server(config):
    """A uvicorn server without its own signal handling: this process stops all listeners together."""
    import uvicorn

    class Server(uvicorn.Server):
        @contextlib.contextmanager
        def capture_signals(self):
            yield

    return Server(config)


def maintain():
    """Keep launchd file descriptors open, rotating one bounded generation per listener log."""
    from ris.common.paths import data_dir
    from ris.common.io import atomic_write_json
    from ris.artifacts.papers import health

    root = data_dir() / "logs"
    for name in ("server", "llm"):
        log = root / (name+".log")
        if log.is_file() and log.stat().st_size >= 8 * 1024**2:
            with log.open("r+b") as f:
                f.seek(-8 * 1024**2, 2)
                with log.with_suffix(".log.1").open("wb") as previous:
                    previous.write(f.read(8 * 1024**2))
                f.truncate(0)
    import time
    atomic_write_json(root/"heartbeat.json", {"utc_seconds":time.time(), "papers":health()})


async def monitor():
    while True:
        try:
            await asyncio.to_thread(maintain)
        except OSError as exc:
            print("Maintenance deferred", type(exc).__name__, flush=True)
        await asyncio.sleep(60)


async def _run(port: int, remote_port: int, gateway_port: int) -> None:
    import uvicorn

    from ris.online.app import create_app

    def config(app, p):
        return uvicorn.Config(app, host="127.0.0.1", port=p, proxy_headers=False, log_level="warning",
                              timeout_graceful_shutdown=20, server_header=False, date_header=False)

    servers = [_server(config(create_app(subscriptions=True), port))]
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    tasks = [asyncio.create_task(servers[0].serve())]
    while not servers[0].started:  # migrations run once, in the first app's startup, before the others start
        if tasks[0].done():
            await tasks[0]
            raise SystemExit(f"port {port} did not start")
        await asyncio.sleep(0.1)
    if remote_port:
        hosts = ("127.0.0.1", "localhost", *tailnet_names())
        servers.append(_server(config(create_app(worker=False, remote=True, migrate=False, allowed_hosts=hosts),
                                      remote_port)))
        print(f"research gateway on 127.0.0.1:{remote_port} for hosts {', '.join(hosts)}", flush=True)
    if gateway_port:
        from ris.llm.gateway import create_gateway

        servers.append(_server(config(create_gateway(), gateway_port)))
        print(f"inference gateway on 127.0.0.1:{gateway_port}", flush=True)
    tasks += [asyncio.create_task(s.serve()) for s in servers[1:]]
    print(f"RIS on 127.0.0.1:{port}", flush=True)
    monitoring = asyncio.create_task(monitor())
    done_any = asyncio.create_task(asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED))
    await asyncio.wait([done_any, asyncio.create_task(stop.wait())], return_when=asyncio.FIRST_COMPLETED)
    monitoring.cancel()
    for s in servers:  # graceful: stop accepting, finish open requests (up to timeout_graceful_shutdown)
        s.should_exit = True
    await asyncio.gather(*tasks, return_exceptions=True)
    failed = [t for t in tasks if t.done() and not t.cancelled() and t.exception()]
    if failed and not stop.is_set():
        raise SystemExit(f"a listener stopped: {failed[0].exception()}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ris.online.serve")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--remote-port", type=int, default=8771)
    ap.add_argument("--gateway-port", type=int, default=8780)
    args = ap.parse_args(sys.argv[1:] if argv is None else argv)
    from ris.scimem import server

    if not server.running():
        server.start()
    asyncio.run(_run(args.port, args.remote_port, args.gateway_port))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
