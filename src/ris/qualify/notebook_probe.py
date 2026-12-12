"""P0.14: probe the Gemini Notebook remote MCP server with tools/list.

Run: python -m ris.qualify.notebook_probe [--project PROJECT_ID]
Exit 0: tools/list returned tools (catalogue snapshotted, token never persisted).
Exit 3: a prerequisite is missing (gcloud, project, ADC, notebook scope, API enablement); the code is printed.
"""

from __future__ import annotations

import argparse
import json

from ris.common.io import atomic_write_bytes, canonical_json, sha256_bytes, utc_now
from ris.common.paths import data_dir
from ris.providers.gemini_notebook import (
    ENDPOINT, NOTEBOOK_SCOPE, NotebookMCPClient, NotebookUnavailable, gcloud_path, mint_access_token,
    resolve_project, token_scopes,
)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project")
    args = ap.parse_args(argv)
    steps: list[dict] = []

    def step(name: str, ok: bool, detail: str = "") -> None:
        steps.append({"step": name, "ok": ok, "detail": detail})
        print(f"[{'ok' if ok else 'FAIL'}] {name}{': ' + detail if detail else ''}")

    try:
        g = gcloud_path()
        step("gcloud installed", bool(g), g or "not found")
        if not g:
            raise NotebookUnavailable("gcloud_missing", "install the Google Cloud CLI")
        project = resolve_project(args.project)
        step("project resolved", True, project)
        token = mint_access_token()
        step("ADC access token minted", True, "token held in memory only")
        scopes = token_scopes(token)
        has_scope = NOTEBOOK_SCOPE in scopes
        step("token carries notebook scope", has_scope, ", ".join(s.rsplit("/", 1)[-1] for s in scopes))
        if not has_scope:
            raise NotebookUnavailable("scope_missing", "re-run ADC login with the notebook scope")
        client = NotebookMCPClient(project, token_provider=lambda: token)
        tools = client.tools()
        step("tools/list", bool(tools), f"{len(tools)} tools from {ENDPOINT}")
        catalogue = {"endpoint": ENDPOINT, "probed_utc": utc_now(), "project": project,
                     "tools": [{"name": t.name, "description": t.description, "writes": t.writes,
                                "input_schema": t.input_schema} for t in sorted(tools.values(), key=lambda t: t.name)]}
        raw = canonical_json(catalogue).encode()
        digest = sha256_bytes(raw)
        atomic_write_bytes(data_dir() / "probes" / "notebook" / f"tools-{digest}.json", raw)
        for t in catalogue["tools"]:
            print(f"  {'W' if t['writes'] else 'R'} {t['name']}: {t['description'][:90]}")
        print(f"catalogue sha256 {digest}")
        raise SystemExit(0 if tools else 1)
    except NotebookUnavailable as exc:
        print(json.dumps({"unavailable": exc.code, "detail": str(exc), "steps": steps}, indent=2))
        raise SystemExit(3)


if __name__ == "__main__":
    main()
