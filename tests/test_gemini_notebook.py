import json

import httpx
import pytest

from ris.providers.gemini_notebook import (
    ENDPOINT, PROTOCOL_VERSION, ApprovalRequired, NotebookMCPClient, NotebookUnavailable, resolve_project,
)

TOKEN = "ya29.test-token-value-should-never-leak-0123456789"
TOOLS = {"tools": [
    {"name": "list_notebooks", "description": "List notebooks", "inputSchema": {"type": "object"},
     "annotations": {"readOnlyHint": True}},
    {"name": "add_source", "description": "Add a source", "inputSchema": {"type": "object"}},
]}


def make_client(handler, project="demo-project"):
    return NotebookMCPClient(project, token_provider=lambda: TOKEN, transport=httpx.MockTransport(handler))


def test_tools_list_request_matches_required_contract():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": TOOLS})

    tools = make_client(handler).tools()
    assert seen["url"] == ENDPOINT
    h = seen["headers"]
    assert h["authorization"] == f"Bearer {TOKEN}"
    assert h["x-goog-user-project"] == "demo-project"
    assert h["content-type"] == "application/json"
    assert h["mcp-protocol-version"] == PROTOCOL_VERSION == "2026-07-28"
    assert h["mcp-method"] == "tools/list"
    assert seen["body"] == {"jsonrpc": "2.0", "id": 1, "method": "tools/list",
                            "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}}
    assert tools["list_notebooks"].writes is False and tools["add_source"].writes is True


def test_sse_response_is_parsed():
    def handler(request):
        body = "event: message\ndata: " + json.dumps({"jsonrpc": "2.0", "id": 1, "result": TOOLS}) + "\n\n"
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})

    assert set(make_client(handler).tools()) == {"list_notebooks", "add_source"}


def test_write_tools_require_explicit_approval():
    calls = []

    def handler(request):
        body = json.loads(request.content)
        calls.append(body["method"])
        if body["method"] == "tools/list":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": TOOLS})
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {"content": []}})

    c = make_client(handler)
    with pytest.raises(ApprovalRequired):
        c.call_tool("add_source", {"url": "https://arxiv.org/abs/2005.12872"})
    assert "tools/call" not in calls
    c.call_tool("list_notebooks", {})
    c.call_tool("add_source", {"url": "https://arxiv.org/abs/2005.12872"}, approved=True)
    assert calls.count("tools/call") == 2


@pytest.mark.parametrize("status,text,code", [
    (403, "Gemini Notebook API has not been used in project demo-project before or it is disabled. SERVICE_DISABLED",
     "api_not_enabled"),
    (403, "Request had insufficient authentication scopes.", "scope_missing"),
    (401, "Request had invalid authentication credentials.", "forbidden"),
])
def test_auth_failures_are_classified_without_leaking_token(status, text, code):
    def handler(request):
        return httpx.Response(status, text=text + f" (token echoed: {TOKEN})")

    with pytest.raises(NotebookUnavailable) as exc:
        make_client(handler).tools()
    assert exc.value.code == code
    assert TOKEN not in str(exc.value)


def test_jsonrpc_error_surfaces():
    def handler(request):
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "nope"}})

    with pytest.raises(RuntimeError, match="-32601"):
        make_client(handler).tools()


def test_project_resolution(monkeypatch, tmp_path):
    monkeypatch.delenv("RIS_NOTEBOOK_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.setenv("RIS_REPO_ROOT", str(tmp_path))
    with pytest.raises(NotebookUnavailable) as exc:
        resolve_project()
    assert exc.value.code == "no_project"
    (tmp_path / "config" / "local").mkdir(parents=True)
    (tmp_path / "config" / "local" / "notebook.env").write_text("RIS_NOTEBOOK_PROJECT=my-proj\n")
    assert resolve_project() == "my-proj"
    monkeypatch.setenv("RIS_NOTEBOOK_PROJECT", "env-proj")
    assert resolve_project() == "env-proj"
    assert resolve_project("explicit") == "explicit"
