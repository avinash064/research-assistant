# ADR-0005: Adopt RIS Engineering Blueprint 1.0 as the design baseline

- Status: Accepted for engineering (D1, D4–D7). D2 is an open user decision. D3 defers to ADR-0003 (Proposed).
  P0.03 sign-off is pending.
- Date: 2026-12-13
- Supersedes: ADR-0001 (interim baseline)
- Tasks: P0.03, plus new tasks P0.16–P0.18, P1.10–P1.12, P2.12, P4.11
- Evidence: [blueprint reconciliation](../architecture/blueprint-reconciliation.md); blueprint PDF SHA-256
  `f65e6709645768af864d971572d26d78e4a8ddc19389d368c9f18bc809f2443c`

## Context

The user supplied `RIS_Engineering_Blueprint_Illustrated.pdf` (Design baseline 1.0, 12 December 2026), which
ADR-0001 was waiting for. It contains the architecture (Part I), the implementation plan and evaluation gates
(Part II) and the Plan A/B/C runbook (Part III). The companion `contracts/`, `config/` and `prompts/` files were not
supplied.

## Decisions

- **D0. Baseline.** The blueprint replaces the master prompt as the source of truth for architecture, contracts,
  gates and defaults. Ledger task IDs stay authoritative, and the reconciliation maps blueprint tickets onto them.
  Gaps become new ledger tasks rather than silent edits to passed tasks. P1.03 passed against the interim criteria;
  the blueprint's further requirements are tracked in P1.10.
- **D1. HF discovery.** Keep the HTTP adapter for `/api/daily_papers` because `huggingface_hub` 0.36.2 lacks
  `list_daily_papers` and the shared venv must not upgrade it. Do **not** use `sort=trending` for window snapshots:
  measurement showed it ignores `date` and `week`. A trending list may be stored as a separate observation that never
  counts toward window coverage.
- **D2. Plan A Gemini endpoint (open).** The blueprint specifies Vertex AI with a least-privilege service account.
  The verified path is a Gemini Developer API key. The adapter treats the endpoint as configuration. Choosing
  Vertex AI requires the user to authorize billing; choosing the API key requires consent before private data is
  sent on the free tier.
- **D3. Plan B.** NAT is optional in the blueprint and archived upstream. Plan B's mandatory core is the hosted
  Nemotron adapter, and AI-Q stays an optional bounded specialist. See ADR-0003.
- **D4. Layout and CLI.** Keep the existing package names; new subsystems take the blueprint names. Keep `config/`.
  Add `ris ingest` and `ris doctor` (P1.11) and the other CLI verbs with their phases.
- **D5. Defaults.** Retry, breaker, budget, scope and scheduler defaults come from the blueprint text (runbook §3,
  Part I §1, P7.1) and are implemented in P1.10, P5.01 and P7.01.
- **D6. ADR numbering.** The blueprint's "ADR-001 through ADR-006" (P0.4) are not enumerated. RIS continues its own
  sequence, and the P0.4 baseline outcome (P0.17) will be recorded as the next ADR.
- **D7. Notebook.** The blueprint makes NotebookLM an optional downstream sink. The user-directed Gemini Notebook
  integration (ADR-0004) remains Plan A-only, approval-gated and non-authoritative. No Plan C gate depends on it.

## Consequences

- P0 now also requires P0.16 (a 30-paper, 5-repository corpus), and P0.17 for profiles A and B. P1 gains P1.10–P1.12,
  P2 gains P2.12 and P4 gains P4.11. Verified progress percentages fall because the denominators grow.
- The open user decisions are D2 (Vertex AI vs API key), ADR-0003 (Plan B), P0.03 sign-off, and approval to run vendor
  orchestration baselines (P0.17).
