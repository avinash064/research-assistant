<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-13 21:37 UTC. Phase **P0**, profile **Plan C**, verified 18.7% / implemented 22.0% (weighted).

- Git: `main` @ `68380e354237`; dirty files: 16
- Active session: `S-20261213T213159Z-da7b18` (claude-code) — not yet ended
- Last session `S-20261213T205604Z-b540c5` summary: Editorial review of reference-04 against original captions (new ris.figures.bookcheck): found RF-DETR Fig. 7 lost the authors' hyphens (F-965cf338), 26/44 attributions floated 1-3 pages from their figure, 5 dead Netron links in EPUB. Fixed at source (hyphen resolution from LaTeX; source line inside each caption; html:js), plus deterministic vector crops (F-edc95cfe) and engine re-running alignment (links were lost on engine-only runs). New edition reference-07 (reference-04 preserved): 44/44 figures, 10 vector IR diagrams, Netron HTML-only. P2.13 re-validated PASSED. P2.15 qualification 44/44 (blog rendered, book, hashes, licenses; model graphs 5/5) recorded; P2.15 waits on P6.11. P6.11 and P3.16 gates green but leased by S-20261213T194623Z-19599b (until 23:46Z / 00:05Z). Tests 163 passed, 7 skipped. No paid API calls; nothing published.
- **Recorded next action:** After 2026-12-14T00:06Z: ris-mem session start (releases expired leases on P6.11, P3.16 as REVIEW_REQUIRED); reconcile with docs/qualification/book-figures-reference-07.md and docs/qualification/figures-v1.md; transition P6.11 and P3.16 REVIEW_REQUIRED->VALIDATING->PASSED; then claim P2.15 -> IMPLEMENTED -> VALIDATING -> PASSED (re-run ../.venv-grounding/bin/python -m ris.figures.qualify --edition reference-07 as evidence if the gate asks). Human items: P3.15 alignment review, P0.03 sign-off, figure reuse permission for 3 arXiv non-exclusive papers before any publication; reference-07 is a candidate edition needing human approval to publish.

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
- P1.14 — V2 Canonical paper registry: identity across arXiv, DOI, OpenAlex and Semantic Scholar ids, revisions (needs evidence: test)
- P1.12 — Developer tooling: Makefile, ruff, mypy, schema migrations, credential-free CI (needs evidence: test)
- P2.01 — Research Evidence Bus persistence and schema validation (needs evidence: test)
- P2.06 — Human-reviewed extraction evaluation set (needs evidence: report, approval)
- P2.12 — Evidence contract conformance to blueprint 1.0 (needs evidence: test)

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
