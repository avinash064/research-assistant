<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Known issues, technical debt and discrepancies

## discrepancy

- **I-bd8dba0e** [open] (project) Plan B lists NeMo Agent Toolkit, which reached end of life. ADR-0003 proposed; needs human approval
- **I-c009e5bb** [open] (P2.16) Session start abandoned a concurrent agent's session; P2.16 claim misattributed. 1) ris-mem session start marks every active session abandoned (session.py startup step 2): at 19:54:26Z the claude-code start abandoned codex session S-20261214T185748Z-e9ec3e, which still had uncommitted work. Codex should start a new session. The protocol needs lease-aware concurrent sessions. 2) A claude-code script then took the first session id in the startup output and recorded a claim of P2.16 and three evidence records (events 1375-1379) under the codex session id. The runs are genuine (tests 2 passed; live parse ok) but misattributed. The P2.16 lease (until 23:54:26Z) is left to expire rather than acting under the codex id again; P2.16 and P2.17 are to be re-validated under a claude-code session after that.

## tech_debt

- **I-edf53d1d** [open] (P1.08) Workflow DB and ingest DB can diverge if one is lost. A SUCCEEDED hf_listing job is not re-run by idempotent submit even if its ingest rows are gone. Add a startup reconciliation (job result vs snapshot rows) in P1.08, or co-locate stores. Stale dev file var/workflow.sqlite left in place (removal needs the user).

## risk

- **I-6f7243d3** [open] (P5.06) AI-Q v2.2.1 pins nvidia-nat==1.8.0 (end-of-life toolkit). supply-chain risk; integrate only via its MCP server; re-audit on next AI-Q release
- **I-0863b399** [open] (P2.07) Docling found 0 formula items in RF-DETR (2511.09554v2). Manual inspection needed; may be inline-only math or a detection miss. Do not infer accuracy from counts.
- **I-1b9549ca** [open] (P0.14) Notebook ADC refresh token expires every 7 days (OAuth app in Testing). Re-run: gcloud auth application-default login --client-id-file=config/local/notebook-oauth-client.json --scopes=https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/notebook. Symptom: headersHelper/probe fails with adc_missing or invalid_grant. Permanent fix needs publishing the OAuth app (may need Google verification for the notebook scope). ADC quota project not set (cloudresourcemanager API disabled); RIS sends x-goog-user-project instead.
- **I-b3b662f9** [open] (P5.02L) Nemotron structured generation has no free-only billing confirmation. Gemini constrained extraction passed. No NVIDIA completion authorized under free-only scope. Offline fallback exercised.
- **I-1551d56f** [open] (P7.25) P7.24/P7.25/P7.26 re-validation waits for the other session's workspace and Studio changes. At a11727e with uncommitted changes of session S-20261214T185748Z-e9ec3e (src/ris/living/workspace.js, workspace.py, reader.py, online/workspace_store.py, book_analysis.py): live checks fail on the Studio overview text and the workspace feed ('398 papers'). The reader's own evidence passed (tests and live run on two papers). Re-run after that session commits: P7.24 test+probe, P7.25 test+probe (tests/test_workspace_online.py -k one_package_in_browser; tests/test_living_corpus.py -k workspace_in_browser), then pass P7.26. The avinash password in the chat no longer matches; use an engineer test account.
- **I-fef1e5ba** [open] (P7.18) P7.18 acceptance probe blocked by arXiv API rate limiting (HTTP 429). 2026-12-16: ris.online.acceptance 'spiking neural networks for event camera vision' timed out (120 s) on the first analyze of an unseen paper; its newest arXiv revision is looked up live and export.arxiv.org answered 429 after 15.8 s. Tests pass (31). Retry the probe with a fresh topic once arXiv stops rate limiting; P7.24 (evidence recorded, passing), P7.25, P7.38, P7.39 (test and probe evidence recorded, all exit 0) and P7.40 wait on it.

## blocker

- **I-21f38ca3** [resolved] (P0.03) Engineering blueprint documents not supplied. RIS_Engineering_Blueprint_Illustrated.pdf and ris_blueprint/ not found locally or in Google Drive — resolved 2026-12-13T19:34:11.258295Z: Blueprint PDF supplied and hash verified. ADR-0005 adopts it, with missing companion files and sign-off tracked separately in the P0.03 reconciliation.

