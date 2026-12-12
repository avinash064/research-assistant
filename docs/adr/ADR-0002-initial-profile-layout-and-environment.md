# ADR-0002: Initial provider profile (Plan C), modular-monolith layout, environment and data placement

- Status: Accepted (agent decision within the master prompt's authority; reversible)
- Date: 2026-12-13
- Evidence: P0.04 environment capture (EV-ba70cc37a426), P0.07/P0.08/P0.14 probes (credentials absent)

## Decision

1. **Active profile: Plan C (minimal local).** No Google, NVIDIA or Hugging Face credentials are present, and
   neither gcloud, Docker nor Ollama is installed. Plan A/B tasks stay BLOCKED with explicit unblock steps.
   Component-level fallback applies (prompt §7): when a credential shows up, only the affected adapter is enabled,
   and the profile is not switched wholesale.
2. **Modular monolith, one Python package `ris`**, with the planes kept as separate subpackages:
   `memory` (engineering memory plane), `workflow` (control plane, durable controller), `sources` and `discovery`
   (execution: ingestion adapters), `artifacts` and `contracts` (persistence and evidence contracts),
   `providers` (provider adapters behind domain interfaces), `qualify` (probes and qualification).
   Later phases add `evidence`, `knowledge`, `retrieval`, `reasoning`, `books` and `publication`.
3. **Python environment:** the user's existing venv `../.venv-grounding` (CPython 3.12.16), per user instruction.
   RIS dependencies are added only when `uv pip install --dry-run` shows no change to existing packages.
   `uv.lock` records the resolved RIS dependency set for reproducibility.
4. **Data placement:** runtime data goes to `$RIS_DATA_DIR`, default `<repo>/var/` (gitignored, about 37 GiB
   free at P0). Large corpora can move to external storage by setting `RIS_DATA_DIR`. Engineering memory
   (`.agent/`) is committed.
5. **Accelerators:** Apple MPS is available (torch 2.8.0) and is the target for local embeddings in P4. There is
   no CUDA, so NIM self-hosting is impossible on this machine.

## Consequences

- Plan C must deliver ingestion, storage, search and existing book access without hosted reasoning. Advanced
  synthesis is deferred until a reasoning provider qualifies (P5).
- Sharing the venv with the Grounding DINO project couples the two dependency sets. Any RIS dependency that
  would change a shared package needs a new ADR.
