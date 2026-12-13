"""P3.18: the Seatbelt profile denies by default and grants only what a job needs.

The live proof (control run outside vs. probe inside) is ``python -m ris.modelarch.sandbox qualify``; these tests
pin the profile text so a later edit cannot silently widen it.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from ris.modelarch.sandbox import Policy, clean_env, run


def _policy(tmp_path: Path) -> Policy:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    return Policy(read_dirs=[Path(sys.base_prefix), Path(sys.prefix)], read_files=[tmp_path / "in.txt"],
                  write_dirs=[run_dir], exec_files=[Path(sys.executable)])


def test_profile_denies_by_default_and_grants_no_network(tmp_path):
    text = _policy(tmp_path).render()
    lines = [ln for ln in text.splitlines() if not ln.startswith(";;")]
    assert lines[:2] == ["(version 1)", "(deny default)"]
    assert "network" not in "\n".join(lines)
    assert "mach-lookup" not in text
    assert "(allow default)" not in text
    writes = [ln for ln in lines if ln.startswith("(allow file-write*")]
    assert len(writes) == 1 and str((tmp_path / "run").resolve()) in writes[0]
    assert str(Path.home()) + '")' not in text  # the home folder itself is never granted
    execs = [ln for ln in lines if ln.startswith("(allow process-exec")]
    assert len(execs) == 1 and "/bin/sh" not in execs[0]


def test_clean_env_carries_no_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    monkeypatch.setenv("NVIDIA_API_KEY", "x")
    monkeypatch.setenv("SOME_TOKEN", "x")
    env = clean_env(tmp_path)
    assert not [k for k in env if any(w in k for w in ("KEY", "TOKEN", "SECRET"))]
    assert env["HF_HUB_OFFLINE"] == "1" and env["HOME"].startswith(str(tmp_path))


@pytest.mark.skipif(shutil.which("sandbox-exec") is None or sys.platform != "darwin", reason="macOS Seatbelt only")
def test_sandboxed_process_cannot_write_outside_or_exec(tmp_path):
    pol = _policy(tmp_path)
    outside = tmp_path / "outside.txt"
    code = (f"import subprocess\nopen({str(pol.write_dirs[0] / 'ok.txt')!r}, 'w').write('ok')\n"
            f"try:\n    open({str(outside)!r}, 'w').write('x'); print('WROTE')\nexcept PermissionError: print('DENIED')\n"
            "try:\n    subprocess.run(['/bin/sh', '-c', 'true']); print('EXEC')\nexcept PermissionError: print('NOEXEC')\n")
    log = tmp_path / "run" / "t.log"
    meta = run([sys.executable, "-I", "-c", code], pol, env=clean_env(tmp_path / "run"), cwd=tmp_path / "run",
               timeout=60, log_path=log)
    out = log.read_text()
    assert meta["exit_code"] == 0, out
    assert "DENIED" in out and "NOEXEC" in out and not outside.exists()
    assert (pol.write_dirs[0] / "ok.txt").read_text() == "ok"
    subprocess.run(["true"])  # the test process itself is unaffected
