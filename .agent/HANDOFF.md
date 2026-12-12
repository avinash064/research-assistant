<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-12 22:44 UTC. Phase **P0**, profile **Plan C**, verified 16.7% / implemented 16.7% (weighted).

- Git: `main` @ `d6f61619d48f`; dirty files: 3
- Last session `S-20261212T222051Z-bdabca` summary: Installed gcloud 595.0.0; project primal-asset-452406-q7; notebook API enabled; default ADC client blocked (F-54dd89a9) -> own Desktop OAuth client; P0.14 PASSED (9 tools). Added gemini-api-docs MCP + pinned gemini-api-dev skill. NotebookLM Enterprise API reviewed, not adopted (ADR-0004).
- **Recorded next action:** P1.05 arXiv durable jobs; user decisions pending: Quarto (P0.11), ADR-0003 approval, GEMINI_API_KEY (P0.07), NVIDIA_API_KEY (P0.08), blueprint docs (P0.03). Weekly Notebook re-login (I-1b9549ca).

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

## Open failures

- none

## Resume

```bash
cd "<repo>"   # the 'research assistant' directory
uv sync --all-extras
uv run ris-mem session start --agent <name> --plan "<plan>"   # runs the startup protocol
uv run ris-mem ready
uv run ris-mem claim <TASK>
```
