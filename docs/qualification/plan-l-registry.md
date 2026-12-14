# Plan L model registry and routing (L05, L06)

Candidates come from their model cards; measured values appear only after a qualification run (`python -m ris.llm.qualify`). Routing uses the smallest qualified model of a task's tier or above, otherwise Plan C.

| Model | Family | Parameters | Quantization | Runtime | Weights GB | License | Status | Measured |
|---|---|---|---|---|---|---|---|---|
| qwen3.5-4b (`mlx-community/Qwen3.5-4B-4bit`) | Qwen3.5 | 4B | MLX 4-bit | mlx-lm | 3.0 | apache-2.0 | qualified-local | {"decode_tok_s_median": 51.8, "json_valid": "18/18", "measured_utc": "2026-12-14T19:43:36.247335Z", "peak_memory_gib": 4.64, "ttft_s_median": 1.38} |
| qwen3.5-9b (`mlx-community/Qwen3.5-9B-4bit`) | Qwen3.5 | 9B | MLX 4-bit | mlx-lm | 6.0 | apache-2.0 | candidate | – |
| qwen3-14b (`mlx-community/Qwen3-14B-4bit`) | Qwen3 | 14B | MLX 4-bit | mlx-lm | 8.3 | apache-2.0 | candidate | – |
| gemma3-12b (`mlx-community/gemma-3-12b-it-4bit`) | Gemma 3 | 12B | MLX 4-bit | mlx-lm | 8.0 | gemma | candidate | – |
| qwen3.6-35b-a3b-q2 (`unsloth/Qwen3.6-35B-A3B-GGUF:UD-Q2_K_XL`) | Qwen3.6 (MoE, 3B active) | 35B (3B active) | GGUF UD-Q2_K_XL | splash | 14.0 | apache-2.0 | candidate | – |

| Task | Route |
|---|---|
| metadata | {"task": "metadata", "plan": "l", "model": "qwen3.5-4b", "tier": "small"} |
| entities | {"task": "entities", "plan": "l", "model": "qwen3.5-4b", "tier": "small"} |
| summary.s1 | {"task": "summary.s1", "plan": "l", "model": "qwen3.5-4b", "tier": "small"} |
| summary.s2 | {"task": "summary.s2", "plan": "c", "reason": "no qualified local model at the medium tier or above"} |
| summary.s3 | {"task": "summary.s3", "plan": "c", "reason": "no qualified local model at the medium tier or above"} |
| blog.v3 | {"task": "blog.v3", "plan": "c", "reason": "no qualified local model at the medium tier or above"} |
| math | {"task": "math", "plan": "c", "reason": "no qualified local model at the large tier or above"} |
| synthesis | {"task": "synthesis", "plan": "c", "reason": "no qualified local model at the large tier or above"} |
| figures | {"task": "figures", "plan": "c", "reason": "no multimodal local model is qualified"} |
