<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-14 05:10 UTC. Phase **P0**, profile **Plan C**, verified 28.7% / implemented 28.7% (weighted).

- Git: `main` @ `994592d374c2`; dirty files: 27
- Active session: `S-20261214T050234Z-db2207` (claude-code) — not yet ended
- Last session `S-20261213T213159Z-da7b18` summary: P6.11, P3.16 PASSED on recorded reference-07 evidence; P2.15 PASSED on a fresh 44/44 figure qualification (EV-e177ccb42354); P7.18 PASSED (live acceptance 7/7, EV-09b2be095e3d); P7.20 PASSED on an unseen non-AI topic (perovskite solar cells, 7/7, EV-28f04430ae5c) after a GNN re-run failed 5b because its fixed follow-up query was already exhausted (F-4354647d, resolved). 0 generation calls, 0 tokens. Verified 31.3% weighted, 46 tasks PASSED. Integrity note EV-257e930af25e (timestamp-only rewrite, F-b4d23cd9) clears when P6.11 next enters a new epoch. RIS Online on 127.0.0.1:8770 and Studio on 8765 running for UI testing.
- **Recorded next action:** Update docs/reports/2026-12-14-progress-and-architecture-maturity.md with the V2 maturity rows and ledger-generated figures; then foundation conformance P2.01 (Evidence Bus persistence), P2.12 (evidence contract), P1.10 (job controller), then P4.16 typed graph. Owner: P0.03 sign-off, P3.15 link review, OpenAlex/Crossref contact email, figure reuse permissions.

## In flight (reconcile before resuming)

- P0.01 REVIEW_REQUIRED — Initialize engineering memory and Task Ledger (MTPA)
- P0.03 REVIEW_REQUIRED — Reconcile implementation with blueprint contracts and config
- P0.16 REVIEW_REQUIRED (execution uncertain) — Expand frozen corpus to 30 papers and 5 repositories pinned at commits
- P1.01 REVIEW_REQUIRED — Content-addressed artifact store
- P1.13 REVIEW_REQUIRED (execution uncertain) — Personalized discovery on frozen snapshot and historical search
- P3.15 REVIEW_REQUIRED — N06 Paper-to-graph alignment (paper, equation, module, operator, source)
- P3.21 REVIEW_REQUIRED (execution uncertain) — Conditional parity diagnostics and alignment audit
- P4.12 REVIEW_REQUIRED (execution uncertain) — Evidence-linked detector graph and consolidation
- P4.13 REVIEW_REQUIRED — V2 Central scientific database: PostgreSQL 17 + pgvector with versioned migrations (delivers P4.04 early)
- P7.15 REVIEW_REQUIRED (execution uncertain) — Living books research workspace and authenticated preferences

## Next READY tasks

- P1.10 — Job controller conformance to blueprint 1.0 (fencing, attempts, states, outbox, retry defaults) (needs evidence: test)
- P1.06 — OpenAlex historical backfill (needs evidence: test, probe)
- P1.07 — Deduplication of logical records (needs evidence: test)
- P1.16 — V2 Further providers after owner decisions (OpenReview, PubMed, GitHub, Hugging Face Models) (needs evidence: test, probe)
- P1.17 — V2 Hybrid search ranking (BM25, embeddings, RRF, topic, citations, recency; relevance vs popularity vs quality) (needs evidence: test, benchmark)
- P2.06 — Human-reviewed extraction evaluation set (needs evidence: report, approval)
- P2.12 — Evidence contract conformance to blueprint 1.0 (needs evidence: test)
- P2.18 — V2 Research Context Optimization Engine (section priority, task budgets, redundancy reduction) (needs evidence: test, benchmark)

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
