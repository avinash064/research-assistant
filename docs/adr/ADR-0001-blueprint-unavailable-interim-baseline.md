# ADR-0001: Blueprint documents unavailable; master prompt adopted as interim baseline

- Status: Accepted (interim; supersede once the blueprint is supplied)
- Date: 2026-12-13
- Task: P0.02 (audit), P0.03 (reconciliation, BLOCKED)

## Context

The master implementation prompt designates these documents as the architectural source of truth:
`RIS_Engineering_Blueprint_Illustrated.pdf`, `ris_blueprint/README.md`, `ris_blueprint/docs/01-03`,
`ris_blueprint/contracts/`, `ris_blueprint/config/` and `ris_blueprint/prompts/implementation-handoff.md`.

Searches on 2026-12-13 found none of them:

- the designated workspace `research assistant/`, which was empty when the session started;
- `~/Desktop`, `~/Downloads`, `~/Documents` (recursive name search) and macOS Spotlight (`mdfind`) for
  `RIS_Engineering_Blueprint*`, `ris_blueprint*` and "Research Intelligence Studio";
- the user's Google Drive (title and full-text search).

## Decision

1. The master implementation prompt (sections 1-26) is the interim architectural baseline. Its golden
   components, invariants, plane separation, phases, Plan A/B/C profiles and acceptance-gate targets are
   adopted verbatim (`.agent/ARCHITECTURE_INVARIANTS.md`, `src/ris/memory/task_graph_v1.py`).
2. Where the prompt defers to the blueprint, RIS derives a minimal provisional artifact from the prompt text
   and marks it provisional. This applies to the canonical evidence contract (prompt §14) and the qualification
   thresholds (prompt §21). Provisional contracts carry `schema_version` `1.0.0-provisional`.
3. Task P0.03 ("Reconcile implementation with blueprint contracts and config") stays BLOCKED until the
   documents are supplied. It is mandatory, so the P0 gate cannot pass before then. Tasks whose real
   dependencies are satisfied keep going; the dependency graph tracks real dependencies, not phase order.
4. Nothing attributed to the blueprint (field names, thresholds, diagrams, config keys) is invented. Gaps are
   recorded as `discrepancy` issues in the ledger.

## Consequences

- Provisional contracts may need a versioned migration once the blueprint arrives.
- The P0 qualification gate, and therefore the formal P1-P7 gates, stays open until P0.03 passes.
- Resolution: put the documents in `research assistant/blueprint/` (or tell the agent where they are), then
  claim P0.03.
