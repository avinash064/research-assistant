<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Handoff

Generated 2026-12-16 16:54 UTC. Phase **P0**, profile **Plan C**, verified 26.9% / implemented 27.6% (weighted).

- Git: `main` @ `980296231f94`; dirty files: 12
- Last session `S-20261216T165057Z-6bcbfc` summary: Updated README and operations guide. Rendered all three Mermaid diagrams in Chrome, verified 133 local links and anchors. Host health and 25 access tests passed on release 9b2f86b. Serve 443 and 8443 active, F-5953faa6 resolved. Login restart unverified because launchctl could not locate jobs despite healthy listeners. Independent device checks pending.
- **Recorded next action:** P7.41 run deploy/remote_reader_check.py and deploy/llm_client_check.py on authorized separate devices per deploy/README.md

## In flight (reconcile before resuming)

- P0.01 REVIEW_REQUIRED — Initialize engineering memory and Task Ledger (MTPA)
- P0.03 REVIEW_REQUIRED — Reconcile implementation with blueprint contracts and config
- P0.16 REVIEW_REQUIRED (execution uncertain) — Expand frozen corpus to 30 papers and 5 repositories pinned at commits
- P1.01 REVIEW_REQUIRED — Content-addressed artifact store
- P1.13 REVIEW_REQUIRED (execution uncertain) — Personalized discovery on frozen snapshot and historical search
- P3.13 REVIEW_REQUIRED — N04 Netron architecture explorer in RIS Studio (self-hosted) with local fallback viewer
- P3.15 REVIEW_REQUIRED — N06 Paper-to-graph alignment (paper, equation, module, operator, source)
- P3.17 REVIEW_REQUIRED (execution uncertain) — N08 Architecture qualification: Plan A/B/C fallback on DETR, Deformable DETR, DINO, RT-DETR, RF-DETR
- P3.21 REVIEW_REQUIRED (execution uncertain) — Conditional parity diagnostics and alignment audit
- P4.12 REVIEW_REQUIRED (execution uncertain) — Evidence-linked detector graph and consolidation
- P7.11 REVIEW_REQUIRED — RIS Studio read-only dashboard (user-directed early slice of P7.03/P7.04)
- P7.12 REVIEW_REQUIRED — Paper blog: AI-written explainers with number checks (user-directed; slices of P5.01/P5.02)
- P7.13 REVIEW_REQUIRED — F04/F09 Visual paper blog with original figures beside the explanation, and reading modes
- P7.14 REVIEW_REQUIRED — F05/F07 Figure explorer and multi-model visual comparison in RIS Studio
- P7.15 REVIEW_REQUIRED — Living books research workspace and authenticated preferences
- P7.17 REVIEW_REQUIRED — V2 Single-flight shared analysis jobs on the durable controller (claim, leases, retries, recovery, progress)
- P7.18 REVIEW_REQUIRED (execution uncertain) — V2 RIS Online: search-first research workspace with shared-knowledge indicators
- P7.24 REVIEW_REQUIRED (execution uncertain) — V2 One login: Research Workspace inside RIS Online (per-user preferences and books, private by default)
- P7.25 REVIEW_REQUIRED (execution uncertain) — V2 One package: Studio, search and Workspace in one app, one login, one command (ris up)
- P7.30 REVIEW_REQUIRED (execution uncertain) — One scope-filtered Paper Blog library and five illustrated detector upgrades
- P7.31 REVIEW_REQUIRED (execution uncertain) — Keep Studio figure and architecture explorers in sync with visible analyses
- P7.32 REVIEW_REQUIRED (execution uncertain) — Native macOS RIS app with shared papers and architectures
- P7.33 REVIEW_REQUIRED (execution uncertain) — Workspace sync across the shared catalog, feeds, follows and book jobs
- P7.34 REVIEW_REQUIRED (execution uncertain) — Custom Book Generator choices and discoverable build controls
- P7.35 REVIEW_REQUIRED (execution uncertain) — Gemini analysis for library book chapters from public evidence
- P7.41 VALIDATING (execution uncertain) — Private research server and unified Plan C, Plan A and Plan L policies

## Next READY tasks

- P1.10 — Job controller conformance to blueprint 1.0 (fencing, attempts, states, outbox, retry defaults) (needs evidence: test)
- P1.06 — OpenAlex historical backfill (needs evidence: test, probe)
- P1.07 — Deduplication of logical records (needs evidence: test)
- P1.16 — V2 Further providers after owner decisions (OpenReview, PubMed, GitHub, Hugging Face Models) (needs evidence: test, probe)
- P1.17 — V2 Hybrid search ranking (BM25, embeddings, RRF, topic, citations, recency; relevance vs popularity vs quality) (needs evidence: test, benchmark)
- P2.06 — Human-reviewed extraction evaluation set (needs evidence: report, approval)
- P2.12 — Evidence contract conformance to blueprint 1.0 (needs evidence: test)
- P4.16 — V2 Typed scientific graph in PostgreSQL with evidence-linked relationships and incremental indexing (needs evidence: test)

## Blocked

- P5.02L: NVIDIA account not confirmed free-only. Do not send completion requests until free inference is established. Broader scientific reasoning also remains unqualified.
- P5.21: Gemini free tier: 20 generation requests per day per model, used up on gemini-3.8-flash and gemini-3.7-flash (HTTP 429, resets ~08:00 UTC); gemini-3.6-flash overloaded. Owner decision D2 (billing/Vertex) or wait for the reset, then run python -m ris.online.blog_acceptance and python -m ris.online.evaluate. Plan B needs an approved provider; NVIDIA stays restricted.

## Open failures

- F-21137519 (workflow_consistency): A terminally failed analysis job blocks its paper forever (same idempotency key returns the failed job)
- F-fbd85595 (provider): Plan A units truncated: thinking tokens used the whole output allowance; model under high demand
- F-1eafd4d1 (provider): Gemini free tier: 20 generation requests per day per model exhausted (HTTP 429)
- F-6c169c99 (workflow_consistency): Incomplete Plan A artifacts published; revision rule counted source-less sections as regenerated

## Resume

```bash
cd "<repo>"   # the 'research assistant' directory
uv sync --all-extras
uv run ris-mem session start --agent <name> --plan "<plan>"   # runs the startup protocol
uv run ris-mem ready
uv run ris-mem claim <TASK>
```
