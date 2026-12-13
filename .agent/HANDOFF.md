<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-13 19:39 UTC. Phase **P0**, profile **Plan C**, verified 23.6% / implemented 23.6% (weighted).

- Git: `main` @ `659cc541a1f5`; dirty files: 20
- Active session: `S-20261213T193654Z-be3bcf` (codex) — not yet ended
- Last session `S-20261213T193025Z-a2960f` summary: Resumed figure work from uncommitted alignment and API. P2.14 and P7.14 passed, 44 figures across five papers, 8 proposed links (none for DINO), 152 tests and 20 Netron renders. P0.03 report verified and P3.15 pending human review. Local Studio tested on 8786. Prior qualification timestamp edits left alone.
- **Recorded next action:** Continue the figure workflow with ris-mem claim P7.13 for blog figures and reading modes, then P6.11 book integration and P2.15 qualification.

## In flight (reconcile before resuming)

- P0.03 REVIEW_REQUIRED — Reconcile implementation with blueprint contracts and config
- P3.15 REVIEW_REQUIRED — N06 Paper-to-graph alignment (paper, equation, module, operator, source)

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
