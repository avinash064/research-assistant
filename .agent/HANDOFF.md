<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-14 05:14 UTC. Phase **P0**, profile **Plan C**, verified 32.0% / implemented 32.0% (weighted).

- Git: `main` @ `74fb0b36695a`; dirty files: 21
- Last session `S-20261214T051111Z-db6d76` summary: Re-validated after the one-login change: P0.01, P1.01, P4.13 (drift from V2 commits), P7.18 (live acceptance 7/7 on an unseen distributed-training topic, EV-e0536261be4d), P7.15 (full suite). Acceptance harness now refuses an exhausted topic instead of crashing (F-b6fbb9b5, resolved). RIS Online with the merged workspace runs on 127.0.0.1:8770, Studio on 8765.
- **Recorded next action:** Update docs/reports/2026-12-14-progress-and-architecture-maturity.md with the V2 maturity rows and ledger-generated figures; then foundation conformance P2.01, P2.12, P1.10; then P4.16 typed graph. Owner: P0.03 sign-off, P3.15 link review, OpenAlex/Crossref contact email, figure reuse permissions.

## In flight (reconcile before resuming)

- P0.03 REVIEW_REQUIRED — Reconcile implementation with blueprint contracts and config
- P0.16 REVIEW_REQUIRED (execution uncertain) — Expand frozen corpus to 30 papers and 5 repositories pinned at commits
- P1.13 REVIEW_REQUIRED (execution uncertain) — Personalized discovery on frozen snapshot and historical search
- P3.15 REVIEW_REQUIRED — N06 Paper-to-graph alignment (paper, equation, module, operator, source)
- P3.21 REVIEW_REQUIRED (execution uncertain) — Conditional parity diagnostics and alignment audit
- P4.12 REVIEW_REQUIRED (execution uncertain) — Evidence-linked detector graph and consolidation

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
