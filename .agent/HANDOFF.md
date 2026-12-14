<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-14 15:00 UTC. Phase **P0**, profile **Plan C**, verified 32.1% / implemented 32.1% (weighted).

- Git: `main` @ `7f7f05bcc952`; dirty files: 29
- Last session `S-20261214T145526Z-a812d4` summary: P7.25 PASSED: one package (7f7f05b). ris up serves search (/), the Research Workspace (/workspace) and the Studio (/studio, engineers on this machine, read-only) behind one login; avinash has the engineer role. Re-validated P0.01, P4.13, P7.11, P7.16, P7.15, P7.13, P7.14, P3.13 (standalone ris studio still passes its live tests and the Netron render probe), P7.18 (live acceptance 7/7 on an unseen RLHF topic, 0 tokens), P7.24. Ledger integrity ok.
- **Recorded next action:** Owner: decide reference-07 (rebuild with typeset maths or make reference-08) so P6.11 can be re-validated. Then the maturity report V2 section; P2.01, P2.12, P1.10.

## In flight (reconcile before resuming)

- P0.03 REVIEW_REQUIRED — Reconcile implementation with blueprint contracts and config
- P0.16 REVIEW_REQUIRED (execution uncertain) — Expand frozen corpus to 30 papers and 5 repositories pinned at commits
- P1.13 REVIEW_REQUIRED (execution uncertain) — Personalized discovery on frozen snapshot and historical search
- P3.15 REVIEW_REQUIRED — N06 Paper-to-graph alignment (paper, equation, module, operator, source)
- P3.21 REVIEW_REQUIRED (execution uncertain) — Conditional parity diagnostics and alignment audit
- P4.12 REVIEW_REQUIRED (execution uncertain) — Evidence-linked detector graph and consolidation
- P6.11 REVIEW_REQUIRED — F08 Original figures in the generated book (numbered, captioned, cross-referenced; HTML, EPUB, PDF-ready)

## Next READY tasks

- P1.10 — Job controller conformance to blueprint 1.0 (fencing, attempts, states, outbox, retry defaults) (needs evidence: test)
- P1.06 — OpenAlex historical backfill (needs evidence: test, probe)
- P1.07 — Deduplication of logical records (needs evidence: test)
- P1.12 — Developer tooling: Makefile, ruff, mypy, schema migrations, credential-free CI (needs evidence: test)
- P1.16 — V2 Further providers after owner decisions (OpenReview, PubMed, GitHub, Hugging Face Models) (needs evidence: test, probe)
- P1.17 — V2 Hybrid search ranking (BM25, embeddings, RRF, topic, citations, recency; relevance vs popularity vs quality) (needs evidence: test, benchmark)
- P2.01 — Research Evidence Bus persistence and schema validation (needs evidence: test)
- P2.06 — Human-reviewed extraction evaluation set (needs evidence: report, approval)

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
