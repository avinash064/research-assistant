# Research Intelligence Studio (RIS)

A durable research system that turns research papers and their implementations into living technical books.
Pipeline: discovery → evidence → knowledge → books. Engineering progress is tracked in a persistent,
evidence-gated Task Ledger, not in any conversation.

> Status: Phase P0/P1 under Plan C (local). Read `.agent/HANDOFF.md` and `.agent/PROGRESS.md`. They are generated
> from the ledger and are the current truth.

## Quick start

```bash
cd "research assistant"
PY=../.venv-grounding/bin/python          # shared venv (Python 3.12); do not create another
uv pip install --python $PY -e ".[pdf]" pytest   # dry-run first; must be additive only

$PY -m pytest -q                          # full test suite
../.venv-grounding/bin/ris-mem session start --agent <name> --plan "<plan>"
../.venv-grounding/bin/ris-mem ready      # next READY tasks
../.venv-grounding/bin/ris discover hf --kind weekly --period 2026-W49   # live HF ingestion
```

## Layout

| Path | Plane | Contents |
|---|---|---|
| `src/ris/memory/` | engineering memory | Task Ledger, evidence gate, sessions, projections (`ris-mem`) |
| `src/ris/workflow/` | control | durable job controller (the only workflow authority) |
| `src/ris/discovery/`, `src/ris/sources/` | execution | Hugging Face listings, arXiv, polite HTTP |
| `src/ris/artifacts/`, `src/ris/contracts/` | persistence / evidence | content-addressed store, canonical contracts (REB v1) |
| `src/ris/extraction/` | evidence | native PDF extraction with verified locators |
| `src/ris/providers/` | providers | Gemini Notebook MCP client (Plan A) |
| `src/ris/qualify/` | qualification | live probes run by the ledger as evidence |
| `contracts/` | | exported JSON Schemas |
| `docs/adr/`, `docs/architecture/`, `docs/experiments/`, `docs/qualification/` | | decisions, audits, results |
| `vendor/manifest.json` | | live-verified vendor pins and licenses |
| `.agent/` | | ledger, evidence and generated projections |
| `var/` (gitignored) | | runtime data: artifacts, databases, vendor clones |

## Claude Code integration

`.mcp.json` registers the Gemini Notebook MCP server (`gemini-notebook-api`). A `headersHelper` mints a
short-lived ADC token on demand. Prerequisites are listed in `docs/adr/ADR-0004-gemini-notebook-mcp-workspace.md`.
