# Plan L qualification: qwen3.5-4b

Generated 2026-12-15T19:18:35.215629Z by `python -m ris.llm.qualify qwen3.5-4b`. Model mlx-community/Qwen3.5-4B-4bit @ 0e7ffd5c629ef7719d4cbc04069232580bfa9d9c, MLX 4-bit, mlx-lm. Quality measures are automatic proxies; no human-reviewed set exists yet.

| Check | Result |
|---|---|
| 1 engine ready on loopback | pass |
| 2 Plan L explanations for all three papers | pass |
| 3 second user: cache hits, no job, no inference | pass |
| 4 concurrent requests queue within the bound | pass |
| 5 Plan C selected on simulated Plan L unavailability | pass |

| Paper | Units (JSON valid) | Explained sections | Tokens in / out | TTFT s | Prefill tok/s | Decode tok/s | Peak GiB | Numbers removed | Lexical support L / C | Contribution coverage L / C |
|---|---|---|---|---|---|---|---|---|---|---|
| vision arxiv:2207.07039 | 12 (12) | 8 | 32822 / 4657 | 1.3 | 1646.7 | 52.45 | 4.36 | 0 | 0.48 / 0.97 | 1.0 / 1.0 |
| llm arxiv:2310.02743 | 12 (12) | 9 | 34309 / 8076 | 1.37 | 1676.4 | 51.8 | 4.46 | 0 | 0.57 / 0.97 | 1.0 / 1.0 |
| non_ai arxiv:2502.05465 | 12 (12) | 7 | 51288 / 5796 | 2.84 | 1705.85 | 51.0 | 4.64 | 0 | 0.62 / 1.0 | 1.0 / 1.0 |

Engine: {'ready_s': 1.0, 'start_s': 0.0, 'idle_footprint_bytes': 3721396224, 'port': 8090}
Reuse: {'requests': 12, 'cache_hits': 12, 'new_jobs': 0, 'new_inference_units': 0}
Concurrency: {'limit': 1, 'first_s': 1.37, 'second_s': 2.64, 'second_waited': True}
Fallback: {'plan': 'c', 'fallback': 'plan_l_unavailable', 'cache': 'hit'}
Registry: {'peak_memory_gib': 4.64, 'ttft_s_median': 1.37, 'decode_tok_s_median': 51.8, 'json_valid': '36/36', 'measured_utc': '2026-12-15T19:18:35.214383Z'}
