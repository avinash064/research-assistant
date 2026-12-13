<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-13 18:41 UTC. Phase **P0**, profile **Plan C**, verified 19.1% / implemented 20.2% (weighted).

- Git: `main` @ `e4b702f179a0`; dirty files: 9
- Active session: `S-20261212T230205Z-74a3ee` (claude-code) — not yet ended
- Last session `S-20261212T224908Z-1f8998` summary: GEMINI_API_KEY + NVIDIA_API_KEY added to .env (mode 600). Redaction extended (AQ. keys, GOCSPX, refresh tokens); P0.01 re-validated. P0.07 PASSED (40 Gemini models), P0.08 PASSED (1-token nemotron-3.5-lightning call, user-approved). Credentials leak-checked: none outside .env.
- **Recorded next action:** Decide ADR-0003 (Plan B now has a working NVIDIA key); Quarto for P0.11; blueprint docs for P0.03; then P1.05 arXiv durable jobs.

## In flight (reconcile before resuming)

- P0.03 VALIDATING — Reconcile implementation with blueprint contracts and config
- P3.15 REVIEW_REQUIRED — N06 Paper-to-graph alignment (paper, equation, module, operator, source)
- P3.18 IN_PROGRESS — Qualified sandbox for untrusted model code (macOS Seatbelt, deny by default)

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

- P3.16: PDF edition needs a TeX installation (TinyTeX decision pending since P0.11); HTML and EPUB are built and the SVG figures are PDF-ready
- P3.17: DINO: approval to run official IDEA-Research/DINO code in a qualified sandbox, or a manually supplied official checkpoint (Google Drive/Baidu folders); RF-DETR graph: transformers>=5.8 (shared venv is 4.57.1) or approval to run the official rfdetr package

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
