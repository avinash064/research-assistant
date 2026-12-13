<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-13 20:14 UTC. Phase **P0**, profile **Plan C**, verified 22.8% / implemented 26.7% (weighted).

- Git: `main` @ `378cb35af20d`; dirty files: 15
- Active session: `S-20261213T194623Z-19599b` (codex) — not yet ended
- Last session `S-20261213T194120Z-eaf153` summary: Updated README with verified results, six fresh Studio captures, usage and remaining work. 153 tests passed against local Studio, 18 screenshot files verified. Left unrelated qualification timestamps untouched.
- **Recorded next action:** Resume figure workflow with ris-mem claim P6.11 for original figures in the book, followed by P2.15 qualification.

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
