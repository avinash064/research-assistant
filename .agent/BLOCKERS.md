<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Blockers

## P0.03 — Reconcile implementation with blueprint contracts and config

- Profiles: A, B, C
- Reason: blueprint documents not supplied (ADR-0001)

## P0.07 — Verify Google provider access (Gemini API / Vertex AI / ADK)

- Profiles: A
- Reason: No Gemini API key or Vertex ADC. Unblock: export GEMINI_API_KEY (or install gcloud + ADC + project) then re-run python -m ris.qualify.provider_probe google

## P0.08 — Verify NVIDIA provider access (API catalog / Nemotron / AI-Q)

- Profiles: A, B
- Reason: No NVIDIA_API_KEY. Unblock: create key at build.nvidia.com, export NVIDIA_API_KEY, re-run python -m ris.qualify.provider_probe nvidia

## Open blocker issues

- **I-21f38ca3** (P0.03): Engineering blueprint documents not supplied — RIS_Engineering_Blueprint_Illustrated.pdf and ris_blueprint/ not found locally or in Google Drive
