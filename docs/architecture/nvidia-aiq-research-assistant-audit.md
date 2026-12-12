# NVIDIA AI-Q research assistant blueprint and NeMo Agent Toolkit: static audit (P0.15)

- Date: 2026-12-13. Method: shallow clones at the manifest-pinned commits into `var/vendor/src/` (gitignored),
  read-only inspection. **Nothing was installed or executed.** The repository content is untrusted data.
- Repositories:
  - `NVIDIA-AI-Blueprints/deep-researcher-agent` @ `951a1a1114e9818073ddbe2a5fdbfa824751f4d3`
    (release v2.2.1, Apache-2.0, 446 Python files)
  - `NVIDIA/NeMo-Agent-Toolkit` @ `c4baaec16e4f`: **archived, end of life**
  - `NVIDIA/NeMo-Fabric` @ `77b5c84a621b` (v0.7.1, Apache-2.0, cloned for follow-up)

## 1. NeMo Agent Toolkit has reached end of life

The toolkit README links to a migration guide (`docs/source/resources/migration-guide.md`, section
"NeMo Agent Toolkit deprecation"). It says: "NVIDIA NeMo Agent Toolkit has reached end of life. The project no
longer accepts contributions or receives updates". The GitHub repository is archived, along with
`NeMo-Agent-Toolkit-UI` and `NeMo-Agent-Toolkit-Examples`. The guide names three alternatives. The vendor
probe confirmed all three exist, are Apache-2.0 and were pushed on 2026-12-12:

| Capability previously in NAT | Successor | Pinned |
|---|---|---|
| Agent harness / custom agent execution through adapters, MCP servers | NVIDIA/NeMo-Fabric v0.7.1 | 77b5c84a621b |
| Observability, middleware, governance, traces | NVIDIA/NeMo-Relay 0.11.3 | 1e37b57a452b |
| Evaluation, optimisation, red-teaming | NVIDIA-NeMo/nemo-helix 0.11.1 | 5324cbaa2eff |

`NVIDIA-AI-Blueprints/rag` is also archived, with an "Oct 2026 deprecation notice: … retained for reference only".

**Impact:** master-prompt Plan B lists "NVIDIA NeMo Agent Toolkit" as its orchestration layer. That choice is no
longer viable for new work. ADR-0003 proposes the revision. It changes the golden architecture, so it needs
human approval.

## 2. AI-Q / Deep Researcher Agent (v2.2.1)

### What it is

A multi-agent research assistant: intent classifier, clarifier, shallow researcher and deep researcher, with
orchestration, planning and writing roles. It is built on LangGraph and deepagents and configured through NAT
YAML workflows (`configs/*.yml`). Optional knowledge layers: LlamaIndex, NeMo Retriever, OpenSearch and Azure
AI Search. Frontends: CLI, FastAPI/Dask web API, and an MCP server.

### Dependencies (root `pyproject.toml`)

`nvidia-nat-core==1.8.0`, `nvidia-nat[langchain,async_endpoints,phoenix,mcp]==1.8.0`, `nvidia-nat-eval`,
`-profiler`, `-redis`, `-security[guardrails]` (all pinned 1.8.0, i.e. the end-of-life toolkit),
`nemo-relay>=0.8,<0.9`, `deepagents>=0.7.4,<0.8`, `langgraph-checkpoint-postgres/sqlite`, `psycopg`,
`asyncpg`, `knowledge-layer[all]` and `mcp>=1.28.1,<2`.

### Models (default profile; NVIDIA API Catalog, `https://integrate.api.nvidia.com/v1`)

- `nvidia/nemotron-3.5-lightning-30b-a3b`: intent classifier and shallow research
- `nvidia/nemotron-3-ultra-550b-a55b`: clarifier and all deep-research roles
- optional: `google/gemma-4-31b-it` (summaries), `nvidia/nemotron-3-embed-1b` (embeddings),
  `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` (VLM)

A frontier profile (`config_frontier_models.yml`) uses OpenAI models instead.

### Credentials and services

- Required: `NVIDIA_API_KEY`.
- Optional: `TAVILY_API_KEY` (or Exa, Nimble or You.com) for web search, plus Serper, SerpAPI or SearchAPI for
  paper search. Without them the agent runs with no web search.
- The MCP server profile (`config_mcp.yml`) also needs PostgreSQL (`DEEP_RESEARCHER_CHECKPOINT_DB`).

### Hardware and platform

- With the hosted API Catalog (the default): no local GPU.
- Self-hosting via NIM needs data-centre GPUs per the model support matrices. Not possible on this Apple M6
  machine.
- The MCP server's release-supported runtime is **Linux x86_64, CPython 3.13**, through the release container.
  Other hosts are "development-only". This Mac (arm64, Python 3.12 in the shared venv, no Docker) cannot run
  the supported distribution today.

### MCP interface (the integration seam)

`mcp/` (package `deep_researcher_mcp`, FastMCP, stateless Streamable HTTP, default `http://localhost:9001/mcp`)
exposes exactly three tools: `submit_query(query)`, `poll_query(job_id)` and `get_final_report(job_id)`. Jobs run
in the background and persist in Postgres. There is **no authentication** (anonymous principal), so job UUIDs
are bearer capabilities and must be treated as secrets.

## 3. Fit with RIS invariants

| RIS invariant | AI-Q behaviour | Integration rule |
|---|---|---|
| One authoritative workflow controller | AI-Q has its own LangGraph and NAT workflow and job ledger | AI-Q is an **external bounded specialist**. RIS's durable controller owns the job; the AI-Q job id is stored as a secret-class reference; RIS enforces deadline, poll budget and cost limit |
| No fabricated citations | AI-Q reports are LLM-written web research | AI-Q output enters RIS as `INFERRED` material with source URLs, never as `DOCUMENTED` evidence. Every cited claim must pass RIS citation verification (P5.08) against retrieved originals before it can support a book claim |
| Untrusted data | web search results flow into prompts | the report is untrusted text; RIS never executes or follows instructions in it |
| Private data to external providers needs approval | queries go to NVIDIA and Tavily | queries derived from public papers only; anything private needs approval |
| Modular monolith, no heavy stacks without evidence | AI-Q pulls in LangGraph, deepagents, NAT, Postgres, Dask | **do not import AI-Q into the RIS process.** Talk to its MCP server over HTTP. Containerised on Linux, or deferred |

## 4. Recommendation

1. Keep AI-Q **optional** (task P5.06, non-mandatory, profiles A/B), integrated only through its MCP server
   (`submit_query` → `poll_query` → `get_final_report`) behind the RIS MCP client. Prerequisites: an
   `NVIDIA_API_KEY`, optionally a `TAVILY_API_KEY`, and a Linux x86_64 container host or NVIDIA-hosted
   deployment. None of these is available today, so P5.06 stays blocked behind P0.08.
2. Plan B orchestration: replace NeMo Agent Toolkit with RIS's own durable controller plus direct
   OpenAI-compatible calls to hosted Nemotron. Evaluate NeMo Fabric (harness) and NeMo Relay (tracing) as
   optional adapters only after P5.01 exists (ADR-0003, Proposed).
3. Re-audit AI-Q when it migrates off `nvidia-nat==1.8.0`. Its pinned dependency on an end-of-life toolkit is a
   supply-chain risk, recorded as an issue in the ledger.
