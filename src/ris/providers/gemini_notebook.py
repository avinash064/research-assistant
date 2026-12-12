"""Gemini Notebook (NotebookLM) remote MCP client: Plan A workspace provider (ADR-0004).

Endpoint: https://notebook.googleapis.com/mcp (Streamable HTTP, JSON-RPC 2.0)
Auth: Application Default Credentials for a personal Google account with the
``https://www.googleapis.com/auth/notebook`` scope, plus ``x-goog-user-project``.

Invariants enforced here:
* Access tokens are minted on demand from ADC and never logged, persisted or returned in errors.
* Tool calls that may write or share content need explicit approval (``approved=True``):
  sending project data to an external provider needs human approval.
* Responses are untrusted data.

CLI:
  python -m ris.providers.gemini_notebook headers     # JSON headers for Claude Code headersHelper
  python -m ris.providers.gemini_notebook tools       # tools/list summary
"""

from __future__ import annotations

import itertools
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx

from ris.common.paths import repo_root
from ris.common.redact import redact
from ris.sources.http import USER_AGENT

ENDPOINT = "https://notebook.googleapis.com/mcp"
PROTOCOL_VERSION = "2026-07-28"
NOTEBOOK_SCOPE = "https://www.googleapis.com/auth/notebook"
LOCAL_CONFIG = Path("config/local/notebook.env")  # gitignored: RIS_NOTEBOOK_PROJECT=<id>
GCLOUD_FALLBACK_DIRS = ["/opt/homebrew/bin", "/usr/local/bin", str(Path.home() / "google-cloud-sdk" / "bin"),
                        "/opt/homebrew/share/google-cloud-sdk/bin"]
WRITE_VERB = re.compile(r"(create|add|upload|import|insert|update|edit|modify|delete|remove|share|publish|generate|"
                        r"write|set|move|rename|post|send)", re.I)


class NotebookUnavailable(RuntimeError):
    """A prerequisite is missing (gcloud, ADC, scope, project, API enablement). ``code`` is machine-readable."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class ApprovalRequired(PermissionError):
    pass


def gcloud_path() -> str | None:
    found = shutil.which("gcloud")
    if found:
        return found
    for d in GCLOUD_FALLBACK_DIRS:
        p = Path(d) / "gcloud"
        if p.exists():
            return str(p)
    return None


def resolve_project(explicit: str | None = None) -> str:
    if explicit:
        return explicit
    for var in ("RIS_NOTEBOOK_PROJECT", "GOOGLE_CLOUD_PROJECT"):
        if os.environ.get(var):
            return os.environ[var]
    cfg = repo_root() / LOCAL_CONFIG
    if cfg.exists():
        for line in cfg.read_text().splitlines():
            if line.strip().startswith("RIS_NOTEBOOK_PROJECT="):
                value = line.split("=", 1)[1].strip().strip("\"'")
                if value:
                    return value
    raise NotebookUnavailable("no_project", f"set RIS_NOTEBOOK_PROJECT or write it to {LOCAL_CONFIG}")


def mint_access_token() -> str:
    gcloud = gcloud_path()
    if not gcloud:
        raise NotebookUnavailable("gcloud_missing", "gcloud CLI not installed")
    proc = subprocess.run([gcloud, "auth", "application-default", "print-access-token"],
                          capture_output=True, text=True, timeout=60)
    token = proc.stdout.strip()
    if proc.returncode != 0 or not token:
        raise NotebookUnavailable(
            "adc_missing",
            "ADC token unavailable; run: gcloud auth application-default login "
            f"--scopes=https://www.googleapis.com/auth/cloud-platform,{NOTEBOOK_SCOPE} "
            "(if Google blocks gcloud's default client, add "
            "--client-id-file=config/local/notebook-oauth-client.json; see ADR-0004)",
        )
    return token


def token_scopes(token: str) -> list[str]:
    """Ask Google's token-info endpoint (the token's issuer) which scopes the token carries."""
    r = httpx.post("https://oauth2.googleapis.com/tokeninfo", data={"access_token": token}, timeout=30,
                   headers={"User-Agent": USER_AGENT})
    if r.status_code != 200:
        raise NotebookUnavailable("token_invalid", f"tokeninfo HTTP {r.status_code}")
    return r.json().get("scope", "").split()


def _parse_body(resp: httpx.Response) -> dict:
    ctype = resp.headers.get("content-type", "")
    if "text/event-stream" in ctype:
        messages = []
        for block in resp.text.split("\n\n"):
            data = "".join(line[5:].strip() for line in block.splitlines() if line.startswith("data:"))
            if data:
                messages.append(json.loads(data))
        # The last JSON-RPC message carrying a result/error answers the request.
        for msg in reversed(messages):
            if "result" in msg or "error" in msg:
                return msg
        raise ValueError("SSE stream carried no JSON-RPC response")
    return resp.json()


@dataclass
class ToolInfo:
    name: str
    description: str
    input_schema: dict
    writes: bool


class NotebookMCPClient:
    def __init__(self, project: str | None = None, *, token_provider=mint_access_token,
                 transport: httpx.BaseTransport | None = None, timeout_s: float = 60.0):
        self.project = resolve_project(project)
        self._token_provider = token_provider
        self._ids = itertools.count(1)
        self._http = httpx.Client(timeout=timeout_s, transport=transport, headers={"User-Agent": USER_AGENT})
        self._tools: dict[str, ToolInfo] | None = None

    def close(self) -> None:
        self._http.close()

    def rpc(self, method: str, params: dict | None = None) -> dict:
        """One JSON-RPC request with the exact headers the endpoint requires."""
        params = dict(params or {})
        params.setdefault("_meta", {})["io.modelcontextprotocol/protocolVersion"] = PROTOCOL_VERSION
        body = {"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params}
        headers = {
            "Authorization": f"Bearer {self._token_provider()}",
            "x-goog-user-project": self.project,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
            "Mcp-Method": method,
        }
        resp = self._http.post(ENDPOINT, json=body, headers=headers)
        if resp.status_code in (401, 403):
            detail = redact(resp.text[:600])
            code = "api_not_enabled" if "SERVICE_DISABLED" in detail or "has not been used" in detail else "forbidden"
            if "insufficient" in detail.lower() and "scope" in detail.lower():
                code = "scope_missing"
            raise NotebookUnavailable(code, f"HTTP {resp.status_code}: {detail}")
        if resp.status_code >= 400:
            raise RuntimeError(f"Notebook MCP HTTP {resp.status_code}: {redact(resp.text[:600])}")
        msg = _parse_body(resp)
        if "error" in msg:
            raise RuntimeError(f"JSON-RPC error {msg['error'].get('code')}: {redact(str(msg['error'].get('message')))}")
        return msg.get("result", {})

    def tools(self, refresh: bool = False) -> dict[str, ToolInfo]:
        if self._tools is None or refresh:
            tools, cursor = {}, None
            for _ in range(50):  # bounded pagination
                result = self.rpc("tools/list", {"cursor": cursor} if cursor else {})
                for t in result.get("tools", []):
                    ann = t.get("annotations") or {}
                    read_only = ann.get("readOnlyHint")
                    writes = (not read_only) if read_only is not None else bool(WRITE_VERB.search(t["name"]))
                    tools[t["name"]] = ToolInfo(t["name"], t.get("description", ""), t.get("inputSchema", {}), writes)
                cursor = result.get("nextCursor")
                if not cursor:
                    break
            self._tools = tools
        return self._tools

    def call_tool(self, name: str, arguments: dict, *, approved: bool = False) -> dict:
        tool = self.tools().get(name)
        if tool is None:
            raise KeyError(f"unknown Notebook tool {name!r}")
        if tool.writes and not approved:
            raise ApprovalRequired(f"tool {name!r} may write or share data; needs explicit human approval")
        return self.rpc("tools/call", {"name": name, "arguments": arguments})


def _cli(argv: list[str]) -> int:
    from ris.common.env import load_env

    load_env(warn=False)  # headersHelper stdout must stay pure JSON
    cmd = argv[0] if argv else "tools"
    try:
        if cmd == "headers":
            # Claude Code headersHelper: print a JSON object of headers on stdout, nothing else.
            print(json.dumps({"Authorization": f"Bearer {mint_access_token()}",
                              "x-goog-user-project": resolve_project()}))
            return 0
        if cmd == "tools":
            client = NotebookMCPClient()
            for t in client.tools().values():
                print(f"{'W' if t.writes else 'R'} {t.name}: {t.description[:100]}")
            return 0
    except NotebookUnavailable as exc:
        print(f"unavailable[{exc.code}]: {exc}", file=sys.stderr)
        return 3
    print("usage: python -m ris.providers.gemini_notebook [headers|tools]", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(_cli(sys.argv[1:]))
