"""Project-local PostgreSQL 18 + pgvector server for shared scientific memory (P4.13, ADR-0007).

Run: python -m ris.scimem.server init|start|stop|status|dsn

* Data lives in ``$RIS_DATA_DIR/postgres/data`` (gitignored); the server listens on 127.0.0.1 only, on a dedicated
  port (default 54329, ``RIS_SCIMEM_PORT``), never on a public interface.
* Authentication is scram-sha-256 for every connection, including local ones. The password is generated once and
  stored in ``$RIS_DATA_DIR/private/scimem.pw`` (mode 0600). It is never printed.
* ``RIS_SCIMEM_DSN`` overrides everything (for Docker Compose or a managed server).
"""
from __future__ import annotations

import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

from ris.common.paths import data_dir

DB_NAME, DB_USER = "ris", "ris"
# PostgreSQL 18: Homebrew's pgvector is built for 18 and 19 only (not 17).
PG_BIN_CANDIDATES = ("/opt/homebrew/opt/postgresql@18/bin", "/usr/local/opt/postgresql@18/bin")


def pg_bin(tool: str) -> str:
    for d in PG_BIN_CANDIDATES:
        if (Path(d) / tool).exists():
            return str(Path(d) / tool)
    found = shutil.which(tool)
    if not found:
        raise SystemExit(f"{tool} not found: install PostgreSQL 18 (brew install postgresql@18 pgvector)")
    return found


def paths() -> dict[str, Path]:
    base = data_dir() / "postgres"
    return {"base": base, "data": base / "data", "log": base / "server.log",
            "pw": data_dir() / "private" / "scimem.pw"}


def port() -> int:
    return int(os.environ.get("RIS_SCIMEM_PORT", "54329"))


def password() -> str:
    pw = paths()["pw"]
    if not pw.exists():
        pw.parent.mkdir(parents=True, exist_ok=True)
        pw.touch(mode=0o600)
        pw.write_text(secrets.token_urlsafe(32))
    os.chmod(pw, 0o600)
    return pw.read_text().strip()


def dsn() -> str:
    if os.environ.get("RIS_SCIMEM_DSN"):
        return os.environ["RIS_SCIMEM_DSN"]
    return f"host=127.0.0.1 port={port()} dbname={DB_NAME} user={DB_USER} password={password()} connect_timeout=5"


def _env() -> dict:
    return {**os.environ, "LC_ALL": "en_US.UTF-8", "PGPASSWORD": password()}


def init() -> None:
    p = paths()
    if (p["data"] / "PG_VERSION").exists():
        print("already initialised")
        return
    p["base"].mkdir(parents=True, exist_ok=True)
    pwfile = p["base"] / ".initpw"
    pwfile.touch(mode=0o600)
    pwfile.write_text(password())
    try:
        subprocess.run([pg_bin("initdb"), "-D", str(p["data"]), "-U", DB_USER, "--auth=scram-sha-256",
                        f"--pwfile={pwfile}", "-E", "UTF8", "--locale=en_US.UTF-8"], check=True, env=_env(),
                       stdout=subprocess.DEVNULL)
    finally:
        pwfile.unlink(missing_ok=True)
    conf = p["data"] / "postgresql.conf"
    conf.write_text(conf.read_text() + f"\n# RIS (ADR-0007): loopback only\nlisten_addresses = '127.0.0.1'\n"
                                       f"port = {port()}\n# no Unix socket: TCP loopback only (macOS caps socket paths at 103 bytes)\n"
                                       "unix_socket_directories = ''\n")
    start()
    subprocess.run([pg_bin("createdb"), "-h", "127.0.0.1", "-p", str(port()), "-U", DB_USER, DB_NAME],
                   check=True, env=_env())
    print("initialised")


def running() -> bool:
    return subprocess.run([pg_bin("pg_ctl"), "-D", str(paths()["data"]), "status"], capture_output=True,
                          env=_env()).returncode == 0


def start() -> None:
    if running():
        return
    p = paths()
    subprocess.run([pg_bin("pg_ctl"), "-D", str(p["data"]), "-l", str(p["log"]), "-w", "start"], check=True,
                   env=_env(), stdout=subprocess.DEVNULL)


def stop() -> None:
    if running():
        subprocess.run([pg_bin("pg_ctl"), "-D", str(paths()["data"]), "-w", "stop"], check=True, env=_env(),
                       stdout=subprocess.DEVNULL)


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "status"
    if cmd == "init":
        init()
    elif cmd == "start":
        start()
        print("running")
    elif cmd == "stop":
        stop()
        print("stopped")
    elif cmd == "status":
        print("running" if running() else "stopped", f"127.0.0.1:{port()}")
    elif cmd == "dsn":
        print(dsn().replace(password(), "***"))
    else:
        raise SystemExit("usage: python -m ris.scimem.server init|start|stop|status|dsn")


if __name__ == "__main__":
    main()
