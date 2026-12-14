<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-14 15:08 UTC. Phase **P0**, profile **Plan C**, verified 32.5% / implemented 32.5% (weighted).

- Git: `main` @ `2fa4bc26c6c5`; dirty files: 22
- Last session `S-20261214T150750Z-7d2a3f` summary: reference-08 built on the current compiler (owner request): 44/44 figures, 10 vector diagrams, 16/16 paper equations typeset, 0 LaTeX in PDF text (reference-07: 230), HTML 16 MathML; reference-07 unchanged. P6.11 PASSED on reference-08. Books render HTML maths as MathML (the Studio's no-scripts book sandbox blocked MathJax: regression from P7.25, fixed; architecture book regenerated). reference-08 granted to avinash in the workspace. Re-validated P3.17, P6.15, P7.15, P7.24. Ledger integrity ok.
- **Recorded next action:** Owner: approve reference-08 before any publication, review P3.15 links, P0.03 sign-off. Then the maturity report V2 section; P2.01, P2.12, P1.10.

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
