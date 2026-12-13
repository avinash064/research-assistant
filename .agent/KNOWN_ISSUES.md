<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Known issues, technical debt and discrepancies

## discrepancy

- **I-bd8dba0e** [open] (project) Plan B lists NeMo Agent Toolkit, which reached end of life. ADR-0003 proposed; needs human approval

## tech_debt

- **I-edf53d1d** [open] (P1.08) Workflow DB and ingest DB can diverge if one is lost. A SUCCEEDED hf_listing job is not re-run by idempotent submit even if its ingest rows are gone. Add a startup reconciliation (job result vs snapshot rows) in P1.08, or co-locate stores. Stale dev file var/workflow.sqlite left in place (removal needs the user).

## risk

- **I-6f7243d3** [open] (P5.06) AI-Q v2.2.1 pins nvidia-nat==1.8.0 (end-of-life toolkit). supply-chain risk; integrate only via its MCP server; re-audit on next AI-Q release
- **I-0863b399** [open] (P2.07) Docling found 0 formula items in RF-DETR (2511.09554v2). Manual inspection needed; may be inline-only math or a detection miss. Do not infer accuracy from counts.
- **I-1b9549ca** [open] (P0.14) Notebook ADC refresh token expires every 7 days (OAuth app in Testing). Re-run: gcloud auth application-default login --client-id-file=config/local/notebook-oauth-client.json --scopes=https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/notebook. Symptom: headersHelper/probe fails with adc_missing or invalid_grant. Permanent fix needs publishing the OAuth app (may need Google verification for the notebook scope). ADC quota project not set (cloudresourcemanager API disabled); RIS sends x-goog-user-project instead.
- **I-b3b662f9** [open] (P5.02L) Nemotron structured generation has no free-only billing confirmation. Gemini constrained extraction passed. No NVIDIA completion authorized under free-only scope. Offline fallback exercised.

## blocker

- **I-21f38ca3** [resolved] (P0.03) Engineering blueprint documents not supplied. RIS_Engineering_Blueprint_Illustrated.pdf and ris_blueprint/ not found locally or in Google Drive — resolved 2026-12-13T19:34:11.258295Z: Blueprint PDF supplied and hash verified. ADR-0005 adopts it, with missing companion files and sign-off tracked separately in the P0.03 reconciliation.

