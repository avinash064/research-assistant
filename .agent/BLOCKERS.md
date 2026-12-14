<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Blockers

## P5.02L — Structured Gemini, Nemotron and local evidence fallback

- Profiles: A, B, C
- Reason: NVIDIA account not confirmed free-only. Do not send completion requests until free inference is established. Broader scientific reasoning also remains unqualified.

## P5.21 — PB08 Provider-independent explanation: Plan C baseline, Plan A Gemini on the same representation, Plan B

- Profiles: A, B, C
- Reason: Gemini free tier: 20 generation requests per day per model, used up on gemini-3.8-flash and gemini-3.7-flash (HTTP 429, resets ~08:00 UTC); gemini-3.6-flash overloaded. Owner decision D2 (billing/Vertex) or wait for the reset, then run python -m ris.online.blog_acceptance and python -m ris.online.evaluate. Plan B needs an approved provider; NVIDIA stays restricted.

