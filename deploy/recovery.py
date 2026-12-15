"""Encrypted, authenticated dual-destination RIS snapshot and isolated restore check."""
import argparse
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import time

from ris.common.paths import data_dir, repo_root
from ris.llm import weights
from ris.scimem import server

HOME = Path.home() / "Library/Application Support/RIS/Backups"
KEY = HOME.parent / "recovery.key"
NAMES = "artifacts blog blogs-v3 budget editions figures ingest.sqlite knowledge models online private workflow.sqlite llm/weights llm/expansion.json llm/registry.json".split()


def key(create=False):
    if create and not KEY.exists():
        KEY.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with KEY.open("xb") as f:
            f.write(secrets.token_bytes(64))
    value = KEY.read_bytes()
    if len(value) != 64 or KEY.stat().st_mode & 0o077:
        raise ValueError("Recovery key must be private and exactly 64 bytes")
    return value


def signature(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, lambda: hmac.new(key()[32:], digestmod="sha256")).hexdigest()


def encrypt(source, dest, decrypt=False):
    opts = ["-d", "-in", str(source)] if decrypt else ["-out", str(dest)]
    with tempfile.TemporaryFile() as fd:
        fd.write(key()[:32].hex().encode()+b"\n")
        fd.seek(0)
        cipher = ["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-pass",
                  f"fd:{fd.fileno()}", *opts]
        tar = ["tar", "-xzf", "-", "-C", str(dest)] if decrypt else ["tar", "-czf", "-", "-C", str(source), "."]
        first, second = (cipher, tar) if decrypt else (tar, cipher)
        env = dict(os.environ, COPYFILE_DISABLE="1")
        with subprocess.Popen(first, stdout=subprocess.PIPE, pass_fds=(fd.fileno(),), env=env) as pipe:
            try:
                subprocess.run(second, stdin=pipe.stdout, pass_fds=(fd.fileno(),), env=env, check=True)
            finally:
                pipe.stdout.close()
            if pipe.wait():
                raise RuntimeError("Snapshot pipeline failed")


def verify(path):
    if not hmac.compare_digest(signature(path), path.with_suffix(".hmac").read_text().strip()):
        raise ValueError("Unauthenticated snapshot")


def snapshot():
    external = weights.root()
    if not external:
        raise SystemExit("Reconnect the verified Expansion volume")
    destinations = [HOME, external.parent / "backups"]
    for d in destinations:
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
        if shutil.disk_usage(d).free < 16*1024**3:
            raise SystemExit("Insufficient backup space")
    key(True)
    stamp = time.strftime("ris-%Y%m%d-%H%M%S", time.gmtime())
    data = data_dir()
    with tempfile.TemporaryDirectory(dir=HOME) as tmp:
        stage = Path(tmp) / "snapshot"
        stage.mkdir()
        for item in NAMES + [".agent"]:
            source = repo_root()/item if item == ".agent" else data/item
            if not source.exists():
                continue
            dest = stage/(".agent" if item == ".agent" else "var/"+item)
            dest.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["cp", "-cR", str(source), str(dest)], check=True)
        for file in stage.rglob("*.sqlite"):
            src = repo_root()/file.relative_to(stage) if ".agent" in file.parts else data/file.relative_to(stage/"var")
            for suffix in ("", "-wal", "-shm", "-journal"):
                Path(str(file)+suffix).unlink(missing_ok=True)
            with sqlite3.connect(src.as_uri()+"?mode=ro", uri=True) as live, sqlite3.connect(file) as copy:
                live.backup(copy)
            live.close()
            copy.close()
        papers = external.parent / "papers"
        if weights.root() != external:
            raise OSError("Expansion disconnected during backup")
        if papers.exists():
            from ris.artifacts.papers import health
            if health(verify=True).get("invalid", True):
                raise OSError("Expansion paper verification failed")
            shutil.copytree(papers, stage/"expansion/papers", ignore=shutil.ignore_patterns("._*", "*.tmp"))
        subprocess.run([server.pg_bin("pg_dump"), "-Fc", "--no-owner", "--no-acl", "-h", "127.0.0.1",
                        "-p", str(server.port()), "-U", server.DB_USER, "-f", str(stage/"research.dump"),
                        server.DB_NAME], env=server._env(), check=True)
        (stage/"COMMIT").write_text(subprocess.check_output(["git","rev-parse","HEAD"], cwd=repo_root(), text=True))
        print("Snapshot captured", stamp, flush=True)
        file = Path(tmp)/(stamp+".ris")
        encrypt(stage, file)
        digest = signature(file)
        for dest in destinations:
            out = dest/file.name
            partial = out.with_suffix(".part")
            if out.exists() or partial.exists():
                raise FileExistsError(out)
            if dest == HOME:
                file.rename(partial)
                file = out
            else:
                shutil.copyfile(file, partial)
                if signature(partial) != digest:
                    raise ValueError("Backup copy verification failed")
            out.with_suffix(".hmac").write_text(digest)
            partial.rename(out)
            print("Verified", out, out.stat().st_size, flush=True)
    return file


def restore(path, target):
    verify(path)
    target.mkdir(mode=0o700, exist_ok=False)
    encrypt(path, target, True)
    for file in target.rglob("*.sqlite"):
        with sqlite3.connect(file.as_uri()+"?mode=ro", uri=True) as c:
            if c.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError(file.name)
        c.close()
    if not (target/"var/editions").is_dir() or not (target/".agent/ledger/tasks.sqlite").is_file():
        raise ValueError("Missing editions or ledger")
    print("Restored", len(list((target/"var/editions").glob("*/manifest.json"))), "manifests and verified SQLite files")


def drill(file):
    from ris.scimem import db
    with tempfile.TemporaryDirectory(dir="/private/tmp") as scratch:
        root = Path(scratch)
        restore(file, root/"saved")
        dbdir = root/"pg"
        env = dict(os.environ, LC_ALL="en_US.UTF-8")
        def pg(tool, *args):
            subprocess.run([server.pg_bin(tool), *map(str, args)], check=True, env=env, stdout=subprocess.DEVNULL)
        pg("initdb", "-D", dbdir, "-U", "rischeck", "-A", "trust", "-E", "UTF8")
        pg("pg_ctl", "-D", dbdir, "-l", root/"log", "-o", f"-k {root} -c listen_addresses='' -p 56187", "-w", "start")
        try:
            pg("pg_restore", "--exit-on-error", "--no-owner", "--no-acl", "-U", "rischeck", "-h", root,
               "-p", "56187", "-d", "postgres", root/"saved/research.dump")
            with db.connect(f"host={root} port=56187 user=rischeck dbname=postgres") as conn:
                for table in ("users", "papers", "artifacts", "workspace_books", "user_preferences"):
                    print(table, conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"])
        finally:
            pg("pg_ctl", "-D", dbdir, "-m", "fast", "-w", "stop")


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("backup", "drill", "restore", "verify"))
    parser.add_argument("path", nargs="?", type=Path)
    parser.add_argument("--target", type=Path)
    args = parser.parse_args()
    if args.action == "backup":
        snapshot()
    elif not args.path:
        parser.error("Supply the archive path")
    elif args.action == "drill":
        drill(args.path)
    elif args.action == "verify":
        verify(args.path)
    elif args.target:
        restore(args.path, args.target)
    else:
        parser.error("Restore needs a new --target directory")
