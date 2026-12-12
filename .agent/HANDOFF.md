<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-12 22:35 UTC. Phase **P0**, profile **Plan C**, verified 16.7% / implemented 16.7% (weighted).

- Git: `main` @ `170422eab3e8`; dirty files: 10
- Active session: `S-20261212T222051Z-bdabca` (claude-opus-5.5) — not yet ended
- Last session `S-20261212T220720Z-047d17` summary: Wired user .env: bare HF token normalized to HF_TOKEN=, mode 600; RIS auto-loads .env (no override, redacted); HF token verified (whoami-v2, fineGrained). Found and fixed latent NVIDIA probe false-pass (public /v1/models accepts bogus keys -> now INCONCLUSIVE exit 4; 1-token validation opt-in). Comment-only .env values treated as empty. Added .env.example. P0.01 re-validated twice after common/ changes. 82 tests pass.
- **Recorded next action:** Claim P1.05 (arXiv retrieval as durable jobs; see src/ris/sources/arxiv.py). Awaiting user: GEMINI_API_KEY (P0.07), NVIDIA_API_KEY + spend approval (P0.08), gcloud + project (P0.14), Quarto (P0.11), ADR-0003 approval, blueprint (P0.03).

## In flight (reconcile before resuming)

- none

## Next READY tasks

- P0.11 — Qualify Quarto sample book build (needs evidence: build)
- P1.05 — arXiv metadata, PDF and LaTeX source retrieval (needs evidence: test, probe)
- P1.06 — OpenAlex historical backfill (needs evidence: test, probe)
- P2.01 — Research Evidence Bus persistence and schema validation (needs evidence: test)
- P2.06 — Human-reviewed extraction evaluation set (needs evidence: report, approval)
- P3.01 — Repository discovery and commit pinning (needs evidence: test, probe)
- P5.01 — Reasoning provider interface, router, budgets, circuit breakers (needs evidence: test)
- P6.01 — Chapter claim manifest schema (needs evidence: test)

## Blocked

- P0.03: blueprint documents not supplied (ADR-0001)
- P0.07: No Gemini API key or Vertex ADC. Unblock: export GEMINI_API_KEY (or install gcloud + ADC + project) then re-run python -m ris.qualify.provider_probe google
- P0.08: No NVIDIA_API_KEY. Unblock: create key at build.nvidia.com, export NVIDIA_API_KEY, re-run python -m ris.qualify.provider_probe nvidia
- P0.14: Default gcloud ADC client refused notebook scope. User: create Desktop OAuth client in primal-asset-452406-q7 (Auth Platform: External/Testing, self as test user, add notebook scope), save JSON to config/local/notebook-oauth-client.json; then gcloud auth application-default login --client-id-file=config/local/notebook-oauth-client.json --scopes=https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/notebook; gcloud auth application-default set-quota-project primal-asset-452406-q7; python -m ris.qualify.notebook_probe

## Open failures

- F-54dd89a9 (provider): Google blocks notebook scope for gcloud default ADC client

## Resume

```bash
cd "<repo>"   # the 'research assistant' directory
uv sync --all-extras
uv run ris-mem session start --agent <name> --plan "<plan>"   # runs the startup protocol
uv run ris-mem ready
uv run ris-mem claim <TASK>
```
