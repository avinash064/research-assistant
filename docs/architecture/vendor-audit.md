# Vendor audit (P0.05)

Generated from `vendor/manifest.json` (probe run 2026-12-12T21:52:51.811317Z; `python -m ris.qualify.vendor_probe`). `Pinned` is the default-branch HEAD at probe time. `Role` and `constraints` are RIS's proposed usage. No vendor component has been integrated yet (validation status: metadata-verified).

| Repository | Status | License | Pinned | Release | Profiles | Role |
|---|---|---|---|---|---|---|
| [google/adk-python](https://github.com/google/adk-python) | verified | Apache-2.0 | `1ae8dd33ed91` | v2.16.1 | A | bounded reasoning workflows under the durable controller |
| [google/adk-recipes](https://github.com/google/adk-recipes) | verified | Apache-2.0 | `c96d72207052` | - | A | reference patterns only |
| [googleapis/python-genai](https://github.com/googleapis/python-genai) | verified | Apache-2.0 | `ea7aaf659be3` | v3.9.0 | A | Gemini API / Vertex AI client (Google Gen AI SDK) |
| [NVIDIA-AI-Blueprints/deep-researcher-agent](https://github.com/NVIDIA-AI-Blueprints/deep-researcher-agent) | verified | Apache-2.0 | `951a1a1114e9` | v2.2.1 | A,B | AI-Q research assistant blueprint: optional bounded research specialist |
| [NVIDIA-AI-Blueprints/rag](https://github.com/NVIDIA-AI-Blueprints/rag) | archived | Apache-2.0 | `7406dc7dedd6` | v2.6.2 | B | reference RAG pipeline (ingestion/retrieval patterns) |
| [NVIDIA/NeMo-Agent-Toolkit](https://github.com/NVIDIA/NeMo-Agent-Toolkit) | archived | Apache-2.0 | `c4baaec16e4f` | v1.10.0 | B | agent/tool orchestration library for Plan B specialists |
| [NVIDIA/NeMo-Fabric](https://github.com/NVIDIA/NeMo-Fabric) | verified | Apache-2.0 | `77b5c84a621b` | v0.7.1 | B | candidate successor: agent harness / custom agent execution via adapters |
| [NVIDIA/NeMo-Relay](https://github.com/NVIDIA/NeMo-Relay) | verified | Apache-2.0 | `1e37b57a452b` | 0.11.3 | B | candidate successor: agent observability, middleware, governance |
| [NVIDIA-NeMo/nemo-helix](https://github.com/NVIDIA-NeMo/nemo-helix) | verified | Apache-2.0 | `5324cbaa2eff` | 0.11.1 | B | candidate successor: agent evaluation, optimization, hardening |
| [NVIDIA/NeMo-Retriever](https://github.com/NVIDIA/NeMo-Retriever) | verified | Apache-2.0 | `6ed6631f7847` | 26.8.2 | B | extraction/embedding/reranking microservices (Plan B retrieval) |
| [NVIDIA-AI-Blueprints/pdf-to-podcast](https://github.com/NVIDIA-AI-Blueprints/pdf-to-podcast) | verified | Apache-2.0 | `12fed50e9071` | 1.0.0 | B | audio overview reference (P8) |
| [NVIDIA-NeMo/Nemotron](https://github.com/NVIDIA-NeMo/Nemotron) | verified | Apache-2.0 | `7d366d8be421` | v0.2.0 | B | Nemotron model family recipes and cards |
| [lfnovo/open-notebook](https://github.com/lfnovo/open-notebook) | verified | MIT | `214788ab6673` | v1.16.0 | A,B | NotebookLM-style research workspace (P8.01) |
| [Future-House/paper-qa](https://github.com/Future-House/paper-qa) | verified | Apache-2.0 | `c692d0dfeac4` | v2026.08.12 | A,B,C | citation-grounded QA reference design |
| [stanford-oval/storm](https://github.com/stanford-oval/storm) | verified | MIT | `fb951af7744d` | v1.1.0 | A,B,C | outline-driven long-form synthesis reference |
| [docling-project/docling](https://github.com/docling-project/docling) | verified | MIT | `8020a63ab69d` | v2.158.0 | A,B,C | document conversion (PDF layout, tables, equations) |
| [opendatalab/MinerU](https://github.com/opendatalab/MinerU) | verified | NOASSERTION | `c5a9bf07cb16` | mineru-4.4.5-released | A,B,C | alternative PDF extraction (fallback candidate) |
| [grobidOrg/grobid](https://github.com/grobidOrg/grobid) | verified | Apache-2.0 | `23b71ba2cfda` | 0.9.1 | A,B,C | bibliographic/reference extraction service |
| [tree-sitter/tree-sitter](https://github.com/tree-sitter/tree-sitter) | verified | MIT | `e7d9f6d4d227` | v0.27.2 | A,B,C | multi-language parsing for repository intelligence |
| [qdrant/qdrant](https://github.com/qdrant/qdrant) | verified | Apache-2.0 | `9195906acdca` | v1.20.3 | A | optional vector projection |
| [modelcontextprotocol/python-sdk](https://github.com/modelcontextprotocol/python-sdk) | verified | MIT | `51a5962b1e24` | v2.3.0 | A,B,C | MCP tool gateway and MCP clients |
| [jupyter-book/jupyter-book](https://github.com/jupyter-book/jupyter-book) | verified | BSD-3-Clause | `580c5fcc2029` | v2.2.0 | A,B,C | alternative publishing backend |
| [quarto-dev/quarto-cli](https://github.com/quarto-dev/quarto-cli) | verified | NOASSERTION | `3884a5a2af5e` | v1.11.9 | A,B,C | canonical book publishing backend |
| [huggingface/huggingface_hub](https://github.com/huggingface/huggingface_hub) | verified | Apache-2.0 | `05091b94e5b7` | v2.7.0 | A,B,C | HF Hub client |

## Documentation reachability

| URL | HTTP |
|---|---|
| https://google.github.io/adk-docs/ | 200 |
| https://ai.google.dev/gemini-api/docs | 200 |
| https://cloud.google.com/vertex-ai/generative-ai/docs | 200 |
| https://cloud.google.com/document-ai/docs | 200 |
| https://quarto.org/docs/books/ | 200 |
| https://docs.nvidia.com/nim/ | 200 |
| https://build.nvidia.com/ | 200 |

## Findings requiring action

1. **NVIDIA/NeMo-Agent-Toolkit is archived (end of life).** It was Plan B's orchestration layer. ADR-0003
   (Proposed) asks for human approval of the revision. See `nvidia-aiq-research-assistant-audit.md`.
2. **NVIDIA-AI-Blueprints/rag is archived** (Oct 2026 notice: reference only). Do not adopt it.
3. **Licenses needing manual review:** `opendatalab/MinerU` and `quarto-dev/quarto-cli` report `NOASSERTION`
   (custom or multi-license files). MinerU is a fallback candidate only. Quarto is used as an external binary
   and never redistributed; confirm before bundling.
4. The NotebookLM / Gemini Notebook integration has no public repository. It is reached through the remote MCP
   endpoint `https://notebook.googleapis.com/mcp` (P0.14, ADR-0004).
5. Docling is MIT. Installing it into the shared venv must not change packages the Grounding DINO work depends
   on (P0.10).
