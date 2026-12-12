"""P0.11: qualify the Quarto toolchain on the sample book in books/sample.

Acceptance: the pinned Quarto version renders the sample book to HTML, with resolved cross-references, citations
and math. PDF and EPUB status is recorded. HTML is mandatory; PDF and EPUB are optional build targets
(blueprint §9: "HTML first, PDF/EPUB optional").

Exit codes: 0 HTML qualified · 1 HTML failed · 3 Quarto missing or not the pinned version.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from ris.common.io import atomic_write_json, sha256_file, utc_now
from ris.common.paths import repo_root

PINNED = "1.11.9"
BOOK = Path("books/sample")


def quarto_path() -> str | None:
    for cand in (os.environ.get("RIS_QUARTO"), shutil.which("quarto"), str(Path.home() / ".local/bin/quarto"),
                 "/Applications/quarto/bin/quarto"):
        if cand and Path(cand).exists():
            return cand
    return None


def _render(quarto: str, book: Path, fmt: str, timeout: int, output_dir: str | None = None) -> dict:
    t0 = time.monotonic()
    argv = [quarto, "render", str(book), "--to", fmt] + (["--output-dir", output_dir] if output_dir else [])
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        log = re.sub(r"\x1b\[[0-9;]*m", "", (proc.stderr or "") + (proc.stdout or ""))
        errs = [ln for ln in log.splitlines() if re.search(r"error|not found|missing|cannot|failed", ln, re.I)]
        ok, tail = proc.returncode == 0, "\n".join(errs[-4:]) or log[-600:]
    except subprocess.TimeoutExpired:
        ok, tail = False, f"timeout after {timeout}s"
    return {"format": fmt, "ok": ok, "seconds": round(time.monotonic() - t0, 1), "log_tail": tail if not ok else ""}


def main() -> int:
    root = repo_root()
    book = root / BOOK
    quarto = quarto_path()
    if not quarto:
        print("[missing] quarto not found (PATH, ~/.local/bin, RIS_QUARTO)")
        return 3
    version = subprocess.run([quarto, "--version"], capture_output=True, text=True).stdout.strip()
    print(f"[{'ok' if version == PINNED else 'mismatch'}] quarto {version} at {quarto} (pinned {PINNED})")
    if version != PINNED:
        return 3

    out = book / "_book"
    if out.exists():
        shutil.rmtree(out)  # clean build: only generated output, never sources
    results = [_render(quarto, book, "html", 300)]
    html = out / "index.html"
    checks = {"index.html": html.exists()}
    if html.exists():
        pages = {p.name: p.read_text(errors="replace") for p in out.glob("*.html")}
        matching = next((v for k, v in pages.items() if "matching" in k), "")
        setpred = next((v for k, v in pages.items() if "set-prediction" in k), "")
        refs = next((v for k, v in pages.items() if k.startswith("references")), "")
        checks.update({
            "chapters rendered (>=4 pages)": len(pages) >= 4,
            "equation cross-ref resolved": bool(re.search(r'href="#eq-assignment"[^>]*>Equation', matching)),
            "section cross-ref resolved": "?@sec" not in matching + setpred and "Chapter" in setpred,
            "citation resolved": "Carion" in refs and "?@carion" not in setpred,
            "math emitted": "\\mathfrak{S}_N" in matching or "math display" in matching,
            "code listing emitted": "linear_sum_assignment" in matching,
        })
    html_ok = results[0]["ok"] and all(checks.values())
    for fmt, timeout in (("epub", 300), ("pdf", 600)):  # separate dirs: never clobber the HTML book
        results.append(_render(quarto, book, fmt, timeout, output_dir=f"_build/{fmt}"))
    html_ok = html_ok and html.exists()

    for r in results:
        print(f"[{'ok' if r['ok'] else 'fail'}] render {r['format']} in {r['seconds']}s"
              + (f": {r['log_tail'].strip()}" if not r["ok"] else ""))
    for name, ok in checks.items():
        print(f"  [{'ok' if ok else 'FAIL'}] {name}")
    artifacts = {str(p.relative_to(book)): sha256_file(p) for p in sorted((book / "_build").rglob("*"))
                 if p.is_file() and p.suffix in {".epub", ".pdf"}}
    report = {"run_utc": utc_now(), "quarto": version, "quarto_path": quarto, "book": str(BOOK),
              "results": results, "html_checks": checks, "html_qualified": html_ok, "binary_artifacts": artifacts,
              "note": "HTML is mandatory; PDF/EPUB optional (blueprint §9). Byte-identical PDFs are not claimed."}
    dest = Path(os.environ.get("RIS_DATA_DIR", root / "var")) / "probes" / "quarto" / "P0.11-report.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(dest, report)
    print(json.dumps({"html_qualified": html_ok, "epub": results[1]["ok"], "pdf": results[2]["ok"]}))
    return 0 if html_ok else 1


if __name__ == "__main__":
    sys.exit(main())
