# Plan L qualification: qwen3.5-4b

Generated 2026-12-14T19:45:23.868797Z by `python -m ris.llm.qualify qwen3.5-4b`. Model mlx-community/Qwen3.5-4B-4bit @ 0e7ffd5c629ef7719d4cbc04069232580bfa9d9c, MLX 4-bit, mlx-lm. Quality measures are automatic proxies; no human-reviewed set exists yet.

| Check | Result |
|---|---|
| 1 engine ready on loopback | pass |
| 2 Plan L explanations for all three papers | pass |
| 3 second user: cache hits, no job, no inference | pass |
| 4 concurrent requests queue within the bound | pass |
| 5 Plan C answers when the engine is down | pass |

| Paper | Units (JSON valid) | Explained sections | Tokens in / out | TTFT s | Prefill tok/s | Decode tok/s | Peak GiB | Numbers removed | Lexical support L / C | Contribution coverage L / C |
|---|---|---|---|---|---|---|---|---|---|---|
| vision arxiv:2207.07039 | 6 (6) | 8 | 16370 / 2455 | 1.3 | 1643.2 | 52.25 | 4.34 | 0 | 0.46 / 0.97 | 1.0 / 1.0 |
| llm arxiv:2310.02743 | 6 (6) | 9 | 17082 / 3824 | 1.38 | 1684.85 | 51.8 | 4.36 | 0 | 0.62 / 0.97 | 1.0 / 1.0 |
| non_ai arxiv:2502.05465 | 6 (6) | 8 | 25483 / 2686 | 2.79 | 1737.55 | 51.1 | 4.64 | 0 | 0.49 / 1.0 | 0.0 / 1.0 |

Engine: {'ready_s': 1.1, 'start_s': 1.4, 'idle_footprint_bytes': 2869952512, 'port': 8090}
Reuse: {'requests': 12, 'cache_hits': 12, 'new_jobs': 0, 'new_inference_units': 0}
Concurrency: {'limit': 1, 'first_s': 1.27, 'second_s': 2.43, 'second_waited': True}
Fallback: {'plan': 'c', 'fallback': 'plan_l_unavailable', 'cache': 'hit'}
Registry: {'peak_memory_gib': 4.64, 'ttft_s_median': 1.38, 'decode_tok_s_median': 51.8, 'json_valid': '18/18', 'measured_utc': '2026-12-14T19:45:23.868217Z'}
