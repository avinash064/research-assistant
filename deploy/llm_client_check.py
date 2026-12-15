"""Check the RIS inference gateway from any device: models, one reply, one streamed reply, concurrent requests.

Needs only Python 3.9+ and httpx (pip install httpx). The key is read from a file, never from the command line:

    python llm_client_check.py https://<mac>.<tailnet>.ts.net:8443 ~/.ris-llm.key [--concurrent 6] [--key2 FILE]

Any OpenAI-compatible client works the same way: base URL <gateway>/v1, the key as the API key, model "qwen3.5-4b".
Prints JSON measurements (latency, time to first token, decode speed, queueing under concurrency).
"""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import httpx


def main() -> None:
    args = sys.argv[1:]
    base, key = args[0].rstrip("/"), Path(args[1]).expanduser().read_text().strip()
    n = int(args[args.index("--concurrent") + 1]) if "--concurrent" in args else 6
    key2 = Path(args[args.index("--key2") + 1]).expanduser().read_text().strip() if "--key2" in args else key
    h = {"Authorization": f"Bearer {key}"}
    out: dict = {"gateway": base}
    with httpx.Client(timeout=300) as c:
        out["health"] = c.get(f"{base}/health").json()
        out["unauthenticated_models_status"] = c.get(f"{base}/v1/models").status_code
        models = c.get(f"{base}/v1/models", headers=h).json()["data"]
        out["models"] = [m["id"] for m in models]
        model = models[0]["id"]
        body = {"model": model, "max_tokens": 120, "temperature": 0.2,
                "messages": [{"role": "user", "content": "Explain self-attention in three sentences."}]}
        t0 = time.monotonic()
        r = c.post(f"{base}/v1/chat/completions", headers=h, json=body).json()
        out["single"] = {"seconds": round(time.monotonic() - t0, 2), "usage": r["usage"],
                         "reply_start": r["choices"][0]["message"]["content"][:120]}
        t0, ttft, chunks, usage = time.monotonic(), None, 0, {}
        with c.stream("POST", f"{base}/v1/chat/completions", headers=h,
                      json={**body, "stream": True, "stream_options": {"include_usage": True}}) as s:
            for line in s.iter_lines():
                if not line.startswith("data:") or line.endswith("[DONE]"):
                    continue
                ev = json.loads(line[5:])
                usage = ev.get("usage") or usage
                if any((ch.get("delta") or {}).get("content") for ch in ev.get("choices", [])):
                    chunks += 1
                    ttft = ttft if ttft is not None else time.monotonic() - t0
        total = time.monotonic() - t0
        out["stream"] = {"ttft_s": round(ttft or 0, 3), "seconds": round(total, 2), "content_chunks": chunks,
                         "usage": usage, "decode_tok_s": round(usage.get("completion_tokens", 0)
                                                               / max(total - (ttft or 0), 1e-6), 1)}
    results = []

    def one(i: int) -> None:
        k = key if i % 2 == 0 else key2
        t = time.monotonic()
        with httpx.Client(timeout=300) as c:
            resp = c.post(f"{base}/v1/chat/completions", headers={"Authorization": f"Bearer {k}"},
                          json={**body, "max_tokens": 40})
        results.append({"i": i, "client": "key1" if k == key else "key2", "status": resp.status_code,
                        "seconds": round(time.monotonic() - t, 2)})

    threads = [threading.Thread(target=one, args=(i,)) for i in range(n)]
    t0 = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    out["concurrent"] = {"requests": n, "wall_s": round(time.monotonic() - t0, 2),
                         "results": sorted(results, key=lambda x: x["seconds"])}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
