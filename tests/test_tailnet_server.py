"""Private research and inference server (TS02-TS05, TS09 regression): the remote research gateway, the local app's
locality check under forged proxy headers, the readers' /arch routes, the inference gateway and the shared model
queue. No network: temporary database per test, a fake engine for the gateway."""
from __future__ import annotations

import json
import threading
import uuid

import pytest

psycopg = pytest.importorskip("psycopg")
httpx = pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from ris.llm import scheduler  # noqa: E402
from ris.online import auth, cache  # noqa: E402

from tests.test_online_memory import conn, dsn  # noqa: E402,F401  (fixtures)

FORGED = [{"X-Forwarded-For": "127.0.0.1"}, {"Forwarded": "for=127.0.0.1"}, {"X-Real-IP": "127.0.0.1"},
          {"Tailscale-User-Login": "avinash@example.com"}]


def _token(client, user="alice"):
    r = client.post("/api/login", json={"user": user, "password": f"{user}-password-123"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ------------------------------------------------------------------------------------------- research gateway
def test_remote_gateway_has_no_studio_admin_or_engineer_powers(dsn, conn):
    from ris.online.app import create_app

    auth.grant_role(conn, "alice", "engineer")
    # Even if the remote listener's peer looked like this machine, nothing there is local.
    with TestClient(create_app(worker=False, dsn=dsn, remote=True, studio_hosts=("testclient",))) as client:
        h = _token(client)
        me = client.get("/api/me", headers=h).json()
        assert me["remote"] is True and "engineer" not in me["roles"]
        for path in ("/studio/", "/studio/api/overview", "/studio/api/ledger", "/studio/book/index.html",
                     "/studio/api/collection"):
            assert client.get(path, headers=h).status_code == 404, path
        for path in ("/api/admin/limits", "/api/admin/models"):
            assert client.get(path, headers=h).status_code == 404, path
        assert client.post("/api/admin/models/load", headers=h, json={"key": "qwen3.5-4b"}).status_code == 404
        r = client.post("/api/papers/arxiv:2401.00001/analyze", headers=h, json={"kind": "blog.v3", "plan": "a"})
        assert r.status_code == 403 and "only on the Mac" in r.json()["detail"]
        # The workspace offers neither the Studio nor Gemini to the remote engineer.
        home = client.get("/api/workspace/home", headers=h)
        assert home.status_code in (200, 404) and not (home.status_code == 200 and home.json().get("studio"))
        # Studio Netron links (older blogs and books) lead to the readers' routes instead.
        r = client.get("/studio/netron/index.html?url=%2Fstudio%2Fmodels%2Fab%2Fm.onnx", headers=h,
                       follow_redirects=False)
        assert r.status_code == 307 and r.headers["location"] == "/arch/netron/index.html?url=%2Farch%2Fmodels%2Fab%2Fm.onnx"
        assert client.get("/studio/models/ab/m.onnx", headers=h, follow_redirects=False).headers["location"] \
            == "/arch/models/ab/m.onnx"


def test_remote_login_cookie_is_secure_and_host_is_checked(dsn, conn):
    from ris.online.app import create_app

    app = create_app(worker=False, dsn=dsn, remote=True, allowed_hosts=("mac.example.ts.net", "testserver"))
    with TestClient(app) as client:
        r = client.post("/api/login", json={"user": "bob", "password": "bob-password-123"})
        assert r.status_code == 200 and "secure" in r.headers["set-cookie"].lower()
        assert client.get("/", headers={"Host": "evil.example"}).status_code == 400
        assert client.get("/", headers={"Host": "mac.example.ts.net"}).status_code == 200


@pytest.mark.parametrize("forged", FORGED)
def test_forged_proxy_headers_never_make_a_request_local(dsn, conn, forged):
    from ris.online.app import create_app

    auth.grant_role(conn, "alice", "engineer")
    with TestClient(create_app(worker=False, dsn=dsn, studio_hosts=("testclient",))) as client:
        h = _token(client)
        assert client.get("/api/admin/limits", headers=h).status_code == 200          # really local: allowed
        assert client.get("/api/admin/limits", headers={**h, **forged}).status_code == 404
        assert client.get("/studio/api/overview", headers={**h, **forged}).status_code == 404
        assert "engineer" in client.get("/api/me", headers=h).json()["roles"]


def test_local_only_figures_never_leave_through_the_remote_gateway(dsn, conn, tmp_path, monkeypatch):
    from ris.online import app as online_app

    sha = "e" * 64
    obj = tmp_path / "artifacts" / "objects" / sha[:2] / sha[2:4]
    obj.mkdir(parents=True)
    (obj / sha).write_bytes(b"\x89PNG fake")
    monkeypatch.setattr(online_app, "data_dir", lambda: tmp_path)
    with conn.transaction():
        cache.publish(conn, {"kind": "blog.v3", "paper_id": "arxiv:2401.00001", "revision": "v1"},
                      {"blocks": [{"figures": [{"image": None, "local_image": sha}]}]},
                      scope="global", paper_id="arxiv:2401.00001", created_by="alice")
    with TestClient(online_app.create_app(worker=False, dsn=dsn, remote=True, studio_hosts=("testclient",))) as c:
        token = _token(c, "bob")["Authorization"][7:]
        c.cookies.set("ris_session", token)
        assert c.get(f"/fig/{sha}").status_code == 404
    with TestClient(online_app.create_app(worker=False, dsn=dsn, studio_hosts=("testclient",))) as c:
        _token(c, "bob")
        assert c.get(f"/fig/{sha}").status_code == 200                                  # on this Mac
        assert c.get(f"/fig/{sha}", headers=FORGED[3]).status_code == 404               # proxied: not local


# ------------------------------------------------------------------------------------------- /arch routes
def _arch_data(tmp_path):
    models = tmp_path / "models" / "m1"
    models.mkdir(parents=True)
    for name in ("m1.onnx", "m1.pth", "m1.pt2"):
        (models / name).write_bytes(b"x" * 10)
    (tmp_path / "models" / "m1" / "ir.json").write_text(json.dumps({"nodes": 3, "token": "AIza" + "x" * 35}))
    reg = {"models": {"m1": {"label": "M1", "manifest": "models/m1/ir.json", "artifacts": [
        {"id": "a" * 16, "name": "m1.onnx", "path": "models/m1/m1.onnx", "graph": True},
        {"id": "b" * 16, "name": "m1.pth", "path": "models/m1/m1.pth"},
        {"id": "c" * 16, "name": "m1.pt2", "path": "models/m1/m1.pt2"},
        {"id": "d" * 16, "name": "x.onnx", "path": "../outside.onnx"}]}}}
    (tmp_path / "models" / "registry.json").write_text(json.dumps(reg))
    (tmp_path / "outside.onnx").write_bytes(b"x")


def test_arch_routes_serve_exported_graphs_only_to_signed_in_readers(dsn, conn, tmp_path, monkeypatch):
    from ris.online import app as online_app

    _arch_data(tmp_path)
    monkeypatch.setattr(online_app, "data_dir", lambda: tmp_path)
    with TestClient(online_app.create_app(worker=False, dsn=dsn, remote=True)) as client:
        assert client.get(f"/arch/models/{'a' * 16}/m1.onnx").status_code == 401        # signed out
        h = _token(client, "bob")
        r = client.get(f"/arch/models/{'a' * 16}/m1.onnx", headers=h)
        assert r.status_code == 200 and r.content == b"x" * 10
        for aid, name in (("b" * 16, "m1.pth"), ("c" * 16, "m1.pt2"), ("d" * 16, "x.onnx"), ("a" * 16, "m1.pth"),
                          ("a" * 16, "..%2Fm1.onnx")):
            assert client.get(f"/arch/models/{aid}/{name}", headers=h).status_code == 404, name
        r = client.get("/arch/view/m1", headers=h, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith(
            "/arch/netron/index.html?url=%2Farch%2Fmodels%2F" + "a" * 16)
        arch = client.get("/arch/api/architectures", headers=h).json()
        assert [a["name"] for a in arch["models"][0]["artifacts"]] == ["m1.onnx", "x.onnx"]
        ir = client.get("/arch/api/architectures/m1/ir", headers=h).json()
        assert ir["nodes"] == 3 and "AIza" not in json.dumps(ir)                       # redacted
        assert client.post("/arch/api/architectures", headers=h).status_code == 405


# ------------------------------------------------------------------------------------------- inference gateway
class FakeEngine:
    """An OpenAI-compatible engine that answers asynchronously and counts overlapping generations."""

    def __init__(self):
        self.bodies, self.delay, self.active, self.peak = [], 0.0, 0, 0

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        import asyncio

        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "/Users/x/model"}]})
        body = json.loads(request.content)
        self.bodies.append(body)
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(self.delay)
        finally:
            self.active -= 1
        usage = {"prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15}
        meta = {"id": "c1", "model": "/Users/x/model", "system_fingerprint": "macOS-27.0-arm64", "created": 1}
        if not body.get("stream"):
            return httpx.Response(200, json={**meta, "object": "chat.completion", "usage": usage, "choices": [
                {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "Hi there"}}]})
        chunks = [{**meta, "choices": [{"index": 0, "delta": {"content": t}}]} for t in ("Hi", " there")]
        chunks.append({**meta, "choices": [], "usage": usage})
        text = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})


@pytest.fixture()
def gw(dsn, conn):
    from ris.llm.gateway import add_key, create_gateway

    fake, base = FakeEngine(), f"http://127.0.0.1:{uuid.uuid4().int % 50000 + 10000}"  # its own queue
    served = {"alias": "qwen3.5-4b", "upstream_model": "/Users/x/model", "base_url": base, "context_tokens": 4096,
              "quantization": "MLX 4-bit", "runtime": "mlx-lm", "extra_body": {}}
    app = create_gateway(dsn=dsn, served=lambda: served, transport=httpx.MockTransport(fake))
    _, key = add_key(conn, "laptop", owner="alice")
    with TestClient(app) as client:
        yield client, {"Authorization": f"Bearer {key}"}, fake, served, conn


def _chat(**kw):
    return {"model": "qwen3.5-4b", "messages": [{"role": "user", "content": "Say hi"}], "max_tokens": 16, **kw}


def test_gateway_requires_a_key_and_lists_only_the_allowlisted_model(gw):
    client, h, *_ = gw
    assert client.get("/v1/models").status_code == 401
    assert client.get("/v1/models", headers={"Authorization": "Bearer ris-" + "x" * 48}).status_code == 401
    assert client.post("/v1/chat/completions", json=_chat()).status_code == 401
    models = client.get("/v1/models", headers=h).json()["data"]
    assert [m["id"] for m in models] == ["qwen3.5-4b"] and "/Users" not in json.dumps(models)
    health = client.get("/health").json()
    assert health == {"status": "ok"}                                                  # no details without a key
    assert client.get("/health", headers=h).json()["queue"]["slots"] == 1


def test_gateway_never_lets_a_request_choose_the_engine_model_or_adapters(gw):
    client, h, fake, *_ = gw
    assert client.post("/v1/chat/completions", headers=h, json=_chat(model="/Users/x/other")).status_code == 404
    r = client.post("/v1/chat/completions", headers=h,
                    json=_chat(adapters="/tmp/evil", adapter_path="/tmp/evil", draft_model="/tmp/m", temperature=0.2))
    assert r.status_code == 200
    sent = fake.bodies[-1]
    assert sent["model"] == "/Users/x/model" and sent["temperature"] == 0.2
    assert not {"adapters", "adapter_path", "draft_model"} & set(sent)
    out = r.json()
    assert out["model"] == "qwen3.5-4b" and out["system_fingerprint"] == "ris-local"
    assert out["choices"][0]["message"]["content"] == "Hi there"


@pytest.mark.parametrize("body,code", [
    (_chat(tools=[{"type": "function"}]), "unsupported_parameter"),
    (_chat(n=2), "unsupported_parameter"),
    (_chat(max_tokens=100000), "invalid_max_tokens"),
    (_chat(messages=[{"role": "user", "content": [{"type": "image_url", "image_url": {"url": "x"}}]}]),
     "unsupported_content"),
    (_chat(messages=[{"role": "tool", "content": "x"}]), "invalid_messages"),
    (_chat(messages=[{"role": "user", "content": "x" * 20000}], max_tokens=16), "context_length_exceeded"),
    (_chat(temperature=5), "invalid_parameter"),
])
def test_gateway_validates_requests(gw, body, code):
    client, h, fake, *_ = gw
    r = client.post("/v1/chat/completions", headers=h, json=body)
    assert r.status_code == 400 and r.json()["error"]["code"] == code
    assert fake.bodies == []


def test_gateway_streams_and_records_telemetry_without_content(gw):
    client, h, _, _, conn = gw
    with client.stream("POST", "/v1/chat/completions", headers=h, json=_chat(stream=True)) as r:
        assert r.status_code == 200
        lines = [ln for ln in r.iter_lines() if ln.startswith("data:")]
    assert lines[-1] == "data: [DONE]"
    events = [json.loads(ln[5:]) for ln in lines[:-1]]
    assert "".join(c["delta"].get("content", "") for e in events for c in e["choices"]) == "Hi there"
    assert all(e["model"] == "qwen3.5-4b" and "usage" not in e for e in events)        # usage not asked for
    with client.stream("POST", "/v1/chat/completions", headers=h,
                       json=_chat(stream=True, stream_options={"include_usage": True})) as r:
        events = [json.loads(ln[5:]) for ln in r.iter_lines() if ln.startswith("data:") and "[DONE]" not in ln]
    assert events[-1]["usage"]["completion_tokens"] == 3
    rows = conn.execute("SELECT * FROM llm_usage ORDER BY id").fetchall()
    assert [(r["status"], r["stream"], r["prompt_tokens"], r["completion_tokens"]) for r in rows] == \
        [("ok", True, 12, 3), ("ok", True, 12, 3)]
    cols = {d.name for d in conn.execute("SELECT * FROM llm_usage LIMIT 0").description}
    assert not cols & {"prompt", "messages", "content", "reply"}                         # no content stored


def test_gateway_quota_and_revocation(gw):
    from ris.llm.gateway import add_key, revoke_key

    client, h, _, _, conn = gw
    key_id, key = add_key(conn, "phone", daily_requests=1)
    hk = {"Authorization": f"Bearer {key}"}
    assert client.post("/v1/chat/completions", headers=hk, json=_chat()).status_code == 200
    r = client.post("/v1/chat/completions", headers=hk, json=_chat())
    assert r.status_code == 429 and r.json()["error"]["code"] == "quota_exceeded"
    assert revoke_key(conn, key_id)
    assert client.get("/v1/models", headers=hk).status_code == 401
    assert client.get("/v1/models", headers=h).status_code == 200                      # other keys unaffected


def test_gateway_answers_429_when_the_queue_is_full(gw):
    client, h, _, served, _ = gw
    sched = scheduler.for_engine(served["base_url"])
    running = sched.enqueue("ris")                                                     # the model is busy
    waiting = [sched.enqueue(f"other{i}") for i in range(sched.max_waiting)]
    try:
        r = client.post("/v1/chat/completions", headers=h, json=_chat())
        assert r.status_code == 429 and r.json()["error"]["code"] == "queue_full" and r.headers["retry-after"]
    finally:
        for t in [running, *waiting]:
            sched.release(t)
    assert client.post("/v1/chat/completions", headers=h, json=_chat()).status_code == 200


def test_gateway_runs_one_generation_at_a_time(gw):
    client, h, fake, *_ = gw
    fake.delay, results = 0.3, []

    def one():
        results.append(client.post("/v1/chat/completions", headers=h, json=_chat()).status_code)

    threads = [threading.Thread(target=one) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == [200, 200, 200] and len(fake.bodies) == 3
    assert fake.peak == 1                                                              # never two at once


# ------------------------------------------------------------------------------------------- scheduler
def test_scheduler_is_fair_bounded_and_reserves_a_place_for_ris():
    s = scheduler.Scheduler(slots=1, max_waiting=3, per_client=2)
    first = s.enqueue("a")
    assert first.granted
    a2, a3 = s.enqueue("a"), s.enqueue("a")
    with pytest.raises(scheduler.Busy):
        s.enqueue("a")                                                                 # per-client limit
    b1 = s.enqueue("b")
    with pytest.raises(scheduler.Busy):
        s.enqueue("c")                                                                 # queue full
    r1 = s.enqueue("ris")                                                              # reserved place
    order = []
    for _ in range(4):
        s.release(s.active[0])
        order.append(s.active[0].client)
    assert order == ["a", "b", "ris", "a"]                                             # round-robin, not FIFO
    assert a2.granted and b1.granted and r1.granted and not a3.done
    s.release(a3)
    s.release(a3)                                                                      # idempotent
    assert s.snapshot()["running"] == 0 and s.snapshot()["waiting"] == {}


def test_scheduler_withdraws_a_waiting_ticket():
    s = scheduler.Scheduler(slots=1)
    running, waiting = s.enqueue("a"), s.enqueue("b")
    assert not s.wait(waiting, 0.05)
    s.release(waiting)                                                                 # gave up while waiting
    assert waiting.cancelled and s.snapshot()["waiting"] == {}
    s.release(running)
    assert s.snapshot()["running"] == 0


def test_remote_readers_open_public_papers_and_not_private_ones(dsn, conn):
    """An existence check that selects no columns returns an empty row, which is falsy: every paper looked unknown
    on the remote listener. Public papers must open; papers only in another user's scope must not."""
    from ris.online.app import create_app

    with conn.transaction():
        cache.publish(conn, {"kind": "blog.v3", "paper_id": "arxiv:2401.00001", "revision": "v1"},
                      {"blocks": []}, scope="global", paper_id="arxiv:2401.00001", created_by="alice")
        conn.execute("INSERT INTO papers(paper_id, title, abstract) VALUES ('arxiv:2401.00002', 'Private', 'x')")
        cache.publish(conn, {"kind": "blog.v3", "paper_id": "arxiv:2401.00002", "revision": "v1"},
                      {"blocks": []}, scope="user:alice", paper_id="arxiv:2401.00002", created_by="alice")
    with TestClient(create_app(worker=False, dsn=dsn, remote=True)) as client:
        h = _token(client, "bob")
        r = client.get("/api/papers/arxiv:2401.00001", headers=h)
        assert r.status_code == 200 and r.json()["title"] == "Sparse Experts"
        assert client.get("/api/papers/arxiv:2401.00002", headers=h).status_code == 404
        ha = _token(client, "alice")
        assert client.get("/api/papers/arxiv:2401.00002", headers=ha).status_code == 200


def test_local_model_labels_name_the_model_not_its_folder():
    from ris.online.app import model_label, tidy_labels

    old = "local:/Users/someone/.cache/huggingface/hub/models--mlx-community--Qwen3.5-4B-4bit/snapshots/0e7ffd5c@0e7ffd5c629e"
    assert model_label(old) == "local:Qwen3.5-4B-4bit@0e7ffd5c629e"
    ext = "local:/Volumes/Expansion/RIS Studio/models/mlx-community/Qwen3.5-4B-4bit/0e7ffd5c629ef77@0e7ffd5c629e"
    assert model_label(ext) == "local:Qwen3.5-4B-4bit@0e7ffd5c629e"
    for same in ("local:qwen3.5-4b@0e7ffd5c629e", "gemini:gemini-3.8-flash", "plan-c-extractive"):
        assert model_label(same) == same
    out = tidy_labels({"blocks": [{"ris": [{"generator": old, "text": "/Users/x stays as text"}]}]})
    assert out["blocks"][0]["ris"][0] == {"generator": "local:Qwen3.5-4B-4bit@0e7ffd5c629e", "text": "/Users/x stays as text"}
