<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-13 16:25 UTC. Phase **P0**, profile **Plan C**, verified 16.8% / implemented 17.8% (weighted).

- Git: `main` @ `139fe99de5e1`; dirty files: 14
- Active session: `S-20261212T230205Z-74a3ee` (claude-code) — not yet ended
- Last session `S-20261212T224908Z-1f8998` summary: GEMINI_API_KEY + NVIDIA_API_KEY added to .env (mode 600). Redaction extended (AQ. keys, GOCSPX, refresh tokens); P0.01 re-validated. P0.07 PASSED (40 Gemini models), P0.08 PASSED (1-token nemotron-3.5-lightning call, user-approved). Credentials leak-checked: none outside .env.
- **Recorded next action:** Decide ADR-0003 (Plan B now has a working NVIDIA key); Quarto for P0.11; blueprint docs for P0.03; then P1.05 arXiv durable jobs.

## In flight (reconcile before resuming)

- P0.03 VALIDATING — Reconcile implementation with blueprint contracts and config

## Next READY tasks

- P0.16 — Expand frozen corpus to 30 papers and 5 repositories pinned at commits (needs evidence: report)
- P1.05 — arXiv metadata, PDF and LaTeX source retrieval (needs evidence: test, probe)
- P1.10 — Job controller conformance to blueprint 1.0 (fencing, attempts, states, outbox, retry defaults) (needs evidence: test)
- P1.06 — OpenAlex historical backfill (needs evidence: test, probe)
- P1.12 — Developer tooling: Makefile, ruff, mypy, schema migrations, credential-free CI (needs evidence: test)
- P2.01 — Research Evidence Bus persistence and schema validation (needs evidence: test)
- P2.06 — Human-reviewed extraction evaluation set (needs evidence: report, approval)
- P2.12 — Evidence contract conformance to blueprint 1.0 (needs evidence: test)

## Blocked

- none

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
