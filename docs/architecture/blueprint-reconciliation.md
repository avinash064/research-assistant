# Blueprint 1.0 reconciliation (P0.03)

- Blueprint: `docs/blueprint/RIS_Engineering_Blueprint_Illustrated.pdf`, "Design baseline 1.0", 12 December 2026,
  19 pages, SHA-256 `f65e6709645768af864d971572d26d78e4a8ddc19389d368c9f18bc809f2443c`. Supplied by the user on
  2026-12-13.
- Compared against: RIS `main` at the commit that adds this file, the Task Ledger graph
  `ris-v1-taskgraph-2026-12-13`, contracts `1.0.0-provisional`, and ADR-0001 to ADR-0004.
- Decisions taken here are recorded in [ADR-0005](../adr/ADR-0005-blueprint-1.0-design-baseline.md).
- Status: report complete. **Human sign-off is pending.** P0.03 needs `report` and `approval` evidence.

## 1. What was and was not supplied

The PDF contains the visual architecture (D-01 to D-05) and the full specification: Part I (system design), Part II
(implementation plan, tickets, evaluation, layout) and Part III (Plan A/B/C runbook). The master prompt also named
`ris_blueprint/README.md`, `docs/01-03`, `contracts/`, `config/` and `prompts/implementation-handoff.md`. Parts I–III
appear to correspond to `docs/01-03`. The other files were not supplied; a search of Downloads, Desktop and Documents
found nothing. Consequences:

- **Tool schemas.** §10 says "Tool schemas in contracts folder are application-level proposed contracts". That
  folder is missing, so MCP tool contracts will be derived from the §10 text in P7.02 and recorded as an ADR then.
- **Configuration.** Budget, retry and scope defaults are taken from the PDF text (runbook §3, §1 scope) rather than
  from config files.

## 2. Ticket mapping (blueprint → ledger)

The Task Ledger IDs stay authoritative. Blueprint ticket `Px.y` maps to ledger tasks as follows.
Gaps become new tasks (§4).

| Blueprint | Ledger tasks | State / note |
|---|---|---|
| P0.1 vendor inventory | P0.05, P0.15 | PASSED. The 24 pinned repositories include every blueprint reference: adk-recipes deep-search, AI-Q, NAT, Nemotron, Docling, Quarto, STORM, Open Notebook, paper-qa, tree-sitter, pdf-to-podcast and the MCP SDK. |
| P0.2 runtime, credentials | P0.04, P0.07, P0.08, P0.14 | PASSED. Quotas and billing are **not** verified, and Vertex AI is not enabled (D2). |
| P0.3 corpus + gold set | P0.09, **P0.16**, **P0.18** | 13 papers are frozen (5 dev, 8 held-out); the blueprint wants 30 papers and 5 repositories pinned at commits. The gold annotation set does not exist yet; it needs human annotators. |
| P0.4 orchestration baseline | P0.12, **P0.17** | P0.12 selected Plan C (deterministic). The ADK Deep Search vs AI-Q vs deterministic baseline has not run: it needs approval, and AI-Q supports only Linux x86_64. |
| P0 gate | P0.G | HF window query (P0.06 ✓), one model call (P0.08 ✓), parser smoke test (P0.10 ✓), Quarto sample build (P0.11 open), fallback for every failed probe (P0.12 ✓). |
| P1.1 skeleton, config, redaction | P0.01, P0.13, **P1.12** | pyproject, uv.lock, redaction and the env loader exist. Makefile, lint, type checks and a credential-free CI config are missing. |
| P1.2 artifact CAS + migrations | P1.01, **P1.12** | CAS PASSED. There is no `migrations/` directory: SQLite schemas are created in code. |
| P1.3 HF, arXiv, OpenAlex adapters | P1.04, P1.05, P1.06 | HF PASSED (raw HTTP, D1). arXiv and OpenAlex are pending. |
| P1.4 identity, backfill, replay fixtures | P1.02, P1.07, **P1.11** | Identity PASSED. The golden fixture (duplicate versions, empty selection, 429), backfill of the last 3 days and weekly replay are missing. |
| P1.5 durable controller, kill tests | P1.03, P1.08, **P1.10** | P1.03 passed against the interim criteria. Fencing, outbox, attempt records and kill-point tests are missing (§3.3). |
| P2.1 Evidence v1 | P0.13, P2.01, **P2.12** | Contract gaps listed in §3.4. |
| P2.2 Docling + LaTeX | P2.02, P2.03, P2.04 | Native PDF text and the Docling baseline exist (P0.10). |
| P2.3 quality routing, Nemotron Parse | P2.05, P2.11 | — |
| P2.4 evidence manifest, BibTeX, tests | P2.10 (BibTeX also P6) | — |
| P3.1–P3.4 code intelligence, sandbox | P3.01–P3.08 | P3.06 must use the blueprint alignment statuses (§3.5). |
| P4.1–P4.3 topics, graph, retrieval eval | P4.01–P4.10 | — |
| P4.4 ranking + diversity | **P4.11** | Missing from the graph. |
| P5.1–P5.4 providers, ADK, comparison, budgets | P5.01–P5.09 | The Gemini endpoint decision is open (D2). |
| P6.1–P6.4 book construction | P6.01–P6.10 | — |
| P7.1–P7.4 operations, release | P7.01–P7.10 | P7.01 must use Asia/Kolkata windows: daily 08:00 IST, weekly Monday 09:00 IST. |
| P8 extensions | P8.* (DEFERRED) | Notebook sync, audio and a second volume. Gemini Notebook: see D7. |

## 3. Discrepancies found

### 3.1 HF discovery call (blueprint §5, P1.3)

The blueprint prescribes `HfApi.list_daily_papers(date=..., sort='trending')` or `week=`.

- **Not available in our environment.** `huggingface_hub` 0.36.2 has no `list_daily_papers`. The shared venv cannot
  upgrade the hub, because `transformers` 4.57.1 in the parent project pins it. RIS calls the same endpoint
  (`/api/daily_papers`) over HTTP. Its contract is in `docs/experiments/hf-daily-papers-api-contract.md`.
- **`sort=trending` ignores the window.** Measured 2026-12-13: `date=2026-12-10`, `date=2026-11-02`, `week=2026-W49`
  and no window at all each return the **identical** 100 papers (ids digest `0441408c84`). Their HF dates span
  2019-06-14 to 2026-12-09.
- **Default ordering.** Without `sort`, `date=2026-12-10` returns that day's 68-paper selection ordered by upvotes.
  `sort=publishedAt` returned the same order.
- **Resolution.** Window snapshots and coverage use the date-, week- or month-scoped default listing. A trending list
  may be captured as a separate `hf_trending` observation; it never counts toward window coverage. The selection date
  (`period`), the paper's `publishedAt` and the fetch timestamp are stored separately: the 68 papers selected on
  2026-12-10 were published between 2026-11-26 and 2026-12-08.

### 3.2 Empty selections (blueprint §4 "empty ≠ failed", runbook matrix)

- **Behaviour is already aligned.** An empty first page is recorded as a snapshot, and `ris discover` exits 0 with
  coverage 0/0.
- **Two messages are wrong.** The comment in `src/ris/cli.py` says an empty snapshot is "never a pass". What it
  actually guards against is a missing snapshot, the F-cbf39cf7 stale-job case. The summary also does not flag
  `empty_selection`.
- **Resolution.** Fix both messages in P1.11 and add the empty-selection fixture.

### 3.3 Job controller and retries (§11, runbook §3–4, P1.5)

| Blueprint | Implemented | Resolution |
|---|---|---|
| States PENDING, RUNNING, SUCCEEDED, RETRY_WAIT, PARTIAL→REVIEW_REQUIRED, QUARANTINED, FAILED, CANCELLED | PENDING (a retry is PENDING with `not_before`), RUNNING, SUCCEEDED, FAILED, DEADLINE_EXCEEDED, CANCELLED | P1.10 |
| Lease + heartbeat + **fencing token** + unique result key | lease + heartbeat; no fencing token | P1.10 |
| Stage key = stage + input artifact hashes + config/model/schema version | caller-supplied idempotency key | P1.10 |
| `job_attempts`, cost recorded per attempt, transactional outbox | not implemented | P1.10 (outbox), P5.01 (cost) |
| 3 attempts; backoff 2 s / 8 s + jitter; Retry-After; defer if Retry-After exceeds the run window | HTTP: 5 attempts at 2/4/8/16 s, Retry-After capped at 300 s, no jitter. Jobs: 5 attempts, 30 s base, 1 h cap | P1.10 |
| Breaker opens after 5 consecutive transient failures **within 10 min**; half-open probe after 15 min; auth failures open until config is corrected | 5 consecutive failures (no window); 15 min cooldown; auth not distinguished | P1.10 |
| Kill-point drills: after artifact write, after DB commit, before enqueue | recovery tests exist (P1.08 pending); no kill-point matrix | P1.08 + P1.10 |
| Plan C SQLite in WAL mode, single writer | product DBs use the default rollback journal | P1.10. The Task Ledger stays on DELETE: it is MTPA state, tracked in Git (ADR-0002), not product data. |

### 3.4 Evidence and provenance contracts (§4, P2.1)

| Blueprint | Implemented | Resolution |
|---|---|---|
| Evidence ID = hash(artifact ref, locator, extractor version/config, normalized payload) | `ev:` + hash of paper key, version, artifact SHA, category, locator, content SHA, extractor provider + config hash | **Aligned** (a superset). |
| Page locator: one-based page, **normalized** bbox with **top-left origin** | 1-based page; bbox in PDF points, origin unspecified | P2.12. No stored evidence uses a bbox yet. |
| LaTeX locator includes the source archive hash | archive identified by `Evidence.artifact`, not by the locator | P2.12: add it to the locator so locators stand alone. |
| Code locator: repo URL, commit, POSIX path, lines, qualified symbol, content hash | all except content hash, which `Evidence.content_sha256` holds | Aligned through Evidence. |
| Trust levels: primary source, official implementation, third-party implementation, secondary analysis, generated hypothesis | `CodeLocator.provenance` (3 values) and `EpistemicStatus`; no evidence-level trust field | P2.12 |
| Result statuses: author-reported, statically inspected, locally smoke-tested, independently reproduced | AUTHOR_REPORTED_RESULT and INDEPENDENTLY_REPRODUCED only | P2.12 |
| Extraction confidence separate from claim confidence; no self-reported confidence | `calibration_ref` is required for any confidence | Aligned. |
| DiscoverySnapshot: provider, window, retrieved_at, raw hash, rank/votes | listing snapshots in CAS + `listing_snapshots`; records carry rank, upvotes and snapshot ref | Aligned. |

### 3.5 Alignment statuses (§7)

The blueprint's status sequence is CANDIDATE → LOCATOR_VERIFIED → SEMANTIC_REVIEWED → TESTED, with REJECTED as the
exit. No Alignment contract exists yet. P3.06 must use exactly these statuses. An execution claim requires TESTED plus
a test report.

### 3.6 Repository layout and CLI (§4 of Part II)

| Blueprint | RIS | Resolution (D4) |
|---|---|---|
| `src/ris/{domain,adapters,ingest,evidence,code,knowledge,reasoning,compiler,jobs,api,mcp}` | `contracts`, `sources` + `providers`, `discovery`, `extraction`, `workflow`, `artifacts`, `identity`, `memory`, `qualify` | Keep the existing names; new subsystems use the blueprint names (`code`, `knowledge`, `reasoning`, `compiler`, `api`, `mcp`). |
| `configs/{profiles,topics,policies}` | `config/{profiles,local}` | Keep `config/`; add `topics/` and `policies/` when needed. |
| `migrations/`, `tests/{unit,contract,integration,e2e,security}`, `eval/`, `books/`, `infra/`, Makefile | flat `tests/` with markers; no migrations, Makefile, eval or books yet | P1.12 (migrations, Makefile); `eval/` and `books/` arrive with P2–P6. |
| CLI `ris doctor`, `ris ingest --date/--week [--dry-run]`, `analyze`, `book`, `eval`, `release` | `ris discover hf`, `ris jobs`, `ris-mem` | P1.11 adds `ingest` and `doctor`; the rest come with their phases. |

### 3.7 Provider profiles

- **Plan A (D2).** The blueprint specifies Gemini via **Vertex AI** with a least-privilege service account. Verified
  today: a Gemini Developer API key (AI Studio, 40 models listed) and ADC with `cloud-platform` on project
  `primal-asset-452406-q7`. Vertex AI is not enabled and billing is unverified. Both endpoints use the same Google
  Gen AI SDK, so the P5.02 adapter takes the endpoint as configuration. **Open user decision.** Vertex AI needs
  billing and explicit authorization (§4 setup note). The AI Studio free tier allows Google to use submitted content,
  so sending private project data needs consent (§11).
- **Plan B (D3).** The blueprint lists "NAT / Nemotron; optionally AI-Q/NAT". The NeMo Agent Toolkit is archived
  (vendor audit), and in the blueprint NAT is optional anyway. Plan B's mandatory core is the hosted Nemotron
  reasoning adapter; a 1-token call was validated in P0.08. ADR-0003 is narrowed accordingly and still needs
  approval.
- **Plan C.** It matches the blueprint: Python state machine, SQLite, FTS5 (P4.05), local artifacts, Docling or
  native text. The runbook adds a rule for P6: if no model meets the quality gate, publish only a source index and
  human-reviewed notes.

### 3.8 Notebook workspace (D7)

The blueprint treats NotebookLM and Open Notebook as optional downstream sinks (L10, P8): "book correctness must not
depend on their availability". At the user's request, the Gemini Notebook MCP is connected (P0.14 PASSED) and its
adapter is planned (P5.10, Plan A only). ADR-0004 already makes the workspace non-authoritative, and every write
needs approval. No Plan C gate depends on it.

### 3.9 Scope and budget defaults to carry into config

- **Scope:** ≤30 discovered papers per day for analysis, ≤5 deep analyses per day, a 30-paper curated corpus,
  5 repositories and 10 chapters (Volume 01 outline in §9). These are configurable assumptions, not quotas.
- **Budgets:** $2/day and $20/month, reserved before each call. Per paper: at most 3 synthesis calls + 1 repair,
  60k input / 12k output tokens, 15 min. Research specialist: 1 job per gap with a 10-minute polling deadline.
  Concurrency: 1 for the local GPU, 2 for remote I/O (P5.01).
- **Storage:** 50 GB as the planning assumption (§5 runbook).

## 4. Tasks added to the ledger

| Task | Profiles | Gate | From |
|---|---|---|---|
| P0.16 Expand frozen corpus to 30 papers + 5 repositories pinned at commits | A, B, C | P0 | P0.3 |
| P0.17 Orchestration baseline: ADK Deep Search vs AI-Q vs deterministic runner | A, B | P0 (A/B only) | P0.4 |
| P0.18 Gold annotation set (100 claims, 100 alignments, 100 equations/cells, 50 queries, 100 topics) | A, B, C | optional for P0; consumed by P2–P4 evaluations | P0.3 |
| P1.10 Job controller blueprint conformance (§3.3) | A, B, C | P1 | P1.5, §11, runbook §3–4 |
| P1.11 Discovery fixtures, backfill, weekly replay, `ris ingest` / `ris doctor` | A, B, C | P1 | P1.4, Part II §4 |
| P1.12 Developer tooling: Makefile, ruff, mypy, migrations, credential-free CI | A, B, C | P1 | P1.1, P1.2 |
| P2.12 Evidence contract conformance (§3.4) | A, B, C | P2 | §4, P2.1 |
| P4.11 Two-stage ranking with MMR diversity and an exploration slot | A, B, C | P4 | §5, P4.4 |

## 5. Not changed

The invariants, the ledger authority, evidence-gated PASSED and the approval list all match the blueprint's
invariants (§1, §11). The `.agent/` memory layout is MTPA tooling outside the blueprint's scope.
