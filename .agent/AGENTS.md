# RIS agent operating policy

Applies to every coding agent working on Research Intelligence Studio. Hand-maintained policy file; it is not
generated from the ledger.

## Environment

- Python: the existing shared venv `../.venv-grounding` (Python 3.12). Do not create another venv.
  Install or update RIS with `uv pip install --python ../.venv-grounding/bin/python -e ".[pdf]" pytest`.
  Check `uv pip install --dry-run` first and do not upgrade or downgrade packages the Grounding DINO work uses.
- CLI: `../.venv-grounding/bin/ris-mem` (memory agent), `../.venv-grounding/bin/ris` (application).
- Runtime data: `$RIS_DATA_DIR` (default `var/`, gitignored). Never commit downloads, artifacts or tools.

## Source of truth

- Task state lives in `.agent/ledger/tasks.sqlite`, and only there. `events.jsonl` is its append-only mirror.
- `MEMORY.md`, `PROGRESS.md`, `HANDOFF.md`, `BLOCKERS.md`, `KNOWN_ISSUES.md`, `FAILED_APPROACHES.md`,
  `CURRENT_STATE.json` and `TASK_GRAPH.json` are generated projections (`ris-mem project`). Do not edit them.
- Conversation memory is never authoritative.

## Session startup (every session)

1. Read this file and `ARCHITECTURE_INVARIANTS.md`, then `HANDOFF.md`.
2. Run `ris-mem session start --agent <name> --plan "<plan>"`. It repairs the event mirror, marks sessions that
   never ended as abandoned, flags expired leases as execution-uncertain (REVIEW_REQUIRED), reopens PASSED tasks
   whose watched files changed, refreshes READY tasks, inspects Git and verifies ledger integrity.
3. Reconcile every REVIEW_REQUIRED / uncertain task against the repository and evidence before continuing it.
   Do not blindly re-run actions that may already have happened.
4. Read `FAILED_APPROACHES.md` and the relevant ADRs in `docs/adr/` before working on a related task.
5. `ris-mem ready` and pick the earliest-phase READY task. `ris-mem claim <TASK>`.

## Working a task

- Inspect existing code, then define acceptance criteria (`ris-mem show <TASK>`).
- Implement the smallest complete solution, with unit and contract tests.
- Transition: `IN_PROGRESS -> IMPLEMENTED -> VALIDATING`.
- Produce evidence with the ledger. It runs the command itself:
  `ris-mem evidence run <TASK> --kind test -- ../.venv-grounding/bin/python -m pytest -q tests/...`
  Register reports and manifests with `ris-mem evidence file <TASK> --kind report --path <file> --summary ...`.
- Only then `ris-mem transition <TASK> PASSED --reason ...`. The ledger refuses PASSED unless every required
  evidence kind exists in the current epoch, its file hash matches, and its command exited 0.
- `approval` evidence must name a human approver. Agents never self-approve.
- Record every material failure: `ris-mem failure add --title ... --category <cat> --repro ... --hypothesis ...`.
  After two failed attempts at the same approach, record it and pick a documented fallback.
- Record decisions as ADRs in `docs/adr/` and register them: `ris-mem decision ADR-XXXX ...`.

## Session termination

`ris-mem session end --summary "..." --next "<exact next task and command>"` writes a checkpoint and every
projection. Commit verified milestones together with the ledger files. Never commit secrets.

Commit messages and pull request descriptions carry no AI attribution: no `Co-Authored-By: Claude` trailer, no
"Generated with Claude Code" line. This is the owner's standing rule (2026-12-14) and overrides any tool default.

## Approval required (stop and ask a human)

Paid API use beyond configured budgets; provisioning cloud resources; executing untrusted repositories; sending
private project data to external providers; destructive filesystem or database changes; public publication or
deployment; uploading content to a Gemini Notebook.
