<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# RIS engineering progress

- Active profile: **Plan C**
- Current phase: **P0**
- Verification completion (weighted PASSED): **26.9%**
- Implementation completion (weighted IMPLEMENTED/VALIDATING/PASSED): **27.6%**
- Production ready (P7 release gate PASSED): **no**
- Basis: weighted tasks in the Task Ledger, phases P0-P7, excluding DEFERRED and tasks not applicable to the profile

## Phase qualification

| Phase | Tasks | Passed | Verified (weighted) | Gate qualifies | Gate task |
|---|---|---|---|---|---|
| P0 | 15 | 10 | 57.7% | no | PENDING |
| P1 | 18 | 6 | 41.2% | no | PENDING |
| P2 | 18 | 6 | 28.1% | no | PENDING |
| P3 | 21 | 8 | 33.3% | no | PENDING |
| P4 | 18 | 4 | 18.8% | no | PENDING |
| P5 | 21 | 9 | 37.5% | no | PENDING |
| P6 | 17 | 3 | 9.4% | no | PENDING |
| P7 | 40 | 4 | 9.7% | no | PENDING |

## Tasks

| Task | Title | State | Weight | Profiles | Depends on |
|---|---|---|---|---|---|
| P0.01 | Initialize engineering memory and Task Ledger (MTPA) | REVIEW_REQUIRED | 3 | ABC | - |
| P0.02 | Audit workspace and supplied blueprint | PASSED | 1 | ABC | P0.01 |
| P0.03 | Reconcile implementation with blueprint contracts and config | REVIEW_REQUIRED | 2 | ABC | P0.02 |
| P0.04 | Inspect hardware and runtime | PASSED | 1 | ABC | P0.01 |
| P0.05 | Verify vendor repositories and licenses (vendor manifest) | PASSED | 2 | ABC | P0.01 |
| P0.06 | Probe Hugging Face daily, weekly and monthly paper APIs | PASSED | 2 | ABC | P0.01 |
| P0.07 | Verify Google provider access (Gemini API / Vertex AI / ADK) | PASSED | 1 | A | P0.01 |
| P0.08 | Verify NVIDIA provider access (API catalog / Nemotron / AI-Q) | PASSED | 1 | AB | P0.01 |
| P0.09 | Establish frozen development and held-out corpora | PASSED | 2 | ABC | P0.06 |
| P0.10 | Qualify document parser baseline on the dev corpus | PASSED | 2 | ABC | P0.09 |
| P0.11 | Qualify Quarto sample book build | PASSED | 1 | ABC | P0.01 |
| P0.12 | Record ADRs and select initial provider profile | PASSED | 1 | ABC | P0.02, P0.04 |
| P0.13 | Define canonical domain contracts v1 and export JSON Schemas | PASSED | 2 | ABC | P0.01 |
| P0.14 | Probe Gemini Notebook MCP server (tools/list) | PASSED | 1 | A | P0.01 |
| P0.15 | Explore NVIDIA AI-Q research assistant blueprint and NeMo Agent Toolkit | PASSED | 1 | ABC | P0.05 |
| P0.16 | Expand frozen corpus to 30 papers and 5 repositories pinned at commits | REVIEW_REQUIRED ⚠ uncertain | 2 | ABC | P0.09, P0.05 |
| P0.17 | Orchestration baseline: ADK Deep Search vs AI-Q vs deterministic runner on the 5-paper dev subset | READY | 2 | AB | P0.07, P0.08, P0.15, P0.09 |
| P0.18 | Gold annotation set (100 claims, 100 code alignments, 100 equations/table cells, 50 queries, 100 topics) | PENDING | 3 | ABC | P0.16 |
| P0.G | P0 qualification gate | PENDING | 1 | ABC | P0.01, P0.02, P0.03, P0.04, P0.05, P0.06, P0.09, P0.10, P0.11, P0.12, P0.13, P0.15 |
| P1.01 | Content-addressed artifact store | REVIEW_REQUIRED | 2 | ABC | P0.01, P0.13 |
| P1.02 | Paper identity resolution and versioning | PASSED | 2 | ABC | P0.13 |
| P1.03 | Durable job controller (jobs, leases, checkpoints, retries) | PASSED | 3 | ABC | P0.01, P0.13 |
| P1.04 | Hugging Face discovery adapter (daily/weekly/monthly) | PASSED | 2 | ABC | P1.01, P1.02, P1.03, P0.06 |
| P1.05 | arXiv metadata, PDF and LaTeX source retrieval | PASSED | 3 | ABC | P1.01, P1.02, P1.03 |
| P1.06 | OpenAlex historical backfill | READY | 2 | ABC | P1.02, P1.03 |
| P1.07 | Deduplication of logical records | READY | 2 | ABC | P1.04, P1.05 |
| P1.08 | Crash recovery and replay tests | PENDING | 2 | ABC | P1.03, P1.07 |
| P1.09 | Discovery coverage against captured snapshots (target 100%) | PENDING | 2 | ABC | P1.04, P1.08 |
| P1.10 | Job controller conformance to blueprint 1.0 (fencing, attempts, states, outbox, retry defaults) | READY | 3 | ABC | P1.03 |
| P1.11 | Discovery replay fixtures, backfill and blueprint CLI (ris ingest, ris doctor) | PENDING | 2 | ABC | P1.04, P1.10 |
| P1.12 | Developer tooling: Makefile, ruff, mypy, schema migrations, credential-free CI | PENDING | 1 | ABC | P0.01 |
| P1.13 | Personalized discovery on frozen snapshot and historical search | REVIEW_REQUIRED ⚠ uncertain | 1 | ABC | P1.04 |
| P1.14 | V2 Canonical paper registry: identity across arXiv, DOI, OpenAlex and Semantic Scholar ids, revisions | PASSED | 2 | ABC | P1.02 |
| P1.15 | V2 Federated online scientific search (arXiv, OpenAlex, Semantic Scholar, Crossref, Hugging Face Papers) | PASSED | 2 | ABC | P1.14 |
| P1.16 | V2 Further providers after owner decisions (OpenReview, PubMed, GitHub, Hugging Face Models) | READY | 1 | ABC | P1.15 |
| P1.17 | V2 Hybrid search ranking (BM25, embeddings, RRF, topic, citations, recency; relevance vs popularity vs quality) | READY | 1 | ABC | P1.15, P4.15 |
| P1.G | P1 qualification gate | PENDING | 1 | ABC | P1.01, P1.02, P1.03, P1.04, P1.05, P1.06, P1.07, P1.08, P1.09, P0.G |
| P2.01 | Research Evidence Bus persistence and schema validation | PENDING | 3 | ABC | P0.13, P1.01 |
| P2.02 | Native PDF text extraction with page locators | PENDING | 2 | ABC | P2.01, P1.05 |
| P2.03 | LaTeX source extraction (sections, equations, labels) | PENDING | 2 | ABC | P2.01, P1.05 |
| P2.04 | Docling integration adapter | PENDING | 2 | ABC | P2.01, P0.10 |
| P2.05 | Nemotron Parse qualification | PENDING | 1 | AB | P2.04, P0.08 |
| P2.06 | Human-reviewed extraction evaluation set | READY | 2 | ABC | P0.09 |
| P2.07 | Equation extraction accuracy (target >= 95%) | PENDING | 2 | ABC | P2.03, P2.04, P2.06 |
| P2.08 | Benchmark table extraction accuracy (target >= 98%) | PENDING | 2 | ABC | P2.04, P2.06 |
| P2.09 | Figure extraction with captions and locators | PENDING | 1 | ABC | P2.04 |
| P2.10 | Source locator verification (target 100% valid) | PENDING | 2 | ABC | P2.02, P2.03 |
| P2.11 | Parser fallback chain and failed-region queue | PENDING | 2 | ABC | P2.02, P2.04 |
| P2.12 | Evidence contract conformance to blueprint 1.0 | READY | 2 | ABC | P0.13 |
| P2.13 | F01-F03 Figure intelligence engine: original figures from LaTeX (A), PDF regions (B), page crops (C) | PASSED | 2 | ABC | P0.09, P0.10 |
| P2.14 | F06 Paper-to-figure-to-graph alignment (section, figure, component, equation, IR node, operator, source) | PASSED | 1 | ABC | P2.13, P3.14 |
| P2.15 | F10 Figure qualification on the five-paper detector corpus | PASSED | 1 | ABC | P2.13, P7.13, P6.11 |
| P2.16 | V2 Section-aware local parsing of arbitrary papers (PDF, LaTeX, HTML) with license-based retention | PASSED | 2 | ABC | P1.05 |
| P2.17 | V2 Canonical scientific representation (problem, motivation, contributions, methods, equations, figures, results, limitations, claims, evidence ids) | PASSED | 2 | ABC | P2.16 |
| P2.18 | V2 Research Context Optimization Engine (section priority, task budgets, redundancy reduction) | PASSED | 1 | ABC | P2.17 |
| P2.G | P2 qualification gate | PENDING | 1 | ABC | P2.01, P2.02, P2.03, P2.04, P2.06, P2.07, P2.08, P2.09, P2.10, P2.11, P1.G |
| P3.01 | Repository discovery and commit pinning | PENDING | 2 | ABC | P1.01, P1.03 |
| P3.02 | Python AST symbol and line-range index | PENDING | 2 | ABC | P3.01 |
| P3.03 | Tree-sitter multi-language parsing | PENDING | 2 | ABC | P3.01 |
| P3.04 | Dependency graph and configuration extraction | PENDING | 1 | ABC | P3.02 |
| P3.05 | Lexical and semantic code retrieval | PENDING | 2 | ABC | P3.02, P3.03 |
| P3.06 | Paper-to-Code Alignment Engine | PENDING | 3 | ABC | P3.05, P2.01 |
| P3.07 | Alignment precision on labeled set (target >= 90%) | PENDING | 2 | ABC | P3.06 |
| P3.08 | Approved sandboxed implementation tests | PENDING | 1 | ABC | P3.06 |
| P3.10 | N01 Netron source audit: pinned clone, parsers, server, formats, license, integration mechanism | PASSED | 1 | ABC | P0.05 |
| P3.11 | N02 Paper-to-model discovery (official repo, HF repos, configs, checkpoints, ONNX, licenses, revisions) | PASSED | 2 | ABC | P0.09 |
| P3.12 | N03 Model export and graph-extraction adapters (ONNX, PyTorch, torch.export, FX, TorchScript, TF, OpenVINO) | PASSED | 2 | ABC | P3.11 |
| P3.13 | N04 Netron architecture explorer in RIS Studio (self-hosted) with local fallback viewer | REVIEW_REQUIRED | 1 | ABC | P3.10, P7.11 |
| P3.14 | N05 Architecture IR (operators, tensors, shapes, dtypes, attributes, source, provenance levels) | PASSED | 2 | ABC | P0.13, P3.12 |
| P3.15 | N06 Paper-to-graph alignment (paper, equation, module, operator, source) | REVIEW_REQUIRED | 2 | ABC | P3.14 |
| P3.16 | N07 Book integration: architecture diagrams, Netron links, shapes, maths, code references | PASSED | 1 | ABC | P3.14, P0.11 |
| P3.17 | N08 Architecture qualification: Plan A/B/C fallback on DETR, Deformable DETR, DINO, RT-DETR, RF-DETR | REVIEW_REQUIRED ⚠ uncertain | 2 | ABC | P3.12, P3.13, P3.14 |
| P3.18 | Qualified sandbox for untrusted model code (macOS Seatbelt, deny by default) | PASSED | 1 | ABC | P3.12 |
| P3.19 | DINO graph from the official IDEA-Research/DINO code, run in the qualified sandbox | PASSED | 1 | ABC | P3.18 |
| P3.20 | RF-DETR graph from the official roboflow/rf-detr code, run in the qualified sandbox | PASSED | 1 | ABC | P3.18 |
| P3.21 | Conditional parity diagnostics and alignment audit | REVIEW_REQUIRED ⚠ uncertain | 1 | ABC | P3.14 |
| P3.G | P3 qualification gate | PENDING | 1 | ABC | P3.01, P3.02, P3.03, P3.04, P3.05, P3.06, P3.07, P3.08, P2.G |
| P4.01 | Hierarchical multi-label topic taxonomy | PENDING | 2 | ABC | P2.01 |
| P4.02 | Scientific method representation and identity resolution | PENDING | 2 | ABC | P2.01 |
| P4.03 | Typed knowledge graph (NetworkX projection) | PENDING | 2 | ABC | P4.02 |
| P4.04 | PostgreSQL persistence | PENDING | 2 | AB | P4.03 |
| P4.05 | Lexical retrieval (SQLite FTS5) | PENDING | 2 | ABC | P2.01 |
| P4.06 | Embedding and reranking adapters | PENDING | 2 | ABC | P4.05 |
| P4.07 | Qdrant projection | PENDING | 1 | A | P4.06 |
| P4.08 | Evidence retrieval recall@10 (target >= 90%) | PENDING | 2 | ABC | P4.06 |
| P4.09 | Topic classification macro F1 (target >= 0.85) | PENDING | 2 | ABC | P4.01 |
| P4.10 | Historical consolidation (lineage, contradictions, comparability) | PENDING | 3 | ABC | P4.03, P1.06 |
| P4.11 | Two-stage paper ranking with MMR diversity and exploration slot | PENDING | 2 | ABC | P4.01, P1.04 |
| P4.12 | Evidence-linked detector graph and consolidation | REVIEW_REQUIRED ⚠ uncertain | 1 | ABC | P2.14, P3.14 |
| P4.13 | V2 Central scientific database: PostgreSQL 17 + pgvector with versioned migrations (delivers P4.04 early) | PASSED | 2 | ABC | P1.01, P1.02 |
| P4.14 | V2 Exact shared artifact cache with dependency-aware invalidation and immutable versions | PASSED | 1 | ABC | P4.13 |
| P4.15 | V2 Hybrid lexical and vector retrieval in PostgreSQL (full-text search + pgvector, local embeddings) | PASSED | 2 | ABC | P4.13 |
| P4.16 | V2 Typed scientific graph in PostgreSQL with evidence-linked relationships and incremental indexing | READY | 2 | ABC | P4.13, P2.17 |
| P4.17 | V2 Multi-hop retrieval (bounded traversal, Personalized PageRank, communities) and deterministic router | PENDING | 2 | ABC | P4.15, P4.16 |
| P4.18 | V2 GraphRAG framework audit (Microsoft GraphRAG, LightRAG, HippoRAG, pgvector) | READY | 1 | ABC | - |
| P4.19 | PB10 GraphRAG readiness: blog sections and summary claims as evidence-linked concept records | PASSED | 1 | ABC | P2.17 |
| P4.G | P4 qualification gate | PENDING | 1 | ABC | P4.01, P4.02, P4.03, P4.05, P4.06, P4.08, P4.09, P4.10, P3.G |
| P5.01 | Reasoning provider interface, router, budgets, circuit breakers | READY | 3 | ABC | P0.13 |
| P5.02 | Gemini adapter | PENDING | 2 | A | P5.01, P0.07 |
| P5.02L | Structured Gemini, Nemotron and local evidence fallback | BLOCKED | 1 | ABC | P0.13 |
| P5.03 | Nemotron adapter | PENDING | 2 | B | P5.01, P0.08 |
| P5.04 | Local quantized model adapter | PENDING | 2 | C | P5.01 |
| P5.05 | Google ADK bounded workflow integration | PENDING | 2 | A | P5.02 |
| P5.06 | NVIDIA AI-Q bounded specialist integration | PENDING | 2 | AB | P5.01, P0.15, P0.08 |
| P5.07 | Structured generation with schema validation | PENDING | 2 | ABC | P5.01 |
| P5.08 | Citation verification engine | PENDING | 3 | ABC | P5.07, P2.10 |
| P5.09 | Plan A/B/C comparative evaluation | PENDING | 2 | ABC | P5.08 |
| P5.10 | Gemini Notebook MCP client adapter (bounded, approval-gated uploads) | PENDING | 2 | A | P5.01, P0.14 |
| P5.11 | V2 Paper Summary Engine (quick and extended; Plan C extractive, Plan A cached Gemini) | PASSED | 2 | ABC | P2.17, P4.14 |
| P5.12 | V2 Technical paper blog for arbitrary papers (figures by license, IR and Netron when available) | PASSED | 2 | ABC | P5.11, P2.13 |
| P5.13 | V2 Scientific observation extraction (benchmark observations with conditions and provenance) | READY | 2 | ABC | P2.17 |
| P5.14 | V2 Scientific meta-analysis (matched comparisons, ablations, Pareto fronts; no causal claims) | PENDING | 1 | ABC | P5.13 |
| P5.15 | V2 Research Alpha Learning (residual against matched baselines, with uncertainty; experimental) | PENDING | 1 | ABC | P5.14 |
| P5.16 | V2 Temporal scientific graph and trend intelligence (strict historical cutoffs; experimental forecasting) | PENDING | 1 | ABC | P4.16 |
| P5.17 | PB01 Audit of V1 Gemini blogs and V2 Plan C summaries and blogs (depth, maths, attribution, evidence) | PASSED | 1 | ABC | P5.11, P5.12, P7.12 |
| P5.18 | PB02 Summary levels S1 quick, S2 technical, S3 research from one canonical representation | PASSED | 1 | ABC | P2.17, P5.11 |
| P5.19 | PB04-PB06 Technical Blog V3: 19 evidence-conditional sections, mathematics, original figures, IR and Netron | PASSED | 2 | ABC | P5.12, P2.17, P6.15 |
| P5.20 | PB07 Structured benchmark observations from the papers' result tables and text (author-reported) | PASSED | 1 | ABC | P2.17 |
| P5.21 | PB08 Provider-independent explanation: Plan C baseline, Plan A Gemini on the same representation, Plan B | BLOCKED | 1 | ABC | P5.18, P2.18 |
| P5.22 | Plan L engines and provider: hardware discovery, MLX-LM and Splash on loopback, OpenAI-compatible adapter | DEFERRED | 1 | ABC | P5.21 |
| P5.23 | Plan L model registry and task routing from measured resources and quality | DEFERRED | 1 | ABC | P5.22 |
| P5.24 | Plan L engines and provider: hardware discovery, MLX-LM and Splash on loopback, OpenAI-compatible adapter | PASSED | 1 | ABC | P5.18, P2.18 |
| P5.25 | Plan L model registry and task routing from measured resources and quality | PASSED | 1 | ABC | P5.24 |
| P5.26 | OpenAI-compatible local inference gateway with keys, allowlisted models, quotas and one shared model queue | PASSED | 1 | ABC | P5.24 |
| P5.G | P5 qualification gate | PENDING | 1 | ABC | P5.01, P5.07, P5.08, P5.09, P4.G |
| P6.01 | Chapter claim manifest schema | READY | 2 | ABC | P0.13 |
| P6.02 | Book outline and prerequisite dependency graph | PENDING | 2 | ABC | P6.01, P4.03 |
| P6.03 | Shared theory consolidation | PENDING | 2 | ABC | P6.02, P4.10 |
| P6.04 | Implementation walkthroughs and executable examples (100% passing) | PENDING | 3 | ABC | P6.02, P3.06 |
| P6.05 | Mathematical and architecture diagrams | PENDING | 1 | ABC | P6.02 |
| P6.06 | Claim verification gate (>= 95% supported, 0 critical unsupported) | PENDING | 3 | ABC | P6.01, P5.08 |
| P6.07 | Incremental chapter patch engine (anchors, base commit, stale rejection) | PENDING | 3 | ABC | P6.01 |
| P6.08 | Quarto compilation (web, PDF, EPUB) | PENDING | 2 | ABC | P0.11, P6.02 |
| P6.09 | Versioned publication, human approval, last-good rollback | PENDING | 3 | ABC | P6.08, P6.07 |
| P6.10 | Qualification book on the 5-paper development subset | PENDING | 3 | ABC | P6.03, P6.04, P6.06, P6.09 |
| P6.11 | F08 Original figures in the generated book (numbered, captioned, cross-referenced; HTML, EPUB, PDF-ready) | PASSED | 1 | ABC | P2.13, P0.11 |
| P6.12 | Personalized detector book and edition checks | PENDING | 1 | ABC | P4.12, P6.11 |
| P6.13 | Scoped reviewed updates and rollback | PENDING | 1 | ABC | P6.12 |
| P6.14 | V2 Topic-independent living book compiler (concept table of contents from shared memory and GraphRAG) | PENDING | 2 | ABC | P4.17, P6.11 |
| P6.15 | Book maths: the papers' equations typeset in PDF and rendered as MathML, not printed as LaTeX source | PASSED | 1 | ABC | P3.16 |
| P6.16 | PB11 Dependency-aware summary and blog versions: section-level reuse on a new revision, history, rollback | PASSED | 1 | ABC | P4.14, P5.19 |
| P6.G | P6 qualification gate | PENDING | 1 | ABC | P6.01, P6.02, P6.03, P6.04, P6.05, P6.06, P6.07, P6.08, P6.09, P6.10, P5.G |
| P7.01 | Daily and weekly scheduling (durable) | READY | 2 | ABC | P1.03, P1.04 |
| P7.02 | MCP tool gateway | PENDING | 2 | ABC | P5.01 |
| P7.03 | FastAPI backend | PENDING | 2 | ABC | P4.05 |
| P7.04 | Research dashboard | PENDING | 2 | ABC | P7.03 |
| P7.05 | Book review interface | PENDING | 2 | ABC | P7.03, P6.09 |
| P7.06 | Backups and restoration | PENDING | 2 | ABC | P1.01 |
| P7.07 | Failure-injection tests | PENDING | 2 | ABC | P1.08, P6.09 |
| P7.08 | Operational replay (0 duplicate publications) | PENDING | 2 | ABC | P7.07 |
| P7.09 | Security audit | PENDING | 2 | ABC | P7.02, P7.03 |
| P7.10 | Release qualification | PENDING | 2 | ABC | P7.08, P7.09 |
| P7.11 | RIS Studio read-only dashboard (user-directed early slice of P7.03/P7.04) | REVIEW_REQUIRED | 1 | ABC | P0.01 |
| P7.12 | Paper blog: AI-written explainers with number checks (user-directed; slices of P5.01/P5.02) | REVIEW_REQUIRED | 1 | A | P0.07, P0.09, P7.11 |
| P7.13 | F04/F09 Visual paper blog with original figures beside the explanation, and reading modes | REVIEW_REQUIRED | 1 | ABC | P2.13, P7.12 |
| P7.14 | F05/F07 Figure explorer and multi-model visual comparison in RIS Studio | REVIEW_REQUIRED | 1 | ABC | P2.13, P7.11 |
| P7.15 | Living books research workspace and authenticated preferences | REVIEW_REQUIRED | 1 | ABC | P7.11 |
| P7.16 | V2 Multi-user authentication and scopes (global, team, personal) enforced on every query path | PASSED | 2 | ABC | P4.13 |
| P7.17 | V2 Single-flight shared analysis jobs on the durable controller (claim, leases, retries, recovery, progress) | REVIEW_REQUIRED | 2 | ABC | P1.03, P4.14 |
| P7.18 | V2 RIS Online: search-first research workspace with shared-knowledge indicators | REVIEW_REQUIRED ⚠ uncertain | 2 | ABC | P7.16, P1.15, P5.11 |
| P7.19 | V2 Docker Compose deployment (prepared for LAN and Tailscale; no public exposure without approval) | READY | 1 | ABC | P7.16 |
| P7.20 | V2 Milestone 1 acceptance: users A, B, C on an unseen topic; reuse without generation; measured cache and tokens | PASSED | 2 | ABC | P7.18, P7.17, P5.12, P4.15 |
| P7.21 | V2 Multi-user acceptance tests E-H (revision invalidation, isolation, crash recovery, backup and restore) | READY | 1 | ABC | P7.20 |
| P7.22 | V2 Generalization acceptance on six unseen research domains | PENDING | 1 | ABC | P7.20, P6.14 |
| P7.23 | V2 Token-optimization (T00-T07) and GraphRAG (G00-G07) experiments | PENDING | 1 | ABC | P7.20, P4.17, P2.18 |
| P7.24 | V2 One login: Research Workspace inside RIS Online (per-user preferences and books, private by default) | REVIEW_REQUIRED ⚠ uncertain | 1 | ABC | P7.16, P7.18 |
| P7.25 | V2 One package: Studio, search and Workspace in one app, one login, one command (ris up) | REVIEW_REQUIRED ⚠ uncertain | 1 | ABC | P7.24, P7.16 |
| P7.26 | PB12 Unified paper reader: summaries, blog, maths, figures, architecture, results, related, versions | PENDING | 1 | ABC | P7.25, P5.19 |
| P7.27 | PB13 Paper subscriptions: revision checks as bounded jobs on the existing durable controller | PASSED | 1 | ABC | P6.16 |
| P7.28 | PB14 Evaluation E00-E07: correctness proxies, coverage, maths, results, entailment, readability, tokens | PENDING | 1 | ABC | P5.21, P2.18 |
| P7.29 | PB15 Acceptance: three papers (vision, LLM, non-AI), S1-S3 and Blog V3, reuse by a second user, revision update | PENDING | 2 | ABC | P5.19, P5.21, P6.16, P7.26 |
| P7.30 | One scope-filtered Paper Blog library and five illustrated detector upgrades | REVIEW_REQUIRED ⚠ uncertain | 2 | ABC | - |
| P7.31 | Keep Studio figure and architecture explorers in sync with visible analyses | REVIEW_REQUIRED ⚠ uncertain | 2 | ABC | - |
| P7.32 | Native macOS RIS app with shared papers and architectures | REVIEW_REQUIRED ⚠ uncertain | 2 | ABC | - |
| P7.33 | Workspace sync across the shared catalog, feeds, follows and book jobs | REVIEW_REQUIRED ⚠ uncertain | 2 | ABC | - |
| P7.34 | Custom Book Generator choices and discoverable build controls | REVIEW_REQUIRED ⚠ uncertain | 2 | ABC | - |
| P7.35 | Gemini analysis for library book chapters from public evidence | REVIEW_REQUIRED ⚠ uncertain | 2 | ABC | - |
| P7.36 | Plan L acceptance: three papers, reuse without inference, fallback to Plan C, measured quality and speed | DEFERRED | 1 | ABC | P5.22, P5.19 |
| P7.37 | Plan L acceptance: three papers, reuse without inference, fallback to Plan C, measured quality and speed | PASSED | 1 | ABC | P5.24, P5.19 |
| P7.38 | Tailnet research gateway: remote mode with no Studio or engineer powers, /arch Netron and graph routes, proxy headers never local | PENDING | 1 | ABC | P7.25, P7.16 |
| P7.39 | launchd services, releases and rollback, Tailscale Serve (never Funnel) behind regression checks | PENDING | 1 | ABC | P7.38, P5.26 |
| P7.40 | Cross-device acceptance over the tailnet (TS09): library, figures, Netron, books, inference, denial | PENDING | 1 | ABC | P7.39 |
| P7.41 | Private research server and unified Plan C, Plan A and Plan L policies | VALIDATING ⚠ uncertain | 2 | ABC | - |
| P7.G | P7 qualification gate | PENDING | 1 | ABC | P7.01, P7.02, P7.03, P7.04, P7.05, P7.06, P7.07, P7.08, P7.09, P7.10, P6.G |
| P8.01 | Open Notebook integration | DEFERRED | 1 | ABC | - |
| P8.02 | Gemini Notebook / NotebookLM synchronization of published editions | DEFERRED | 1 | ABC | - |
| P8.03 | Research podcasts and audio overviews | DEFERRED | 1 | ABC | - |
| P8.04 | Advanced graph learning | DEFERRED | 1 | ABC | - |
| P8.05 | Neural Bellman-Ford experiments | DEFERRED | 1 | ABC | - |
| P8.06 | Hypothesis generation (explicitly labelled as hypotheses) | DEFERRED | 1 | ABC | - |
| P8.07 | Multiple research books | DEFERRED | 1 | ABC | - |
