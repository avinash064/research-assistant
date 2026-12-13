<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-13 21:00 UTC. Phase **P0**, profile **Plan C**, verified 22.8% / implemented 26.7% (weighted).

- Git: `main` @ `dae50a582350`; dirty files: 12
- Active session: `S-20261213T205604Z-b540c5` (claude-code) — not yet ended
- Last session `S-20261213T194623Z-19599b` summary: Baseline 153, final 168 tests. Workspace 8790, engineering 8786. Reference-04 builds HTML/EPUB/68p PDF. J-56dae172ef344a83 is a 73-page 5+25 detector review draft. Mask DINO candidate changes foundations and synthesis only. New tasks remain unapproved, P6.12 and P6.13 carry evidence pending predecessor review. Gemini extractive probe only, no NVIDIA generation. Two pre-existing qualification timestamp edits untouched.
- **Recorded next action:** P6.11 and P3.16 editorial acceptance review. Run ris-mem show P6.11 && ../.venv-grounding/bin/python -m ris.living.qualify J-56dae172ef344a83 and inspect var/editions/reference-04/_build/pdf/book.pdf against original captions before any gate change. P2.15 depends on P6.11.

## In flight (reconcile before resuming)

- P0.03 REVIEW_REQUIRED — Reconcile implementation with blueprint contracts and config
- P0.16 VALIDATING — Expand frozen corpus to 30 papers and 5 repositories pinned at commits
- P1.13 VALIDATING — Personalized discovery on frozen snapshot and historical search
- P3.15 REVIEW_REQUIRED — N06 Paper-to-graph alignment (paper, equation, module, operator, source)
- P3.16 VALIDATING — N07 Book integration: architecture diagrams, Netron links, shapes, maths, code references
- P3.21 VALIDATING — Conditional parity diagnostics and alignment audit
- P4.12 VALIDATING — Evidence-linked detector graph and consolidation
- P6.11 VALIDATING — F08 Original figures in the generated book (numbered, captioned, cross-referenced; HTML, EPUB, PDF-ready)
- P7.15 VALIDATING — Living books research workspace and authenticated preferences

## Next READY tasks

- P1.05 — arXiv metadata, PDF and LaTeX source retrieval (needs evidence: test, probe)
- P1.10 — Job controller conformance to blueprint 1.0 (fencing, attempts, states, outbox, retry defaults) (needs evidence: test)
- P1.06 — OpenAlex historical backfill (needs evidence: test, probe)
- P1.12 — Developer tooling: Makefile, ruff, mypy, schema migrations, credential-free CI (needs evidence: test)
- P2.01 — Research Evidence Bus persistence and schema validation (needs evidence: test)
- P2.06 — Human-reviewed extraction evaluation set (needs evidence: report, approval)
- P2.12 — Evidence contract conformance to blueprint 1.0 (needs evidence: test)
- P3.01 — Repository discovery and commit pinning (needs evidence: test, probe)

## Blocked

- P5.02L: NVIDIA account not confirmed free-only. Do not send completion requests until free inference is established. Broader scientific reasoning also remains unqualified.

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
