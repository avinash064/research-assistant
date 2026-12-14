# ADR-0008: Plan L, local scientific LLM inference

- **Status:** Accepted as directed by the owner's Plan L specification (14 December 2026), for the first model only.
  Larger models and the alternative family are proposed until each passes its own resource and quality qualification.
- **Extends:** the provider plans of P5 (Plan A Gemini, Plan B approved hosted provider, Plan C deterministic).

## Context

Plan A (Gemini) runs on a free-tier key: 20 generation requests a day per model, used up on 14 December
(F-1eafd4d1), and decisions about billing are the owner's (D2). Plan B has no approved provider, and NVIDIA
completions stay restricted. Plan C needs no model but only quotes. The Mac mini (Apple M6, 32 GB unified memory,
Metal 4, macOS 27, 40 GB free disk; `docs/qualification/plan-l-hardware.md`) can run quantized models locally.

## Decision

1. **Plan L is a provider, not a pipeline.** A local model fills the same explanation units as Plan A, from the same
   canonical representation, selected sections (P2.18), number checks and per-unit exact cache. Its artifacts carry
   provider `local-llm` and an identity of model key, pinned upstream revision, quantization, runtime and runtime
   version, and prompt version, so they never mix with Plan A or Plan C artifacts.
2. **Engines are separate processes on loopback**, never inside the shared research environment: MLX-LM in its own
   environment (`var/engines/mlx-lm`), Splash as its Homebrew binary. One OpenAI-compatible adapter
   (`ris.llm.local`) talks to MLX-LM, Splash, Ollama and llama.cpp. vLLM stays a possible future GPU-server backend.
3. **Engine choice by measured compatibility.** Splash 1.8.1 serves seven large families only (Qwen3.8-27B,
   Qwen3.6-35B-A3B, Qwen3.5-122B-A10B, Qwen3.8-Flash-Next, Qwen4-35B-A3B, Flint, Inkling-2-Mini); its own
   `model-check` refuses Qwen3.5-4B. The smallest Splash model suited to this Mac is a 14 GB download. MLX-LM serves
   the small and medium candidates (Qwen3.5-4B and -9B, Qwen3-14B, Gemma 3 12B). Ollama and llama.cpp are not
   installed: nothing yet requires them.
4. **Start with one model.** Qwen3.5-4B (MLX 4-bit, revision 0e7ffd5c, Apache-2.0, 2.9 GB) is qualified first; the
   registry (`ris.llm.engine`) records candidates and adds measured values only from qualification runs.
5. **Resources.** One model loaded at a time; the adapter allows one request at a time per engine (others queue), so
   PostgreSQL, parsing and the web app stay responsive; `stop` releases the model's memory. Remote workers come later,
   authenticated; no cross-machine sharding.
6. **Fallback.** With no ready engine, a Plan L request is answered by Plan C and says so (`fallback:
   plan_l_unavailable`). Local inference costs nothing per token and needs no role.

## Consequences

- A local 4B model is far weaker than a hosted frontier model; its explanations are labelled as a model's, numbers
  are checked, and quality is measured with the same automatic proxies until the human-reviewed set exists.
- Model weights live in the Hugging Face cache on the internal disk (the Expansion volume is not mounted); each larger
  model needs a disk decision first.

## Open decisions (owner)

- Disk and download for a Splash-compatible larger model (14–16 GB) and for the medium candidates (6–8 GB each).
- Whether Plan L may run for every user or only on request, once larger models raise memory use.
