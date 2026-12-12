<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-12 22:08 UTC. Phase **P0**, profile **Plan C**, verified 16.7% / implemented 16.7% (weighted).

- Git: `main` @ `ad73c9f2c676`; dirty files: 10
- Active session: `S-20261212T220720Z-047d17` (claude-opus-5.5) — not yet ended
- Last session `S-20261212T214419Z-e702ec` summary: Built MTPA (ledger, evidence gate, leases, drift, projections, sessions). P0 PASSED: 01,02,04,05,06,09,10,12,13,15. P1 PASSED: 01 CAS, 02 identity, 03 durable controller, 04 HF discovery (live 398/398, 0 dups). BLOCKED: P0.03 (no blueprint), P0.07/P0.08 (no Google/NVIDIA creds), P0.14 (gcloud missing; Notebook MCP client+.mcp.json ready). NeMo Agent Toolkit EOL found -> ADR-0003 proposed. Docling installed additively; parser baseline recorded. 73 tests pass.
- **Recorded next action:** Claim P1.05: wrap ArxivClient (src/ris/sources/arxiv.py) in durable jobs (metadata/pdf/source, idempotency key per id+version, breaker arxiv.org), MockTransport tests, live probe on frozen dev corpus; then P1.06 OpenAlex, P1.07 dedup, P1.08 replay + reconcile I-edf53d1d. Awaiting user: Quarto install (P0.11), gcloud+project (P0.14), ADR-0003 approval, blueprint docs (P0.03).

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
