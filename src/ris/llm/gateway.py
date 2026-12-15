"""OpenAI-compatible gateway to the local model on this Mac (TS04, TS05).

Authorized devices on the tailnet reach it through Tailscale Serve (https://<mac>.<tailnet>.ts.net:8443); it listens
on loopback only, like the engine behind it. Endpoints: ``GET /health``, ``GET /v1/models``,
``POST /v1/chat/completions`` (streamed or not).

What a remote request can and cannot do:

* **Bearer API keys** (``ris-…``). Only a SHA-256 of each key is stored (migration 0007); a key is shown once, when
  it is created, and can be revoked. Each key has a daily request and token quota.
* **Allowlisted models only.** A request names a model by its short name (``qwen3.5-4b``); the gateway always sets
  the engine's own model itself. Nothing a client sends can load a model, an adapter or a file path: only the fields
  listed in ``FIELDS`` are forwarded, and nothing in the engine's reply that names local paths is passed back.
* **Validated and bounded.** Text messages only; at most ``MAX_MESSAGES`` messages and ``MAX_CHARS`` characters;
  ``max_tokens`` capped; prompt and output must fit the model's context.
* **Scheduled.** Every request waits its turn in the engine's queue, shared with RIS's own analyses (round-robin
  between clients, one generation at a time by default). A full queue answers 429 at once; a request that waits
  longer than ``QUEUE_TIMEOUT_S`` answers 503. A client that disconnects leaves the queue, or stops its generation.
* **Telemetry, not content.** One row per request in ``llm_usage``: key, model, tokens, queue time, time to first
  token, total time, outcome. Prompts and replies are never stored, so private prompts never become shared
  scientific knowledge, and a reply from the gateway is never scientific evidence.

Keys:  python -m ris.llm.gateway add-key <client-name> [--owner USER] [--daily-requests N] [--daily-tokens N]
       python -m ris.llm.gateway list-keys | revoke-key K-xxxxxxxx | usage
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time

import anyio
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from ris.llm import engine, scheduler
from ris.scimem import db

FIELDS = ("temperature", "top_p", "stop", "seed")       # forwarded as given (validated); everything else is dropped
REFUSED = ("tools", "functions", "tool_choice")        # not supported: refused rather than silently ignored
MAX_MESSAGES, MAX_CHARS, MAX_BODY = 64, 120_000, 1_000_000
KEY = re.compile(r"^ris-[A-Za-z0-9_-]{40,60}$")


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def allowed_models() -> set[str]:
    return {m.strip() for m in os.environ.get("RIS_GATEWAY_MODELS", engine.DEFAULT_MODEL).split(",") if m.strip()}


def sha(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class GatewayError(Exception):
    def __init__(self, status: int, message: str, code: str, headers: dict | None = None):
        super().__init__(message)
        self.status, self.message, self.code, self.headers = status, message, code, headers or {}


def _error(status: int, message: str, code: str, headers: dict | None = None) -> JSONResponse:
    kind = {400: "invalid_request_error", 401: "authentication_error", 404: "not_found_error",
            429: "rate_limit_error"}.get(status, "server_error")
    return JSONResponse({"error": {"message": message, "type": kind, "code": code}}, status_code=status,
                        headers=headers)


# ---------------------------------------------------------------------------------------------- keys (CLI and API)
def add_key(conn, client_name: str, *, owner: str | None = None, daily_requests: int = 500,
            daily_tokens: int = 500_000) -> tuple[str, str]:
    """Create a key. Returns (key_id, key); the key is not stored and cannot be shown again."""
    if not re.fullmatch(r"[\w .@-]{1,64}", client_name):
        raise ValueError("client name: 1-64 letters, digits, spaces or . @ - _")
    key = "ris-" + secrets.token_urlsafe(36)
    key_id = "K-" + secrets.token_hex(4)
    with conn.transaction():
        conn.execute("INSERT INTO llm_api_keys(key_id, key_sha256, client_name, owner_user, daily_requests, "
                     "daily_tokens) VALUES (%s,%s,%s,%s,%s,%s)",
                     (key_id, sha(key), client_name, owner, daily_requests, daily_tokens))
    return key_id, key


def revoke_key(conn, key_id: str) -> bool:
    with conn.transaction():
        return conn.execute("UPDATE llm_api_keys SET revoked_utc=now() WHERE key_id=%s AND revoked_utc IS NULL",
                            (key_id,)).rowcount == 1


def _key_row(conn, key: str) -> dict | None:
    if not KEY.match(key):
        return None
    return conn.execute("SELECT * FROM llm_api_keys WHERE key_sha256=%s AND revoked_utc IS NULL",
                        (sha(key),)).fetchone()


def _used_today(conn, key_id: str) -> dict:
    return conn.execute("""SELECT count(*) AS requests,
                                  coalesce(sum(coalesce(prompt_tokens,0) + coalesce(completion_tokens,0)),0) AS tokens
                           FROM llm_usage WHERE key_id=%s AND started_utc >= date_trunc('day', now() AT TIME ZONE 'UTC')
                                                                             AT TIME ZONE 'UTC'""",
                        (key_id,)).fetchone()


def _record(conn, key_id: str, model: str, stream: bool, status: str, usage: dict, queue_s: float,
            ttft_s: float | None, total_s: float) -> None:
    with conn.transaction():
        conn.execute("INSERT INTO llm_usage(key_id, model, stream, status, prompt_tokens, completion_tokens, "
                     "queue_ms, ttft_ms, total_ms) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                     (key_id, model, stream, status, usage.get("prompt_tokens"), usage.get("completion_tokens"),
                      round(queue_s * 1000), None if ttft_s is None else round(ttft_s * 1000), round(total_s * 1000)))


# ---------------------------------------------------------------------------------------------- validation
def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # OpenAI content parts: text only (no images: the served model is text-only)
        out = []
        for part in content:
            if not isinstance(part, dict) or part.get("type") != "text" or not isinstance(part.get("text"), str):
                raise GatewayError(400, "only text content parts are supported", "unsupported_content")
            out.append(part["text"])
        return "".join(out)
    raise GatewayError(400, "message content must be a string or a list of text parts", "invalid_content")


def validate(body: dict, *, max_tokens_cap: int, context_tokens: int) -> dict:
    """The request's checked fields: messages, max_tokens, stream, include_usage and FIELDS. Raises GatewayError."""
    if not isinstance(body, dict):
        raise GatewayError(400, "the body must be a JSON object", "invalid_body")
    for k in REFUSED:
        if body.get(k):
            raise GatewayError(400, f"'{k}' is not supported by this gateway", "unsupported_parameter")
    if body.get("n", 1) != 1:
        raise GatewayError(400, "n must be 1", "unsupported_parameter")
    msgs = body.get("messages")
    if not isinstance(msgs, list) or not 1 <= len(msgs) <= MAX_MESSAGES:
        raise GatewayError(400, f"messages must be a list of 1-{MAX_MESSAGES} messages", "invalid_messages")
    clean, chars = [], 0
    for m in msgs:
        if not isinstance(m, dict) or m.get("role") not in ("system", "user", "assistant"):
            raise GatewayError(400, "each message needs a role of system, user or assistant", "invalid_messages")
        text = _text(m.get("content"))
        chars += len(text)
        clean.append({"role": m["role"], "content": text})
    if chars > MAX_CHARS:
        raise GatewayError(400, f"messages exceed {MAX_CHARS} characters", "context_length_exceeded")
    mt = body.get("max_completion_tokens", body.get("max_tokens", min(1024, max_tokens_cap)))
    if not isinstance(mt, int) or isinstance(mt, bool) or not 1 <= mt <= max_tokens_cap:
        raise GatewayError(400, f"max_tokens must be an integer from 1 to {max_tokens_cap}", "invalid_max_tokens")
    prompt_est = chars // 4 + 8 * len(clean)
    if prompt_est + mt > context_tokens:
        raise GatewayError(400, f"about {prompt_est} prompt tokens + {mt} output tokens exceed the model context "
                                f"of {context_tokens}", "context_length_exceeded")
    out = {"messages": clean, "max_tokens": mt, "stream": bool(body.get("stream", False)),
           "include_usage": bool((body.get("stream_options") or {}).get("include_usage"))}
    for k in FIELDS:
        if k not in body or body[k] is None:
            continue
        v = body[k]
        if k in ("temperature", "top_p") and (not isinstance(v, (int, float)) or isinstance(v, bool)
                                              or not 0 <= v <= (2 if k == "temperature" else 1)):
            raise GatewayError(400, f"{k} is out of range", "invalid_parameter")
        if k == "stop" and not (isinstance(v, str) or (isinstance(v, list) and len(v) <= 4
                                                       and all(isinstance(x, str) for x in v))):
            raise GatewayError(400, "stop must be a string or up to 4 strings", "invalid_parameter")
        if k == "seed" and (not isinstance(v, int) or isinstance(v, bool)):
            raise GatewayError(400, "seed must be an integer", "invalid_parameter")
        out[k] = v
    return out


# ---------------------------------------------------------------------------------------------- app
def create_gateway(*, dsn: str | None = None, served=None, transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    """``served`` returns the running engine as {alias, upstream_model, base_url, context_tokens, quantization,
    extra_body}, or None; by default it is read from ris.llm.engine (tests pass their own)."""
    cap = _env_int("RIS_GATEWAY_MAX_TOKENS", 2048)
    queue_timeout = float(os.environ.get("RIS_GATEWAY_QUEUE_TIMEOUT_S", "120"))
    upstream_timeout = float(os.environ.get("RIS_GATEWAY_UPSTREAM_TIMEOUT_S", "600"))
    local = threading.local()

    def conn():
        c = getattr(local, "conn", None)
        if c is None or c.closed:
            c = local.conn = db.connect(dsn, autocommit=True)
        return c

    def engine_served() -> dict | None:
        st = engine.running()
        if not st:
            return None
        spec = engine.spec_of(st)
        return {"alias": st["model_key"], "upstream_model": st.get("served_model") or st["model_path"],
                "base_url": f"http://127.0.0.1:{st['port']}", "context_tokens": 32768,
                "quantization": spec.get("quantization"), "runtime": spec.get("runtime"),
                "extra_body": {"chat_template_kwargs": {"enable_thinking": False}}
                if spec.get("runtime") == "mlx-lm" else {}}

    served = served or engine_served
    app = FastAPI(title="RIS local inference gateway", docs_url=None, redoc_url=None, openapi_url=None)
    client = httpx.AsyncClient(timeout=httpx.Timeout(upstream_timeout, connect=5.0), transport=transport)

    @app.middleware("http")
    async def headers(request: Request, call_next):
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            return _error(413, "request too large", "request_too_large")
        resp = await call_next(request)
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    async def authorize(request: Request) -> dict:
        header = request.headers.get("authorization", "")
        key = header[7:].strip() if header.lower().startswith("bearer ") else ""
        row = await run_in_threadpool(_key_row, conn(), key) if key else None
        if row is None:
            raise GatewayError(401, "a valid API key is required (Authorization: Bearer ris-…)", "invalid_api_key")
        return row

    def available(model: str | None) -> dict:
        s = served()
        if s is None or s["alias"] not in allowed_models():
            raise GatewayError(503, "no allowlisted model is running on the Mac", "model_unavailable",
                               {"Retry-After": "30"})
        if model is not None and model != s["alias"]:
            raise GatewayError(404, f"model '{model}' is not available here; GET /v1/models lists what is",
                               "model_not_found")
        return s

    @app.exception_handler(GatewayError)
    async def gateway_error(_request, exc: GatewayError):
        return _error(exc.status, exc.message, exc.code, exc.headers)

    @app.get("/health")
    async def health(request: Request):
        s = served()
        ok = False
        if s is not None:
            try:
                ok = (await client.get(f"{s['base_url']}/v1/models", timeout=3.0)).status_code == 200
            except httpx.HTTPError:
                ok = False
        out = {"status": "ok" if ok and s["alias"] in allowed_models() else "unavailable"}
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer ") and await run_in_threadpool(_key_row, conn(), header[7:].strip()):
            out["queue"] = scheduler.for_engine(s["base_url"]).snapshot() if s else None
            out["model"] = s["alias"] if s else None
        return out

    @app.get("/v1/models")
    async def models(request: Request):
        await authorize(request)
        s = served()
        data = []
        if s is not None and s["alias"] in allowed_models():
            data.append({"id": s["alias"], "object": "model", "created": 0, "owned_by": "ris-local",
                         "context_length": s["context_tokens"], "quantization": s["quantization"],
                         "runtime": s["runtime"]})
        return {"object": "list", "data": data}

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        row = await authorize(request)
        try:
            body = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise GatewayError(400, "the body must be JSON", "invalid_body") from None
        s = available(body.get("model") if isinstance(body, dict) else None)
        req = validate(body, max_tokens_cap=cap, context_tokens=s["context_tokens"])
        used = await run_in_threadpool(_used_today, conn(), row["key_id"])
        if used["requests"] >= row["daily_requests"] or used["tokens"] >= row["daily_tokens"]:
            raise GatewayError(429, f"daily quota reached ({used['requests']} requests, {used['tokens']} tokens "
                                    "today)", "quota_exceeded", {"Retry-After": "3600"})
        sched = scheduler.for_engine(s["base_url"])
        try:
            ticket = await run_in_threadpool(sched.enqueue, f"key:{row['key_id']}")
        except scheduler.Busy as exc:
            raise GatewayError(429, str(exc), "queue_full", {"Retry-After": "10"}) from None
        t0 = time.monotonic()
        try:  # wait for a slot; leave the line if the client goes away or the wait is too long
            while not await run_in_threadpool(sched.wait, ticket, 0.5):
                if await request.is_disconnected():
                    sched.release(ticket)
                    return JSONResponse({"error": {"message": "client disconnected", "code": "cancelled"}},
                                        status_code=499)
                if time.monotonic() - t0 > queue_timeout:
                    sched.release(ticket)
                    raise GatewayError(503, f"waited {queue_timeout:.0f} s for the local model; retry later",
                                       "queue_timeout", {"Retry-After": "30"})
        except BaseException:
            sched.release(ticket)
            raise
        # A request can have consumed the key's remaining allowance while this ticket waited.
        try:
            used = await run_in_threadpool(_used_today, conn(), row["key_id"])
            if used["requests"] >= row["daily_requests"] or used["tokens"] >= row["daily_tokens"]:
                raise GatewayError(429, "daily quota reached", "quota_exceeded", {"Retry-After": "3600"})
        except BaseException:
            sched.release(ticket)
            raise
        upstream = {"model": s["upstream_model"], "messages": req["messages"], "max_tokens": req["max_tokens"],
                    "stream": req["stream"], **{k: req[k] for k in FIELDS if k in req}, **s["extra_body"]}
        if req["stream"]:
            upstream["stream_options"] = {"include_usage": True}
        alias, key_id = s["alias"], row["key_id"]

        def rewrite(obj: dict) -> dict:  # the engine's model id and fingerprint name local paths and the OS
            obj["model"], obj["system_fingerprint"] = alias, "ris-local"
            return obj

        def finish(status: str, usage: dict, ttft: float | None) -> None:
            sched.release(ticket)
            try:
                _record(conn(), key_id, alias, req["stream"], status, usage, ticket.waited_s, ttft,
                        time.monotonic() - (ticket.started or t0))
            except Exception:  # noqa: BLE001 - telemetry must not turn a served reply into an error
                pass

        if not req["stream"]:
            try:
                r = await client.post(f"{s['base_url']}/v1/chat/completions", json=upstream)
            except httpx.TimeoutException:
                await run_in_threadpool(finish, "timeout", {}, None)
                raise GatewayError(504, "the local model took too long", "upstream_timeout") from None
            except httpx.HTTPError:
                await run_in_threadpool(finish, "upstream_error", {}, None)
                raise GatewayError(502, "the local model is unavailable", "upstream_error") from None
            if r.status_code != 200:
                await run_in_threadpool(finish, "upstream_error", {}, None)
                raise GatewayError(502, f"the local model answered HTTP {r.status_code}", "upstream_error")
            out = rewrite(r.json())
            await run_in_threadpool(finish, "ok", out.get("usage") or {}, None)
            return out

        state = {"status": "cancelled", "usage": {}, "ttft": None, "done": False}

        async def events():
            try:
                async with client.stream("POST", f"{s['base_url']}/v1/chat/completions", json=upstream) as r:
                    if r.status_code != 200:
                        state["status"] = "upstream_error"
                        err = {"error": {"message": f"the local model answered HTTP {r.status_code}",
                                         "code": "upstream_error"}}
                        yield f"data: {json.dumps(err)}\n\n"
                        return
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            state["status"] = "ok"
                            yield "data: [DONE]\n\n"
                            break
                        ev = rewrite(json.loads(data))
                        if ev.get("usage"):
                            state["usage"] = ev["usage"]
                        if state["ttft"] is None and any((c.get("delta") or {}).get("content")
                                                         for c in ev.get("choices", [])):
                            state["ttft"] = time.monotonic() - (ticket.started or t0)
                        if not ev.get("choices") and not req["include_usage"]:
                            continue  # the usage-only chunk, which this client did not ask for
                        if not req["include_usage"]:
                            ev.pop("usage", None)
                        yield f"data: {json.dumps(ev)}\n\n"
            except httpx.TimeoutException:
                state["status"] = "timeout"
            except httpx.HTTPError:
                state["status"] = "upstream_error"
            finally:
                if not state["done"]:
                    state["done"] = True
                    # A client disconnect cancels Starlette's stream task. Free capacity before any await.
                    sched.release(ticket)
                    with anyio.CancelScope(shield=True):
                        await run_in_threadpool(finish, state["status"], state["usage"], state["ttft"])

        def fallback():  # the response never started streaming: free the slot anyway (release is idempotent)
            if not state["done"]:
                state["done"] = True
                finish(state["status"], state["usage"], state["ttft"])

        return StreamingResponse(events(), media_type="text/event-stream", background=BackgroundTask(fallback),
                                 headers={"X-Accel-Buffering": "no"})

    return app


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else ""

    def opt(name: str, default=None, cast=str):
        return cast(argv[argv.index(name) + 1]) if name in argv else default

    c = db.connect(autocommit=True)
    db.migrate(db.connect())
    if cmd == "add-key" and len(argv) > 1:
        key_id, key = add_key(c, argv[1], owner=opt("--owner"), daily_requests=opt("--daily-requests", 500, int),
                              daily_tokens=opt("--daily-tokens", 500_000, int))
        save = opt("--save")
        if save:  # written for the user, readable only by them; never printed in that case
            fd = os.open(save, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(key + "\n")
            print(f"{key_id} created for {argv[1]}; key saved to {save} (shown nowhere else)")
        else:
            print(f"{key_id} created for {argv[1]}. Key (shown once, store it now):\n{key}")
    elif cmd == "list-keys":
        for r in c.execute("SELECT key_id, client_name, owner_user, daily_requests, daily_tokens, created_utc, "
                           "revoked_utc FROM llm_api_keys ORDER BY created_utc"):
            print(r["key_id"], r["client_name"], r["owner_user"] or "-", r["daily_requests"], r["daily_tokens"],
                  str(r["created_utc"])[:19], "revoked" if r["revoked_utc"] else "active")
    elif cmd == "revoke-key" and len(argv) > 1:
        print("revoked" if revoke_key(c, argv[1]) else "no active key with that id")
    elif cmd == "usage":
        for r in c.execute("""SELECT key_id, count(*) n, sum(prompt_tokens) p, sum(completion_tokens) o,
                                     percentile_disc(0.5) WITHIN GROUP (ORDER BY total_ms) med_ms
                              FROM llm_usage WHERE started_utc > now() - interval '1 day' GROUP BY key_id"""):
            print(r["key_id"], "requests", r["n"], "prompt", r["p"], "completion", r["o"], "median ms", r["med_ms"])
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
