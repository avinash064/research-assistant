"""Plan L: a local inference engine behind an OpenAI-compatible API (MLX-LM, Splash, Ollama, llama.cpp).

The adapter has the provider interface Plan A uses (``name``, ``model``, ``count_tokens``, ``generate``), so the same
explanation units, context selection, number checks and caching run on a local model. Engines run as separate
processes on loopback, never inside the shared research environment.

* Discovery and health: ``GET /v1/models``. A request is never sent to an engine that is not ready.
* Structured output: the schema's field list goes in the prompt; the reply is parsed as JSON and its required fields
  checked. ``json_valid`` records the outcome; an invalid reply is a failed unit, never a cached one.
* Streaming: tokens arrive as server-sent events, which gives time to first token and decode throughput. Closing the
  stream cancels the request.
* Bounded concurrency: every call waits its turn in the engine's shared queue (``ris.llm.scheduler``; by default one
  generation at a time), together with the inference gateway's clients, so PostgreSQL, parsing and the web app stay
  responsive while a model runs.
* Telemetry: prompt and completion tokens from the engine's usage report, time to first token, prefill and decode
  throughput, end-to-end latency, and the engine process's peak memory footprint sampled during the call.
* Local inference costs nothing per token: no budget reservation is made (``paid = False``).
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from dataclasses import dataclass, field

import httpx

class LocalUnavailable(RuntimeError):
    pass


@dataclass
class LocalGeneration:
    text: str
    model_version: str | None
    input_tokens: int
    output_tokens: int
    finish_reason: str | None
    ttft_s: float | None = None
    seconds: float = 0.0
    prefill_tok_s: float | None = None
    decode_tok_s: float | None = None
    peak_memory_bytes: int | None = None
    json_valid: bool | None = None
    telemetry: dict = field(default_factory=dict)


def _footprint(pid: int | None) -> int | None:
    """Physical footprint of the engine process (includes Metal allocations on Apple silicon)."""
    if not pid:
        return None
    out = subprocess.run(["footprint", "-p", str(pid)], capture_output=True, text=True).stdout
    m = re.search(r"phys_footprint:\s*([\d.]+)\s*(KB|MB|GB)", out) or re.search(r"Footprint:\s*([\d.]+)\s*(KB|MB|GB)", out)
    if m:
        return int(float(m.group(1)) * {"KB": 2**10, "MB": 2**20, "GB": 2**30}[m.group(2)])
    rss = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return int(rss) * 1024 if rss.isdigit() else None


class LocalOpenAI:
    name = "local"
    paid = False

    def __init__(self, model: str, *, base_url: str = "http://127.0.0.1:8090", runtime: str = "mlx-lm",
                 revision: str | None = None, quantization: str | None = None, runtime_version: str | None = None,
                 context_tokens: int = 32768, pid: int | None = None, timeout: float = 900.0, concurrency: int = 1,
                 extra_body: dict | None = None, client: httpx.Client | None = None):
        if not base_url.startswith(("http://127.0.0.1", "http://localhost", "http://[::1]")):
            raise ValueError("Plan L engines stay on loopback unless a remote worker is authenticated (later stage)")
        self.model, self.base_url, self.runtime = model, base_url.rstrip("/"), runtime
        self.revision, self.quantization, self.runtime_version = revision, quantization, runtime_version
        self.context_tokens, self.pid, self.timeout = context_tokens, pid, timeout
        self.extra_body = extra_body or {}
        from ris.llm import scheduler

        self.scheduler = scheduler.for_engine(self.base_url)  # shared with the inference gateway (TS05)
        self.http = client or httpx.Client(timeout=httpx.Timeout(timeout, connect=5.0))

    # -------------------------------------------------------------- discovery and health
    def models(self) -> list[str]:
        r = self.http.get(f"{self.base_url}/v1/models", timeout=5.0)
        r.raise_for_status()
        return [m["id"] for m in r.json().get("data", [])]

    def healthy(self) -> bool:
        try:
            return bool(self.models())
        except (httpx.HTTPError, ValueError, KeyError):
            return False

    def identity(self) -> dict:
        return {"provider": "local", "runtime": self.runtime, "runtime_version": self.runtime_version,
                "model": self.model, "revision": self.revision, "quantization": self.quantization}

    def count_tokens(self, system: str, user: str) -> int:
        """An estimate before the call (characters / 4); the engine's usage report gives the real count after."""
        return max(1, round((len(system) + len(user)) / 4))

    # -------------------------------------------------------------- generation
    def generate(self, system: str, user: str, *, schema: dict | None = None, max_output_tokens: int,
                 temperature: float = 0.3, thinking_budget: int | None = None) -> LocalGeneration:
        if not self.healthy():
            raise LocalUnavailable(f"no local engine ready at {self.base_url}")
        if self.count_tokens(system, user) + max_output_tokens > self.context_tokens:
            raise LocalUnavailable(f"prompt and output exceed the model context of {self.context_tokens} tokens")
        fields = list((schema or {}).get("properties", {}))
        if schema:
            system = (system + "\n\nReply with one JSON object only, no prose and no code fence, with exactly these "
                      f"keys: {', '.join(fields)}. Lists are JSON arrays.")
        body = {"model": self.model, "stream": True, "max_tokens": max_output_tokens, "temperature": temperature,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "stream_options": {"include_usage": True}, **self.extra_body}
        with self.scheduler.slot("ris"):
            t0 = time.monotonic()
            ttft, parts, usage, finish, peak = None, [], {}, None, _footprint(self.pid)
            with self.http.stream("POST", f"{self.base_url}/v1/chat/completions", json=body) as r:
                if r.status_code != 200:
                    raise LocalUnavailable(f"HTTP {r.status_code}: {r.read()[:300]!r}")
                for line in r.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    ev = json.loads(data)
                    usage = ev.get("usage") or usage
                    for ch in ev.get("choices", []):
                        delta = (ch.get("delta") or {}).get("content") or ""
                        if delta and ttft is None:
                            ttft = time.monotonic() - t0
                        parts.append(delta)
                        finish = ch.get("finish_reason") or finish
                    if len(parts) % 32 == 0:
                        peak = max(peak or 0, _footprint(self.pid) or 0) or peak
            seconds = time.monotonic() - t0
            peak = max(peak or 0, _footprint(self.pid) or 0) or None
        text = "".join(parts)
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()  # a model's visible reasoning, if any
        n_in, n_out = int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0)
        valid = None
        if schema:
            try:
                obj = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip()))
                valid = isinstance(obj, dict) and all(k in obj for k in (schema.get("required") or fields))
                text = json.dumps(obj)
            except ValueError:
                valid = False
        decode_s = seconds - (ttft or 0)
        return LocalGeneration(
            text=text, model_version=f"{self.model}@{(self.revision or '')[:12]}", input_tokens=n_in, output_tokens=n_out,
            finish_reason={"stop": "STOP", "length": "MAX_TOKENS"}.get(finish or "", finish) if valid is not False
            else "INVALID_JSON", ttft_s=round(ttft, 3) if ttft else None, seconds=round(seconds, 2),
            prefill_tok_s=round(n_in / ttft, 1) if ttft and n_in else None,
            decode_tok_s=round(n_out / decode_s, 1) if decode_s > 0 and n_out else None,
            peak_memory_bytes=peak, json_valid=valid)
