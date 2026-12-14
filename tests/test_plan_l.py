"""Plan L adapter (L03, L04): loopback only, health first, streamed telemetry, JSON validity. No real engine."""
from __future__ import annotations

import json

import httpx
import pytest

from ris.blog import post as P
from ris.llm.local import LocalOpenAI, LocalUnavailable

SCHEMA = P._obj({"answer": {"type": "STRING"}, "sources": P._arr({"type": "STRING"})}, ["answer", "sources"])


def fake(reply: str, *, healthy: bool = True):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "m"}]}) if healthy else httpx.Response(503)
        seen.append(json.loads(req.content))
        chunks = [{"choices": [{"delta": {"content": reply[i:i + 7]}}]} for i in range(0, len(reply), 7)]
        chunks.append({"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 40, "completion_tokens": 12}})
        body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        return httpx.Response(200, content=body.encode(), headers={"content-type": "text/event-stream"})

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_engines_stay_on_loopback():
    with pytest.raises(ValueError):
        LocalOpenAI("m", base_url="http://192.168.1.5:8090")


def test_streamed_generation_reports_telemetry_and_valid_json():
    client, seen = fake('{"answer": "a shortcut", "sources": ["2"]}')
    p = LocalOpenAI("m", client=client, extra_body={"chat_template_kwargs": {"enable_thinking": False}})
    g = p.generate("sys", "user", schema=SCHEMA, max_output_tokens=50)
    assert g.json_valid and g.finish_reason == "STOP" and json.loads(g.text)["answer"] == "a shortcut"
    assert (g.input_tokens, g.output_tokens) == (40, 12) and g.ttft_s is not None and g.seconds >= g.ttft_s
    body = seen[0]
    assert body["stream"] and body["stream_options"] == {"include_usage": True}
    assert body["chat_template_kwargs"] == {"enable_thinking": False} and "answer, sources" in body["messages"][0]["content"]
    assert p.paid is False                                  # no budget reservation for local inference


def test_invalid_json_is_flagged_not_accepted():
    client, _ = fake("Sure! Here is the answer: a shortcut.")
    g = LocalOpenAI("m", client=client).generate("sys", "user", schema=SCHEMA, max_output_tokens=50)
    assert g.json_valid is False and g.finish_reason == "INVALID_JSON"


def test_unhealthy_engine_is_refused_before_any_request():
    client, seen = fake("{}", healthy=False)
    with pytest.raises(LocalUnavailable):
        LocalOpenAI("m", client=client).generate("sys", "user", max_output_tokens=10)
    assert seen == []
