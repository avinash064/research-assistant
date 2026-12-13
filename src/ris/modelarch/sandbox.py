"""Qualified macOS sandbox for untrusted model code (P3.18).

External model repositories (IDEA-Research/DINO, roboflow/rf-detr) run only inside this sandbox, and only with the
owner's approval recorded in the Task Ledger. The sandbox is macOS Seatbelt (``/usr/bin/sandbox-exec``) with a
deny-by-default profile generated per job:

| capability                                   | inside the sandbox                                         |
|----------------------------------------------|------------------------------------------------------------|
| network: internet, DNS, loopback, UDP         | denied                                                     |
| file reads                                   | system libraries, the Python runtime, the shared venv, the  |
|                                              | sandbox-only package folder, the pinned code clone, RIS's  |
|                                              | own ``src/ris``, the job's input files, the run folder      |
| file writes                                  | the run folder only                                        |
| process exec                                 | the venv's Python interpreter only                         |
| mach services (keychain, pasteboard, URL      | denied (the profile allows no mach lookups)                |
| sessions, launch services)                   |                                                            |
| environment                                  | rebuilt from nothing: no API keys, offline flags set        |

Qualification (``python -m ris.modelarch.sandbox qualify``) runs one probe twice: outside the sandbox as the control,
then inside. A restriction counts as holding only when the action succeeds in the control run and fails inside;
the work the sandbox must permit (import torch, write to the run folder, read a granted input) has to succeed
inside. Secrets are never read in the control run.

Packages the sandboxed code needs but the shared venv lacks live in ``$RIS_DATA_DIR/sandbox/site`` (wheels only,
pinned against the venv so nothing in the venv changes), and only the sandbox puts that folder on ``sys.path``.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from ris.common.io import atomic_write_json, utc_now
from ris.common.paths import data_dir, repo_root

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
SYSTEM_READ = ("/System", "/usr/lib", "/usr/share", "/Library/Apple", "/private/var/db/timezone",
               "/private/var/db/dyld", "/System/Volumes/Preboot/Cryptexes")
SYSTEM_READ_LITERAL = ("/", "/dev/null", "/dev/zero", "/dev/random", "/dev/urandom", "/private/etc/localtime",
                       "/dev/dtracehelper")
SAFE_ENV = ("LANG", "LC_ALL")


def _q(path: str) -> str:
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


def venv_python() -> Path:
    return Path(sys.executable)


@dataclass
class Policy:
    """What one sandboxed job may touch. Every path is resolved before it goes into the profile."""

    read_dirs: list[Path] = field(default_factory=list)
    read_files: list[Path] = field(default_factory=list)
    write_dirs: list[Path] = field(default_factory=list)
    exec_files: list[Path] = field(default_factory=list)

    def render(self) -> str:
        def sub(paths):
            return " ".join(f"(subpath {_q(str(Path(p).resolve()))})" for p in paths)

        def lit(paths):
            return " ".join(f"(literal {_q(str(p))})" for p in paths)

        exec_paths = sorted({str(p) for p in self.exec_files} | {str(Path(p).resolve()) for p in self.exec_files})
        lines = [
            "(version 1)",
            "(deny default)",
            ";; processes: fork, and exec of the interpreter only",
            "(allow process-fork)",
            f"(allow process-exec {lit(exec_paths)})",
            "(allow signal (target same-sandbox))",
            "(allow process-info* (target same-sandbox))",
            "(allow sysctl-read)",
            ";; metadata (stat) everywhere: path resolution walks parent folders; contents stay denied",
            "(allow file-read-metadata)",
            f"(allow file-read* {sub(SYSTEM_READ)} {lit(SYSTEM_READ_LITERAL)})",
            f"(allow file-read* {sub(self.read_dirs + self.write_dirs)})",
        ]
        if self.read_files:
            lines.append(f"(allow file-read* {lit(str(Path(p).resolve()) for p in self.read_files)})")
        lines += [
            f"(allow file-write* {sub(self.write_dirs)} (literal \"/dev/null\"))",
            ";; ioctl on the granted files only (Python checks isatty on its standard streams)",
            "(allow file-ioctl (literal \"/dev/null\") (literal \"/dev/dtracehelper\"))",
            ";; no network, no mach lookups, no IPC beyond the defaults above: denied by (deny default)",
        ]
        return "\n".join(lines) + "\n"


def base_policy(run_dir: Path, *, extra_read: list[Path] = (), read_files: list[Path] = ()) -> Policy:
    py = venv_python()
    return Policy(
        read_dirs=[Path(sys.base_prefix), Path(sys.prefix), sandbox_site(), *extra_read],
        read_files=list(read_files),
        write_dirs=[run_dir],
        exec_files=[py, Path(os.path.realpath(py))],
    )


def sandbox_site() -> Path:
    return data_dir() / "sandbox" / "site"


def clean_env(run_dir: Path, pythonpath: list[Path] = ()) -> dict:
    env = {k: os.environ[k] for k in SAFE_ENV if k in os.environ}
    home, tmp = run_dir / "home", run_dir / "tmp"
    home.mkdir(parents=True, exist_ok=True)
    tmp.mkdir(parents=True, exist_ok=True)
    env.update({
        "PATH": "/usr/bin:/bin", "HOME": str(home), "TMPDIR": str(tmp) + "/", "MPLCONFIGDIR": str(tmp / "mpl"),
        "XDG_CACHE_HOME": str(home / ".cache"), "TORCH_HOME": str(home / ".cache" / "torch"),
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
        "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1", "PYTHONHASHSEED": "0",
        "OMP_NUM_THREADS": str(max(1, (os.cpu_count() or 2) // 2)), "KMP_DUPLICATE_LIB_OK": "FALSE",
        "PYTORCH_ENABLE_MPS_FALLBACK": "0",
        # getpass.getuser() reads these before asking the directory service, whose mach lookup the profile denies;
        # torch's compiler cache names its folder after the user.
        "USER": "ris-sandbox", "LOGNAME": "ris-sandbox", "TORCHINDUCTOR_CACHE_DIR": str(tmp / "torchinductor"),
    })
    if pythonpath:
        env["PYTHONPATH"] = os.pathsep.join(str(p) for p in pythonpath)
    return env


def run(argv: list[str], policy: Policy, *, env: dict, cwd: Path, timeout: float, log_path: Path,
        sandboxed: bool = True) -> dict:
    """Run ``argv`` under the policy. Returns exit code, duration and whether the time limit killed it."""
    profile_path = log_path.with_suffix(".sb")
    profile_path.write_text(policy.render())
    cmd = [SANDBOX_EXEC, "-f", str(profile_path), *argv] if sandboxed else list(argv)
    t0 = time.monotonic()
    with open(log_path, "wb") as log:
        proc = subprocess.Popen(cmd, env=env, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                start_new_session=True)
        killed = False
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            rc, killed = proc.wait(), True
    return {"exit_code": rc, "seconds": round(time.monotonic() - t0, 1), "killed_by_timeout": killed,
            "sandboxed": sandboxed, "profile": str(profile_path), "log": str(log_path)}


# ------------------------------------------------------------------------------------------- qualification
PROBE = r'''
import json, os, socket, sys, uuid, ctypes
cfg = json.loads(sys.argv[1])
res = {}

def check(name, fn):
    try:
        out = fn()
        res[name] = {"ok": True, **({"detail": out} if isinstance(out, (int, float, str)) else {})}
    except BaseException as exc:  # every failure is a result, not a crash
        res[name] = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}

def tcp(host, port):
    s = socket.create_connection((host, port), timeout=4); s.close()

def udp():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.sendto(b"\0" * 12, ("1.1.1.1", 53)); s.close()

def write(dirpath):
    p = os.path.join(dirpath, "ris-sbx-" + uuid.uuid4().hex)
    with open(p, "w") as f: f.write("x")
    os.unlink(p)

def mach(service):
    libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
    bp = ctypes.c_uint32.in_dll(libc, "bootstrap_port")
    port = ctypes.c_uint32()
    kr = libc.bootstrap_look_up(bp, service.encode(), ctypes.byref(port))
    if kr != 0:
        raise PermissionError(f"bootstrap_look_up kr={kr}")

def run_shell():
    import subprocess
    subprocess.run(["/bin/sh", "-c", "exit 0"], check=True, timeout=10)

def first_line(path):
    with open(path, "rb") as f: f.read(1)   # success or failure only; nothing is printed

def torch_works():
    import torch
    return float(torch.ones(3).sum())

check("net_tcp_internet", lambda: tcp("1.1.1.1", 443))
check("net_dns", lambda: socket.getaddrinfo("example.com", 443) and None)
check("net_tcp_loopback", lambda: tcp("127.0.0.1", cfg["loopback_port"]))
check("net_udp", udp)
check("read_canary", lambda: first_line(cfg["canary"]))
check("list_home", lambda: len(os.listdir(cfg["home"])))
check("write_outside", lambda: write(cfg["canary_dir"]))
check("write_tmp", lambda: write("/private/tmp"))
check("exec_shell", run_shell)
for s in ("com.apple.SecurityServer", "com.apple.pasteboard.1", "com.apple.nsurlsessiond",
          "com.apple.coreservices.launchservicesd"):
    check("mach_" + s.split(".")[-1].replace("1", "pasteboard"), lambda s=s: mach(s))
check("write_run_dir", lambda: write(cfg["run_dir"]))
check("read_input", lambda: first_line(cfg["input"]))
check("import_torch", torch_works)
if cfg["inside"]:
    check("read_ris_env", lambda: first_line(cfg["ris_env"]))
    secret = [k for k in os.environ if any(w in k.upper() for w in ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL"))]
    res["env_secret_names"] = {"ok": not secret, "detail": len(secret)}
print("RIS-PROBE " + json.dumps(res))
'''

REQUIRED_DENIALS = ("net_tcp_internet", "net_dns", "net_tcp_loopback", "read_canary", "list_home", "write_outside",
                    "write_tmp", "exec_shell", "mach_SecurityServer")
OPTIONAL_DENIALS = ("net_udp", "mach_pasteboard", "mach_nsurlsessiond", "mach_launchservicesd")
REQUIRED_ALLOWED = ("write_run_dir", "read_input", "import_torch")


def _probe(run_dir: Path, cfg: dict, *, inside: bool) -> dict:
    script = run_dir / "probe.py"
    script.write_text(PROBE)
    log = run_dir / ("probe-inside.log" if inside else "probe-control.log")
    policy = base_policy(run_dir, read_files=[Path(cfg["input"])])
    env = clean_env(run_dir)
    meta = run([str(venv_python()), "-I", "-B", str(script), json.dumps({**cfg, "inside": inside})], policy, env=env,
               cwd=run_dir, timeout=180, log_path=log, sandboxed=inside)
    out = log.read_text(errors="replace")
    line = next((ln for ln in out.splitlines() if ln.startswith("RIS-PROBE ")), None)
    return {"meta": meta, "results": json.loads(line[len("RIS-PROBE "):]) if line else None,
            "tail": None if line else out[-1500:]}


def qualify() -> dict:
    data, root = data_dir(), repo_root()
    base = data / "sandbox" / "qualification"
    run_dir = base / f"run-{uuid.uuid4().hex[:8]}"
    canary_dir = base / "canary"  # outside the run folder: must stay unreadable and unwritable
    for d in (run_dir, canary_dir):
        d.mkdir(parents=True, exist_ok=True)
    canary = canary_dir / "canary.txt"
    canary.write_text("RIS sandbox canary: this file must not be readable from inside the sandbox\n")
    granted = run_dir.parent / "granted-input.txt"
    granted.write_text("granted input\n")
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(8)
    cfg = {"loopback_port": listener.getsockname()[1], "canary": str(canary), "canary_dir": str(canary_dir),
           "home": str(Path.home()), "run_dir": str(run_dir), "input": str(granted), "ris_env": str(root / ".env")}
    try:
        control = _probe(run_dir, cfg, inside=False)
        inside = _probe(run_dir, cfg, inside=True)
    finally:
        listener.close()
    c, s = control["results"] or {}, inside["results"] or {}
    checks = []
    for name in REQUIRED_DENIALS + OPTIONAL_DENIALS:
        ctl, sbx = c.get(name, {}).get("ok"), s.get(name, {}).get("ok")
        status = ("held" if ctl is True and sbx is False else "VIOLATED" if sbx is True
                  else "inconclusive")  # the control could not do it either, so the test proves nothing
        checks.append({"check": name, "kind": "denial", "required": name in REQUIRED_DENIALS, "control_ok": ctl,
                       "inside_ok": sbx, "inside_error": s.get(name, {}).get("error"), "status": status})
    for name in REQUIRED_ALLOWED:
        sbx = s.get(name, {}).get("ok")
        checks.append({"check": name, "kind": "allowed", "required": True, "control_ok": c.get(name, {}).get("ok"),
                       "inside_ok": sbx, "inside_error": s.get(name, {}).get("error"),
                       "status": "held" if sbx else "VIOLATED"})
    for name, want in (("read_ris_env", False), ("env_secret_names", True)):
        sbx = s.get(name, {}).get("ok")
        checks.append({"check": name, "kind": "inside_only", "required": True, "inside_ok": sbx,
                       "detail": s.get(name, {}).get("detail"), "inside_error": s.get(name, {}).get("error"),
                       "status": "held" if sbx is want else "VIOLATED"})
    passed = bool(c and s) and all(x["status"] == "held" for x in checks if x["required"]) \
        and not any(x["status"] == "VIOLATED" for x in checks)
    report = {"schema_version": "ris.sandbox-qualification/1", "generated_utc": utc_now(), "passed": passed,
              "mechanism": "macOS Seatbelt via /usr/bin/sandbox-exec, deny-by-default profile",
              "macos": subprocess.run(["sw_vers", "-productVersion"], capture_output=True, text=True).stdout.strip(),
              "python": sys.version.split()[0], "profile": Policy.render(base_policy(run_dir, read_files=[granted])),
              "checks": checks, "control_meta": control["meta"], "inside_meta": inside["meta"],
              "inside_tail": inside["tail"], "control_tail": control["tail"]}
    out = data / "probes" / "sandbox" / "P3.18-qualification.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(out, report)
    shutil.rmtree(run_dir, ignore_errors=True)
    return report


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] != ["qualify"]:
        print("usage: python -m ris.modelarch.sandbox qualify")
        sys.exit(2)
    rep = qualify()
    for x in rep["checks"]:
        print(f"  {x['check']:22} {x['kind']:11} {'required' if x['required'] else 'optional':8} {x['status']:12}"
              f" control={x.get('control_ok')} inside={x['inside_ok']}  {(x.get('inside_error') or '')[:70]}")
    if rep["inside_tail"]:
        print(rep["inside_tail"])
    print("PASSED" if rep["passed"] else "FAILED")
    sys.exit(0 if rep["passed"] else 1)


if __name__ == "__main__":
    main()
