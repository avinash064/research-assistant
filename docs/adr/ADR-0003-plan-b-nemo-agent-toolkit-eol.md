# ADR-0003: Plan B orchestration after NeMo Agent Toolkit end of life

- Status: **Proposed. Requires human approval.** Blueprint 1.0 (ADR-0005 D3) lists NAT and AI-Q as *optional*
  in Plan B and hosted Nemotron as its core. Dropping NAT therefore narrows the profile but does not change it.
  Nemotron access was verified in P0.08.
- Date: 2026-12-13
- Evidence: P0.05 vendor probe (`vendor/manifest.json`), P0.15 audit
  (`docs/architecture/nvidia-aiq-research-assistant-audit.md`)

## Context

Master-prompt Plan B ("NVIDIA-first") specifies NVIDIA NeMo Agent Toolkit, NVIDIA AI-Q, hosted Nemotron, NeMo
Retriever, PostgreSQL, an NVIDIA-compatible retrieval adapter, Open Notebook and Quarto. On 2026-12-13 the live
vendor probe found `NVIDIA/NeMo-Agent-Toolkit` archived, with an end-of-life notice naming NeMo Fabric, NeMo Relay
and NeMo Helix as alternatives. `NVIDIA-AI-Blueprints/rag` is archived as reference-only. AI-Q v2.2.1 still pins
`nvidia-nat==1.8.0`.

## Decision (proposed)

1. Plan B keeps RIS's durable controller as the only workflow authority, as in every profile.
2. Remove NeMo Agent Toolkit from Plan B. Plan B reasoning calls hosted Nemotron through the provider-independent
   reasoning interface (P5.01) and the OpenAI-compatible NVIDIA API Catalog endpoint (P5.03).
3. Candidate optional adapters, evaluated after P5.01 and not adopted yet: NeMo Fabric (harness for bounded
   agent runs), NeMo Relay (tracing exporter into RIS observability) and NeMo Helix (offline evaluation of
   reasoning quality). Each needs its own ADR and qualification evidence before adoption.
4. AI-Q stays an optional bounded specialist, reached only through its MCP server (P5.06), as described in the
   audit.
5. NeMo Retriever stays the Plan B extraction/embedding candidate (repository active, Apache-2.0). The archived
   RAG blueprint is reference-only.

## Consequences

- Plan B no longer depends on an unmaintained library. Its orchestration matches Plan A and Plan C, which makes
  the P5.09 comparative evaluation cleaner.
- If approval is withheld, Plan B tasks that depend on NAT stay BLOCKED. The decision does not affect Plan C (the
  active profile).
