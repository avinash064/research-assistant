<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-12 21:57 UTC. Phase **P0**, profile **Plan C**, verified 8.3% / implemented 8.3% (weighted).

- Git: `main` @ `99d2cff264f1`; dirty files: 31
- Active session: `S-20261212T214419Z-e702ec` (claude-opus-5.5) — not yet ended

## In flight (reconcile before resuming)

- none

## Next READY tasks

- P0.09 — Establish frozen development and held-out corpora (needs evidence: report, probe)
- P0.11 — Qualify Quarto sample book build (needs evidence: build)
- P1.03 — Durable job controller (jobs, leases, checkpoints, retries) (needs evidence: test)
- P1.01 — Content-addressed artifact store (needs evidence: test)
- P1.02 — Paper identity resolution and versioning (needs evidence: test)
- P5.01 — Reasoning provider interface, router, budgets, circuit breakers (needs evidence: test)
- P6.01 — Chapter claim manifest schema (needs evidence: test)

## Blocked

- P0.03: blueprint documents not supplied (ADR-0001)
- P0.07: No Gemini API key or Vertex ADC. Unblock: export GEMINI_API_KEY (or install gcloud + ADC + project) then re-run python -m ris.qualify.provider_probe google
- P0.08: No NVIDIA_API_KEY. Unblock: create key at build.nvidia.com, export NVIDIA_API_KEY, re-run python -m ris.qualify.provider_probe nvidia
- P0.14: User is installing gcloud. Then: gcloud auth login; pick PROJECT_ID; gcloud services enable notebook.googleapis.com --project=ID; gcloud auth application-default login --scopes=https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/notebook (personal account that has opened notebook.google.com); echo RIS_NOTEBOOK_PROJECT=ID > config/local/notebook.env; python -m ris.qualify.notebook_probe

## Open failures

- F-cea101c6 (dependency, provider): Gemini Notebook MCP probe cannot run: gcloud not installed

## Resume

```bash
cd "<repo>"   # the 'research assistant' directory
uv sync --all-extras
uv run ris-mem session start --agent <name> --plan "<plan>"   # runs the startup protocol
uv run ris-mem ready
uv run ris-mem claim <TASK>
```
