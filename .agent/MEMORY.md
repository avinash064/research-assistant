<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# RIS engineering memory (index)

Authoritative state: `.agent/ledger/tasks.sqlite` (append-only mirror `events.jsonl`).
Policy: `.agent/AGENTS.md`, `.agent/ARCHITECTURE_INVARIANTS.md`. Resume: `.agent/HANDOFF.md`.

- Active profile: Plan C
- Current phase: P0

## Architecture decisions

- **ADR-0001** [Accepted-interim] Blueprint documents unavailable; master prompt adopted as interim baseline — `docs/adr/ADR-0001-blueprint-unavailable-interim-baseline.md`. P0.03 BLOCKED until blueprint supplied; provisional contracts 1.0.0-provisional
- **ADR-0002** [Accepted] Initial profile Plan C, modular-monolith layout, shared venv, data placement — `docs/adr/ADR-0002-initial-profile-layout-and-environment.md`. Plan C active; ../.venv-grounding; RIS_DATA_DIR=var/
- **ADR-0003** [Proposed-needs-approval] Plan B orchestration after NeMo Agent Toolkit end of life — `docs/adr/ADR-0003-plan-b-nemo-agent-toolkit-eol.md`. drop NAT from Plan B; RIS controller + hosted Nemotron; Fabric/Relay/Helix candidates
- **ADR-0004** [Accepted-user-directed] Gemini Notebook remote MCP as Plan A research workspace — `docs/adr/ADR-0004-gemini-notebook-mcp-workspace.md`. .mcp.json headersHelper mints ADC token; write tools approval-gated; P0.14 blocked on gcloud
- **ADR-0005** [accepted-for-engineering; D2 open; P0.03 sign-off pending] Adopt RIS Engineering Blueprint 1.0 as the design baseline — `docs/adr/ADR-0005-blueprint-1.0-design-baseline.md`. Blueprint 1.0 supersedes ADR-0001; HF window listings without trending sort; gaps added as P0.16-P0.18, P1.10-P1.12, P2.12, P4.11
- **ADR-0006** [Accepted for development] Local workspace and isolated draft editions — `docs/adr/ADR-0006-living-books.md`. Separate preference data, derived graph, shared controller, no automatic publication.
- **ADR-0007** [accepted] Shared scientific memory on PostgreSQL with pgvector (RIS V2) — `docs/adr/ADR-0007-v2-shared-scientific-memory.md`. One canonical PostgreSQL+pgvector database for V2 shared memory; CAS keeps bytes; ledger stays SQLite; one workflow controller; license-based e-print retention; scope filters on every query path

## Recorded facts

- `active_profile`: C
- `credentials_needed`: {"P0.07": "GEMINI_API_KEY (or gcloud ADC + project)", "P0.08": "NVIDIA_API_KEY (+ approval for 1-token validation call)", "P0.11": "Quarto install", "P0.14": "gcloud + ADC notebook scope + RIS_NOTEBOOK_PROJECT"}
- `docling`: {"baseline": "docs/experiments/parser-baseline-v1.md", "install": "additive to ../.venv-grounding (63 packages, no existing package changed)", "version": "2.158.0"}
- `environment`: {"accelerators": "MPS available (torch 2.8.0 smoke ok); no CUDA", "disk_free_gib": 36.8, "evidence": "EV-ba70cc37a426", "hardware": "Apple M6, 12 logical cores, 32 GiB unified memory", "missing_tools": ["quarto", "pandoc", "gcloud", "docker", "ollama", "LaTeX"], "provider_credentials": "none present (Google, NVIDIA, HF)", "python": "3.12.16 in shared ../.venv-grounding", "sqlite": "3.54.1 with FTS …
- `gcloud`: {"adc": "own Desktop OAuth client (config/local/notebook-oauth-client.json, gitignored, mode 600); scopes cloud-platform+notebook; Testing mode => 7-day refresh", "adc_quota_project": "not set (cloudresourcemanager disabled); x-goog-user-project header used", "installed": true, "notebook_api": "enabled", "path": "/opt/homebrew/bin/gcloud", "project": "primal-asset-452406-q7", "user_auth": "persona …
- `gemini_api`: {"data_policy": "free tier: Google may use submitted content; require approval before sending private project data", "evidence": "EV-5dbac0d72693", "key": "GEMINI_API_KEY in .env (AI Studio auth key, AQ. format)", "spend": "none (listing only)", "verified": "models.list HTTP 200"}
- `gemini_dev_tooling`: {"docs_mcp": {"auth": "none", "name": "gemini-api-docs", "scope": "project .mcp.json", "tools": ["gemini_search_docs", "gemini_get_doc"], "url": "https://gemini-api-docs-mcp.dev", "verified": "initialize + tools/list HTTP 200"}, "markdown_reference": "curl -H \"Accept: text/markdown\" https://aistudio.google.com/api-reference/interactions-api (HTTP 200 text/markdown)", "node": "not installed; npx  …
- `hf_token`: {"present": true, "role": "fineGrained", "source": ".env (gitignored, mode 600)", "unblocks": "none of the blocked tasks; improves HF Hub access", "verified": "whoami-v2 OK 2026-12-13"}
- `notebook_mcp`: {"catalogue_sha256": "0f73b93e3f84733bba77f23de7875a9e9c5d36cdc2311bcaafa8cc3254c53988", "endpoint": "https://notebook.googleapis.com/mcp", "evidence": "EV-47396f629f29", "tools_read": ["get_notebook", "get_source", "list_notebooks", "list_sources", "read_source_content"], "tools_write_gated": ["create_notebook", "create_source", "update_notebook", "upload_source"], "verified_utc": "2026-12-12T22: …
- `nvidia_api`: {"catalogue_models": 33, "evidence": "EV-f17816368112", "key": "NVIDIA_API_KEY in .env (build.nvidia.com)", "spend": "1 output token (user-approved)", "verified": "1-token chat completion accepted by nvidia/nemotron-3.5-lightning-30b-a3b"}
- `report.maturity.v2`: docs/reports/2026-12-14-progress-and-architecture-maturity.md updated with the V2 checkpoint at 6e7a830; figures from python -m ris.reports.figures
