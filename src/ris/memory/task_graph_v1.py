"""RIS V1 task dependency graph (seed for the Task Ledger).

Derived from the master implementation prompt (sections 4-21) because the
engineering blueprint documents were not available at P0 (see ADR-0001).
Seeding is idempotent: tasks already in the ledger are never modified here;
changes to existing tasks must go through ledger events.

Conventions
* ``profiles``: execution profiles a task applies to (A hybrid, B NVIDIA-first, C local).
* ``Px.G``: phase gate; depends on the phase's mandatory all-profile tasks and the
  previous gate. Profile-specific tasks are enforced by ``gate_status``.
* ``required_evidence``: kinds the Task Ledger demands before PASSED.
"""

from __future__ import annotations

ALL = ["A", "B", "C"]
_tasks: list[dict] = []


def T(task_id, title, *, deps=(), ev=("test",), w=2.0, profiles=ALL, mandatory=True, role="",
      acceptance=(), watch=(), initial=None, desc=""):
    t = {
        "task_id": task_id, "phase_id": task_id.split(".")[0], "title": title, "description": desc,
        "owner_role": role, "weight": w, "profiles": list(profiles), "mandatory": mandatory,
        "depends_on": list(deps), "required_evidence": list(ev), "acceptance": list(acceptance),
        "watch_paths": list(watch),
    }
    if initial:
        t["initial_state"] = initial
    _tasks.append(t)


# --------------------------------------------------------------------------- P0
T("P0.01", "Initialize engineering memory and Task Ledger (MTPA)", w=3, role="Memory and Task Progress Agent",
  acceptance=["SQLite ledger with append-only events mirrored to events.jsonl",
              "state machine rejects illegal transitions; PASSED requires fresh, hash-verified evidence",
              "leases, expired-lease uncertainty, drift detection, projections, session protocols",
              "unit tests pass"],
  watch=["src/ris/memory/*", "src/ris/common/*", "tests/test_memory*.py"])
T("P0.02", "Audit workspace and supplied blueprint", deps=["P0.01"], ev=["report"], w=1, role="System Architect",
  acceptance=["inventory of supplied documents with hashes", "discrepancies recorded as ADR/issues"])
T("P0.03", "Reconcile implementation with blueprint contracts and config", deps=["P0.02"], ev=["report", "approval"],
  w=2, role="System Architect",
  acceptance=["every blueprint contract mapped to a canonical model or an ADR", "human sign-off"],
  desc="Blocked until RIS_Engineering_Blueprint_Illustrated.pdf and ris_blueprint/ are supplied.")
T("P0.04", "Inspect hardware and runtime", deps=["P0.01"], ev=["environment"], w=1, role="Research Infrastructure Engineer",
  acceptance=["CPU/GPU/MPS, memory, disk, OS, Python, tools and dependency versions captured without secrets"])
T("P0.05", "Verify vendor repositories and licenses (vendor manifest)", deps=["P0.01"], ev=["report", "probe"], w=2,
  role="System Architect",
  acceptance=["manifest lists URL, pinned commit SHA, version/tag, SPDX license, selected modules, constraints, status",
              "every entry verified against the live remote at probe time"])
T("P0.06", "Probe Hugging Face daily, weekly and monthly paper APIs", deps=["P0.01"], ev=["probe"], w=2,
  role="Research Infrastructure Engineer",
  acceptance=["raw responses snapshotted by hash", "observed contract (fields, pagination, limits) documented"])
T("P0.07", "Verify Google provider access (Gemini API / Vertex AI / ADK)", deps=["P0.01"], ev=["probe"], w=1,
  profiles=["A"], role="Scientific Reasoning Engineer",
  acceptance=["authenticated model list or minimal generation call succeeds within budget"])
T("P0.08", "Verify NVIDIA provider access (API catalog / Nemotron / AI-Q)", deps=["P0.01"], ev=["probe"], w=1,
  profiles=["A", "B"], role="Scientific Reasoning Engineer",
  acceptance=["authenticated model list or minimal generation call succeeds within budget"])
T("P0.09", "Establish frozen development and held-out corpora", deps=["P0.06"], ev=["report", "probe"], w=2,
  role="Research Librarian",
  acceptance=["5-paper dev subset and disjoint held-out set, arXiv IDs and versions verified against arXiv API",
              "manifest frozen with content hashes"])
T("P0.10", "Qualify document parser baseline on the dev corpus", deps=["P0.09"], ev=["test", "benchmark"], w=2,
  role="Document Intelligence Engineer",
  acceptance=["native PDF extraction runs on every dev paper with page locators",
              "Docling availability/result recorded (pass or documented failure + fallback)"])
T("P0.11", "Qualify Quarto sample book build", deps=["P0.01"], ev=["build"], w=1, role="Book Compiler Engineer",
  acceptance=["pinned Quarto renders a sample book to HTML; PDF/EPUB status recorded"])
T("P0.12", "Record ADRs and select initial provider profile", deps=["P0.02", "P0.04"], ev=["report"], w=1,
  role="System Architect", acceptance=["ADRs for baseline, profile selection, layout, data placement"])
T("P0.13", "Define canonical domain contracts v1 and export JSON Schemas", deps=["P0.01"], ev=["test"], w=2,
  role="System Architect",
  acceptance=["Paper, PaperVersion, Artifact, DiscoveryRecord, Evidence (REB v1) models with schema_version",
              "JSON Schemas exported to contracts/ and validated by tests"],
  watch=["src/ris/contracts/*", "contracts/*", "tests/test_contracts*.py"])
T("P0.14", "Probe Gemini Notebook MCP server (tools/list)", deps=["P0.01"], ev=["probe"], w=1, profiles=["A"],
  role="Research Infrastructure Engineer",
  acceptance=["JSON-RPC tools/list over HTTPS with ADC token (notebook scope) and x-goog-user-project returns a tool list",
              "tool catalogue snapshotted; token never persisted"])
T("P0.15", "Explore NVIDIA AI-Q research assistant blueprint and NeMo Agent Toolkit", deps=["P0.05"], ev=["report"],
  w=1, role="System Architect",
  acceptance=["static audit (no execution) of architecture, configs, dependencies, hardware, license",
              "integration decision as a bounded specialist under the durable controller"])

# --------------------------------------------------------------------------- P1
T("P1.01", "Content-addressed artifact store", deps=["P0.01", "P0.13"], w=2, role="Research Infrastructure Engineer",
  acceptance=["sha256-addressed immutable blobs, atomic writes, verification, idempotent puts"],
  watch=["src/ris/artifacts/*", "tests/test_artifacts*.py"])
T("P1.02", "Paper identity resolution and versioning", deps=["P0.13"], w=2, role="Research Infrastructure Engineer",
  acceptance=["arXiv new/old IDs, versions, DOIs, HF paper IDs normalize to one canonical paper key"],
  watch=["src/ris/identity/*", "tests/test_identity*.py"])
T("P1.03", "Durable job controller (jobs, leases, checkpoints, retries)", deps=["P0.01", "P0.13"], w=3,
  role="Research Infrastructure Engineer",
  acceptance=["idempotency keys, bounded retries with backoff, leases, explicit failure states, deadlines"],
  watch=["src/ris/workflow/*", "tests/test_workflow*.py"])
T("P1.04", "Hugging Face discovery adapter (daily/weekly/monthly)", deps=["P1.01", "P1.02", "P1.03", "P0.06"],
  ev=["test", "probe"], w=2, role="Research Infrastructure Engineer")
T("P1.05", "arXiv metadata, PDF and LaTeX source retrieval", deps=["P1.01", "P1.02", "P1.03"], ev=["test", "probe"],
  w=3, role="Research Infrastructure Engineer", acceptance=["rate-limited, versioned, hashed, resumable"])
T("P1.06", "OpenAlex historical backfill", deps=["P1.02", "P1.03"], ev=["test", "probe"], w=2, role="Research Historian")
T("P1.07", "Deduplication of logical records", deps=["P1.04", "P1.05"], w=2, role="Research Infrastructure Engineer",
  acceptance=["zero duplicate logical records after repeated ingestion"])
T("P1.08", "Crash recovery and replay tests", deps=["P1.03", "P1.07"], w=2, role="Test and Evaluation Engineer",
  acceptance=["kill mid-run, resume, identical final state; replay produces no duplicates"])
T("P1.09", "Discovery coverage against captured snapshots (target 100%)", deps=["P1.04", "P1.08"], ev=["benchmark"],
  w=2, role="Test and Evaluation Engineer")

# --------------------------------------------------------------------------- P2
T("P2.01", "Research Evidence Bus persistence and schema validation", deps=["P0.13", "P1.01"], w=3,
  role="Document Intelligence Engineer")
T("P2.02", "Native PDF text extraction with page locators", deps=["P2.01", "P1.05"], w=2, role="Document Intelligence Engineer")
T("P2.03", "LaTeX source extraction (sections, equations, labels)", deps=["P2.01", "P1.05"], w=2,
  role="Document Intelligence Engineer")
T("P2.04", "Docling integration adapter", deps=["P2.01", "P0.10"], ev=["test", "benchmark"], w=2,
  role="Document Intelligence Engineer")
T("P2.05", "Nemotron Parse qualification", deps=["P2.04", "P0.08"], ev=["probe", "benchmark"], w=1, profiles=["A", "B"],
  role="Document Intelligence Engineer")
T("P2.06", "Human-reviewed extraction evaluation set", deps=["P0.09"], ev=["report", "approval"], w=2,
  role="Test and Evaluation Engineer")
T("P2.07", "Equation extraction accuracy (target >= 95%)", deps=["P2.03", "P2.04", "P2.06"], ev=["benchmark"], w=2,
  role="Mathematical Analysis Agent")
T("P2.08", "Benchmark table extraction accuracy (target >= 98%)", deps=["P2.04", "P2.06"], ev=["benchmark"], w=2,
  role="Experimental Evidence Agent")
T("P2.09", "Figure extraction with captions and locators", deps=["P2.04"], w=1, role="Document Intelligence Engineer")
T("P2.10", "Source locator verification (target 100% valid)", deps=["P2.02", "P2.03"], ev=["benchmark"], w=2,
  role="Scientific Reviewer")
T("P2.11", "Parser fallback chain and failed-region queue", deps=["P2.02", "P2.04"], w=2, role="Document Intelligence Engineer")

# --------------------------------------------------------------------------- P3
T("P3.01", "Repository discovery and commit pinning", deps=["P1.01", "P1.03"], ev=["test", "probe"], w=2,
  role="Repository Intelligence Engineer")
T("P3.02", "Python AST symbol and line-range index", deps=["P3.01"], w=2, role="Repository Intelligence Engineer")
T("P3.03", "Tree-sitter multi-language parsing", deps=["P3.01"], w=2, role="Repository Intelligence Engineer")
T("P3.04", "Dependency graph and configuration extraction", deps=["P3.02"], w=1, role="Repository Intelligence Engineer")
T("P3.05", "Lexical and semantic code retrieval", deps=["P3.02", "P3.03"], w=2, role="Code Analysis Agent")
T("P3.06", "Paper-to-Code Alignment Engine", deps=["P3.05", "P2.01"], w=3, role="Code Analysis Agent")
T("P3.07", "Alignment precision on labeled set (target >= 90%)", deps=["P3.06"], ev=["benchmark", "approval"], w=2,
  role="Test and Evaluation Engineer")
T("P3.08", "Approved sandboxed implementation tests", deps=["P3.06"], ev=["test", "approval"], w=1,
  role="Security and Reliability Reviewer")

# Netron model architecture intelligence (user extension 2026-12-13, N01-N08). Optional extension track: the
# P3 gate is unchanged. Qualification order: DETR, Deformable DETR, DINO, RT-DETR, RF-DETR.
_N = dict(mandatory=False, role="Model Architecture Engineer")
T("P3.10", "N01 Netron source audit: pinned clone, parsers, server, formats, license, integration mechanism",
  deps=["P0.05"], ev=["report", "probe"], w=1, **_N,
  acceptance=["official repo cloned at a pinned release commit under $RIS_DATA_DIR/vendor/src",
              "license, browser entry, Python server, URL parameters and format support verified in source",
              "no embedding or graph API assumed without a source reference; integration mechanism recorded"],
  watch=["docs/architecture/netron-audit.md"])
T("P3.11", "N02 Paper-to-model discovery (official repo, HF repos, configs, checkpoints, ONNX, licenses, revisions)",
  deps=["P0.09"], ev=["test", "probe"], w=2, **_N,
  acceptance=["official code URL taken from the paper text with a page locator, then confirmed via the GitHub API",
              "every artifact records repository, commit or revision, file list, license and a classification "
              "(official / author-endorsed / third-party) with the reason",
              "no weights downloaded and nothing executed; only API metadata, config.json and model cards fetched, "
              "each snapshotted in the artifact store",
              "repositories that merely cite the paper are marked by architecture relation, not presented as its model"],
  watch=["src/ris/modelarch/discovery.py", "tests/test_modelarch_discovery.py"])
T("P3.12", "N03 Model export and graph-extraction adapters (ONNX, PyTorch, torch.export, FX, TorchScript, TF, OpenVINO)",
  deps=["P3.11"], ev=["test", "probe"], w=2, **_N,
  acceptance=["one adapter interface; unavailable back-ends report UNAVAILABLE with the reason, never fake output",
              "existing artifacts preferred over conversion; random-init extraction labelled as such",
              "pickle checkpoints loaded with weights_only=True; external repository code never executed without "
              "approval and a qualified sandbox"],
  watch=["src/ris/modelarch/adapters.py", "src/ris/modelarch/export.py", "tests/test_modelarch_adapters.py"])
T("P3.13", "N04 Netron architecture explorer in RIS Studio (self-hosted) with local fallback viewer",
  deps=["P3.10", "P7.11"], ev=["test", "probe"], w=1, **_N,
  acceptance=["Netron served from the pinned clone on 127.0.0.1; models served by opaque id from a whitelist",
              "a real artifact renders in Netron in a headless browser (screenshot evidence)",
              "fallback viewer works from the Architecture IR without Netron; nothing sent to external services"],
  watch=["src/ris/api/studio.py", "src/ris/api/static/*", "tests/test_modelarch_studio.py"])
T("P3.14", "N05 Architecture IR (operators, tensors, shapes, dtypes, attributes, source, provenance levels)",
  deps=["P0.13", "P3.12"], ev=["test"], w=2, **_N,
  acceptance=["versioned schema; every node and tensor carries a provenance level: conceptual, static_inferred, "
              "exported or runtime_verified",
              "artifact sha256, export configuration, repository and revision recorded; source file and symbol "
              "taken from export metadata, never guessed"],
  watch=["src/ris/modelarch/ir.py", "tests/test_modelarch_ir.py"])
T("P3.15", "N06 Paper-to-graph alignment (paper, equation, module, operator, source)",
  deps=["P3.14"], ev=["test", "review"], w=2, **_N,
  acceptance=["bidirectional links with evidence locators on both sides",
              "mappings that export transformations make unreliable are recorded as unaligned, not guessed",
              "alignments stay 'proposed' until a named human reviews them"],
  watch=["src/ris/modelarch/align.py", "tests/test_modelarch_align.py"])
T("P3.16", "N07 Book integration: architecture diagrams, Netron links, shapes, maths, code references",
  deps=["P3.14", "P0.11"], ev=["build"], w=1, **_N,
  acceptance=["static vector diagrams for PDF and EPUB; interactive links in HTML",
              "every figure and shape statement traceable to an IR id"],
  watch=["src/ris/modelarch/diagram.py"])
T("P3.17", "N08 Architecture qualification: Plan A/B/C fallback on DETR, Deformable DETR, DINO, RT-DETR, RF-DETR",
  deps=["P3.12", "P3.13", "P3.14"], ev=["qualification"], w=2, **_N,
  acceptance=["graph integrity, tensor shapes, output parity where applicable, provenance, identity and rendering "
              "checked per model",
              "a model counts only after its actual artifact was opened and inspected",
              "failures recorded with the plan that was used instead"],
  watch=["src/ris/modelarch/*"])
T("P3.18", "Qualified sandbox for untrusted model code (macOS Seatbelt, deny by default)",
  deps=["P3.12"], ev=["approval", "qualification"], w=1, **_N,
  acceptance=["owner approval recorded with a named approver before any external repository code runs",
              "network (internet, DNS, loopback), home-folder and .env reads, writes outside the run folder, process "
              "exec and keychain/pasteboard/URL-session mach lookups are denied inside, each shown to succeed in a "
              "control run outside",
              "extra packages live in a sandbox-only folder; the shared venv is unchanged"],
  watch=["src/ris/modelarch/sandbox.py"])
T("P3.19", "DINO graph from the official IDEA-Research/DINO code, run in the qualified sandbox",
  deps=["P3.18"], ev=["probe"], w=1, **_N,
  acceptance=["official repository at the discovery commit; the authors' checkpoint loads strictly",
              "any replaced component is the repository's own reference implementation and is recorded in the manifest",
              "exported graph has output parity with the PyTorch model and opens in Netron"],
  watch=["src/ris/modelarch/sandbox_worker.py", "src/ris/modelarch/sandboxed.py"])
T("P3.20", "RF-DETR graph from the official roboflow/rf-detr code, run in the qualified sandbox",
  deps=["P3.18"], ev=["probe"], w=1, **_N,
  acceptance=["official repository at the discovery commit; weights match the MD5 in the package's weight table",
              "exported graph has output parity with the PyTorch model and opens in Netron"],
  watch=["src/ris/modelarch/sandbox_worker.py", "src/ris/modelarch/sandboxed.py"])

# --------------------------------------------------------------------------- P4
T("P4.01", "Hierarchical multi-label topic taxonomy", deps=["P2.01"], w=2, role="Taxonomy Agent")
T("P4.02", "Scientific method representation and identity resolution", deps=["P2.01"], w=2, role="Knowledge Graph Engineer")
T("P4.03", "Typed knowledge graph (NetworkX projection)", deps=["P4.02"], w=2, role="Knowledge Graph Engineer")
T("P4.04", "PostgreSQL persistence", deps=["P4.03"], w=2, profiles=["A", "B"], role="Knowledge Graph Engineer")
T("P4.05", "Lexical retrieval (SQLite FTS5)", deps=["P2.01"], w=2, role="Knowledge Graph Engineer")
T("P4.06", "Embedding and reranking adapters", deps=["P4.05"], w=2, role="Knowledge Graph Engineer")
T("P4.07", "Qdrant projection", deps=["P4.06"], w=1, profiles=["A"], mandatory=False, role="Knowledge Graph Engineer")
T("P4.08", "Evidence retrieval recall@10 (target >= 90%)", deps=["P4.06"], ev=["benchmark", "approval"], w=2,
  role="Test and Evaluation Engineer")
T("P4.09", "Topic classification macro F1 (target >= 0.85)", deps=["P4.01"], ev=["benchmark", "approval"], w=2,
  role="Test and Evaluation Engineer")
T("P4.10", "Historical consolidation (lineage, contradictions, comparability)", deps=["P4.03", "P1.06"], w=3,
  role="Knowledge Curator")

# --------------------------------------------------------------------------- P5
T("P5.01", "Reasoning provider interface, router, budgets, circuit breakers", deps=["P0.13"], w=3,
  role="Scientific Reasoning Engineer")
T("P5.02", "Gemini adapter", deps=["P5.01", "P0.07"], ev=["test", "probe"], w=2, profiles=["A"])
T("P5.03", "Nemotron adapter", deps=["P5.01", "P0.08"], ev=["test", "probe"], w=2, profiles=["B"])
T("P5.04", "Local quantized model adapter", deps=["P5.01"], ev=["test", "probe"], w=2, profiles=["C"])
T("P5.05", "Google ADK bounded workflow integration", deps=["P5.02"], w=2, profiles=["A"])
T("P5.06", "NVIDIA AI-Q bounded specialist integration", deps=["P5.01", "P0.15", "P0.08"], ev=["test", "probe"], w=2,
  profiles=["A", "B"], mandatory=False)
T("P5.07", "Structured generation with schema validation", deps=["P5.01"], w=2, role="Scientific Reasoning Engineer")
T("P5.08", "Citation verification engine", deps=["P5.07", "P2.10"], ev=["test", "benchmark"], w=3, role="Scientific Reviewer")
T("P5.09", "Plan A/B/C comparative evaluation", deps=["P5.08"], ev=["benchmark"], w=2, role="Test and Evaluation Engineer")
T("P5.10", "Gemini Notebook MCP client adapter (bounded, approval-gated uploads)", deps=["P5.01", "P0.14"],
  ev=["test", "probe"], w=2, profiles=["A"], role="Research Infrastructure Engineer")

# --------------------------------------------------------------------------- P6
T("P6.01", "Chapter claim manifest schema", deps=["P0.13"], w=2, role="Book Compiler Engineer")
T("P6.02", "Book outline and prerequisite dependency graph", deps=["P6.01", "P4.03"], w=2, role="Technical Author")
T("P6.03", "Shared theory consolidation", deps=["P6.02", "P4.10"], w=2, role="Knowledge Curator")
T("P6.04", "Implementation walkthroughs and executable examples (100% passing)", deps=["P6.02", "P3.06"], w=3,
  role="Code Analysis Agent")
T("P6.05", "Mathematical and architecture diagrams", deps=["P6.02"], ev=["build"], w=1, role="Technical Author")
T("P6.06", "Claim verification gate (>= 95% supported, 0 critical unsupported)", deps=["P6.01", "P5.08"],
  ev=["benchmark", "approval"], w=3, role="Scientific Reviewer")
T("P6.07", "Incremental chapter patch engine (anchors, base commit, stale rejection)", deps=["P6.01"], w=3,
  role="Book Compiler Engineer")
T("P6.08", "Quarto compilation (web, PDF, EPUB)", deps=["P0.11", "P6.02"], ev=["build"], w=2, role="Book Compiler Engineer")
T("P6.09", "Versioned publication, human approval, last-good rollback", deps=["P6.08", "P6.07"], w=3,
  role="Book Compiler Engineer")
T("P6.10", "Qualification book on the 5-paper development subset", deps=["P6.03", "P6.04", "P6.06", "P6.09"],
  ev=["build", "approval"], w=3, role="Editorial Agent")

# --------------------------------------------------------------------------- P7
T("P7.01", "Daily and weekly scheduling (durable)", deps=["P1.03", "P1.04"], w=2)
T("P7.02", "MCP tool gateway", deps=["P5.01"], w=2)
T("P7.03", "FastAPI backend", deps=["P4.05"], w=2)
T("P7.04", "Research dashboard", deps=["P7.03"], w=2)
T("P7.05", "Book review interface", deps=["P7.03", "P6.09"], w=2)
T("P7.06", "Backups and restoration", deps=["P1.01"], w=2)
T("P7.07", "Failure-injection tests", deps=["P1.08", "P6.09"], w=2)
T("P7.08", "Operational replay (0 duplicate publications)", deps=["P7.07"], w=2)
T("P7.09", "Security audit", deps=["P7.02", "P7.03"], ev=["report", "approval"], w=2, role="Security and Reliability Reviewer")
T("P7.10", "Release qualification", deps=["P7.08", "P7.09"], ev=["qualification", "approval"], w=2)

# --------------------------------------------------------------------------- P8 (deferred until V1 gates pass)
for tid, title in [
    ("P8.01", "Open Notebook integration"),
    ("P8.02", "Gemini Notebook / NotebookLM synchronization of published editions"),
    ("P8.03", "Research podcasts and audio overviews"),
    ("P8.04", "Advanced graph learning"),
    ("P8.05", "Neural Bellman-Ford experiments"),
    ("P8.06", "Hypothesis generation (explicitly labelled as hypotheses)"),
    ("P8.07", "Multiple research books"),
]:
    T(tid, title, ev=["test"], w=1, mandatory=False, initial="DEFERRED")

# --------------------------------------------------------------------------- blueprint 1.0 amendments (ADR-0005)
# Gaps found by docs/architecture/blueprint-reconciliation.md. Existing ledgers gain these via idempotent seeding;
# phase gates are evaluated dynamically over every mandatory applicable task in the phase.
T("P0.16", "Expand frozen corpus to 30 papers and 5 repositories pinned at commits", deps=["P0.09", "P0.05"],
  ev=["report"], w=2, role="Knowledge Curator",
  acceptance=["30 curated transformer-detector papers incl. foundational, recent, difficult-PDF and missing-code cases",
              "5 repositories pinned at commit SHA with license snapshot",
              "dev/held-out split by paper family (not chunks); held-out never used for tuning"],
  desc="Blueprint P0.3")
T("P0.17", "Orchestration baseline: ADK Deep Search vs AI-Q vs deterministic runner on the 5-paper dev subset",
  deps=["P0.07", "P0.08", "P0.15", "P0.09"], ev=["benchmark", "report", "approval"], w=2, profiles=["A", "B"],
  role="System Architect",
  acceptance=["same inputs and budgets; model ids, tokens, cost and latency logged",
              "vendor code executed only with explicit approval and isolation; unsupported platforms recorded",
              "smallest viable orchestration selected and recorded as an ADR"],
  desc="Blueprint P0.4")
T("P0.18", "Gold annotation set (100 claims, 100 code alignments, 100 equations/table cells, 50 queries, 100 topics)",
  deps=["P0.16"], ev=["report", "approval"], w=3, mandatory=False, role="Human annotator",
  acceptance=["human-checked against original sources; unresolved items excluded with coverage report",
              "dev/held-out by paper family; second reviewer on a subset if available"],
  desc="Blueprint P0.3; consumed by P2.06, P3.07, P4.08, P4.09")
T("P1.10", "Job controller conformance to blueprint 1.0 (fencing, attempts, states, outbox, retry defaults)",
  deps=["P1.03"], w=3, role="Research Infrastructure Engineer",
  acceptance=["states incl. RETRY_WAIT, PARTIAL->REVIEW_REQUIRED, QUARANTINED; fencing token rejects stale workers",
              "stage key = stage + input artifact hashes + config/model/schema version; job_attempts recorded",
              "transactional outbox; kill-point tests after artifact write, after DB commit, before enqueue",
              "3 attempts, 2s/8s backoff + jitter, Retry-After, defer beyond run window; no retry on auth/schema errors",
              "breaker: 5 transient failures within 10 min, half-open probe after 15 min; auth opens until corrected",
              "product SQLite databases in WAL mode with a single writer"],
  desc="Blueprint P1.5, Part I §11, runbook §3-4")
T("P1.11", "Discovery replay fixtures, backfill and blueprint CLI (ris ingest, ris doctor)", deps=["P1.04", "P1.10"],
  w=2, role="Research Infrastructure Engineer",
  acceptance=["golden fixture with duplicate versions, empty selection and 429; empty selection preserved, not failed",
              "backfill yesterday and last three days; weekly replay",
              "ris ingest --date/--week [--dry-run] and ris doctor --profile"],
  desc="Blueprint P1.4 and Part II §4")
T("P1.12", "Developer tooling: Makefile, ruff, mypy, schema migrations, credential-free CI", deps=["P0.01"], w=1,
  role="Research Infrastructure Engineer",
  acceptance=["make test/lint/typecheck succeed", "versioned migrations for product SQLite schemas",
              "CI configuration runs without external credentials"],
  desc="Blueprint P1.1, P1.2")
T("P2.12", "Evidence contract conformance to blueprint 1.0", deps=["P0.13"], w=2, role="Evidence Engineer",
  acceptance=["page bbox normalized to [0,1] with explicit top-left origin",
              "LaTeX locator carries source archive hash",
              "evidence trust level: primary, official impl, third-party impl, secondary analysis, generated hypothesis",
              "result statuses incl. statically inspected and locally smoke-tested; schema version bumped"],
  desc="Blueprint Part I §4, P2.1")
T("P4.11", "Two-stage paper ranking with MMR diversity and exploration slot", deps=["P4.01", "P1.04"], w=2,
  role="Knowledge Curator",
  acceptance=["stage 1: 0.45 relevance + 0.20 coverage gap + 0.15 HF popularity + 0.10 recency + 0.10 code",
              "stage 2: 0.30 relevance + 0.20 novelty + 0.20 evidence quality + 0.15 implementation + 0.15 chapter gap",
              "missing features flagged and renormalized; component values and ranking version logged",
              "source rank stored separately from personalized rank"],
  desc="Blueprint Part I §5, P4.4")

T("P7.11", "RIS Studio read-only dashboard (user-directed early slice of P7.03/P7.04)", deps=["P0.01"], w=1,
  mandatory=False, role="Research Infrastructure Engineer",
  acceptance=["FastAPI app bound to 127.0.0.1; ledger opened read-only; every store opened mode=ro",
              "no endpoint writes; documents served from a whitelist; path traversal rejected",
              "secrets never present in API output; untrusted titles and links escaped in the client"],
  watch=["src/ris/api/*", "src/ris/api/static/*", "tests/test_studio.py"],
  desc="User request 2026-12-13: design a UI, integrate it and show it")

T("P7.12", "Paper blog: AI-written explainers with number checks (user-directed; slices of P5.01/P5.02)",
  deps=["P0.07", "P0.09", "P7.11"], ev=["test", "probe"], w=1, mandatory=False, profiles=["A"],
  role="Scientific Reasoning Engineer",
  acceptance=["paper text fenced as untrusted data; injection-like phrases flagged; HTML, links and URLs stripped",
              "every multi-digit or decimal number in a post occurs in the PDF; key numbers co-occur on a page or are "
              "dropped; unmatched prose numbers get one repair pass, then the post is flagged",
              "budget reserved before every call ($2/day, $20/month; <= 50k+repair input, <= 12k output per paper); "
              "usage log holds token counts only",
              "held-out evaluation papers refused by default; posts skipped when PDF, prompt and model are unchanged",
              "posts labelled AI-written and kept out of the evidence store; studio serves them read-only by opaque id"],
  watch=["src/ris/blog/*", "src/ris/providers/budget.py", "src/ris/providers/gemini_text.py", "tests/test_blog.py"],
  desc="User request 2026-12-13: paper summaries like a blog")

# ---- user request 2026-12-14: original scientific figures and visual paper blogs (F01-F10) ----------------------
_F = dict(mandatory=False, role="Document Intelligence Engineer",
          desc="User request 2026-12-14 (F01-F10); user-directed slice of P2.09, P6 and P7")
T("P2.13", "F01-F03 Figure intelligence engine: original figures from LaTeX (A), PDF regions (B), page crops (C)",
  deps=["P0.09", "P0.10"], ev=["test", "probe"], w=2, **_F,
  acceptance=["Plan A: figure environments, includegraphics, captions and labels from the arXiv source; assets "
              "resolved and kept byte-for-byte in the content-addressed store (vector PDFs stay vector)",
              "Plan B: figure regions from the PDF (Docling layout + pypdfium2) with figure number, caption, page and "
              "bounding box; vector crop where possible. Plan C: rendered page crop; a page link when all fail",
              "versioned FigureRecord contract; unresolved fields explicitly null and listed",
              "no web-search or generated image ever stands in for an original figure"],
  watch=["src/ris/figures/*", "tests/test_figures.py"])
T("P2.14", "F06 Paper-to-figure-to-graph alignment (section, figure, component, equation, IR node, operator, source)",
  deps=["P2.13", "P3.14"], ev=["test"], w=1, **_F,
  acceptance=["many-to-many links with proposed / verified / rejected states; nothing verified by name matching",
              "every link keeps the evidence on both sides (caption or section text; IR module or operator)"],
  watch=["src/ris/figures/align.py"])
T("P2.15", "F10 Figure qualification on the five-paper detector corpus",
  deps=["P2.13", "P7.13", "P6.11"], ev=["qualification"], w=1, **_F,
  acceptance=["figure-to-caption association, page locators, crop completeness, resolution, attribution and hashes "
              "checked per figure for DETR, Deformable DETR, DINO, RT-DETR, RF-DETR",
              "original figures shown in the paper blog and the generated book; reuse rights recorded per paper",
              "the five exported model graphs still qualify (figure work is independent of model export)"])
T("P7.13", "F04/F09 Visual paper blog with original figures beside the explanation, and reading modes",
  deps=["P2.13", "P7.12"], ev=["test", "probe"], w=1, **_F,
  acceptance=["original figures embedded beside the matching section, each with author caption, page locator and "
              "attribution; author captions kept apart from AI-written text",
              "reconstructed architecture, tensor shapes and Netron viewer from the IR where a graph exists",
              "reading modes: quick, visual architecture (original figure first), maths, implementation, "
              "experiments, full"],
  watch=["src/ris/api/static/*", "src/ris/api/studio.py"])
T("P7.14", "F05/F07 Figure explorer and multi-model visual comparison in RIS Studio",
  deps=["P2.13", "P7.11"], ev=["test"], w=1, **_F,
  acceptance=["zoom, pan, fullscreen, navigation, caption, source page, equations, IR and Netron links",
              "side-by-side original architecture figures and IR-based diagrams with shared, added and removed "
              "components, recorded with model variant and input resolution"],
  watch=["src/ris/api/static/*", "src/ris/api/studio.py"])
T("P6.11", "F08 Original figures in the generated book (numbered, captioned, cross-referenced; HTML, EPUB, PDF-ready)",
  deps=["P2.13", "P0.11"], ev=["build"], w=1, **_F,
  acceptance=["original architecture and method figures inserted into the matching chapter with explanation, "
              "author caption, source locator and attribution", "figure numbering and cross-references resolve"],
  watch=["src/ris/modelarch/book.py"])

# ---- user request 2026-12-14: RIS V2 online research intelligence, shared memory and hybrid GraphRAG -------------
# Decisions: docs/adr/ADR-0007-v2-shared-scientific-memory.md; API terms: docs/architecture/v2-scholarly-api-audit.md
_V = dict(mandatory=False, desc="User request 2026-12-14: RIS V2 specification (online, shared memory, GraphRAG)")
T("P1.14", "V2 Canonical paper registry: identity across arXiv, DOI, OpenAlex and Semantic Scholar ids, revisions",
  deps=["P1.02"], ev=["test"], w=2, role="Discovery Engineer", **_V,
  acceptance=["one canonical paper per work across providers; DOI and arXiv ids normalised; revisions kept",
              "repeated ingestion from several providers creates zero duplicate papers"],
  watch=["src/ris/online/registry.py"])
T("P1.15", "V2 Federated online scientific search (arXiv, OpenAlex, Semantic Scholar, Crossref, Hugging Face Papers)",
  deps=["P1.14"], ev=["test", "probe"], w=2, role="Discovery Engineer", **_V,
  acceptance=["arbitrary query with date, author and topic filters and pagination; provider terms and limits from the audit",
              "partial results with per-provider status when a provider fails; never claims exhaustive coverage"],
  watch=["src/ris/online/search.py", "src/ris/online/providers.py"])
T("P1.16", "V2 Further providers after owner decisions (OpenReview, PubMed, GitHub, Hugging Face Models)",
  deps=["P1.15"], ev=["test", "probe"], w=1, role="Discovery Engineer", **_V,
  acceptance=["each provider re-audited; credentials only with owner approval"])
T("P1.17", "V2 Hybrid search ranking (BM25, embeddings, RRF, topic, citations, recency; relevance vs popularity vs quality)",
  deps=["P1.15", "P4.15"], ev=["test", "benchmark"], w=1, role="Discovery Engineer", **_V,
  acceptance=["relevance, popularity and quality reported as separate signals; fusion measured on a labelled query set"])
T("P2.16", "V2 Section-aware local parsing of arbitrary papers (PDF, LaTeX, HTML) with license-based retention",
  deps=["P1.05"], ev=["test", "probe"], w=2, role="Document Intelligence Engineer", **_V,
  acceptance=["abstract, introduction, method, results, ablations, limitations, conclusion, references located with page "
              "or source locators", "e-print bytes kept only under permitting licenses; otherwise derived evidence and "
              "source hash only"],
  watch=["src/ris/online/sections.py"])
T("P2.17", "V2 Canonical scientific representation (problem, motivation, contributions, methods, equations, figures, "
  "results, limitations, claims, evidence ids)", deps=["P2.16"], ev=["test"], w=2, role="Evidence Engineer", **_V,
  acceptance=["extracted once per paper revision and parser version; reused by summary, blog, graph and books",
              "every field carries evidence locators or is explicitly unknown"],
  watch=["src/ris/online/representation.py"])
T("P2.18", "V2 Research Context Optimization Engine (section priority, task budgets, redundancy reduction)",
  deps=["P2.17"], ev=["test", "benchmark"], w=1, role="Evidence Engineer", **_V,
  acceptance=["never silently truncates equations or drops contradicting results; token budgets measured, not estimated"])
T("P4.13", "V2 Central scientific database: PostgreSQL 17 + pgvector with versioned migrations (delivers P4.04 early)",
  deps=["P1.01", "P1.02"], ev=["test"], w=2, role="Knowledge Graph Engineer", **_V,
  acceptance=["project-local server on 127.0.0.1; migrations versioned and idempotent; scope columns on shareable rows",
              "artifact bytes stay in the content-addressed store, referenced by SHA-256"],
  watch=["src/ris/scimem/*"])
T("P4.14", "V2 Exact shared artifact cache with dependency-aware invalidation and immutable versions",
  deps=["P4.13"], ev=["test"], w=1, role="Knowledge Graph Engineer", **_V,
  acceptance=["cache key covers revision, source hash, parser, pipeline, prompt, provider and model, language, depth, scope",
              "a new revision invalidates only dependent artifacts; old versions stay readable"])
T("P4.15", "V2 Hybrid lexical and vector retrieval in PostgreSQL (full-text search + pgvector, local embeddings)",
  deps=["P4.13"], ev=["test", "benchmark"], w=2, role="Knowledge Graph Engineer", **_V,
  acceptance=["full-text, vector and fused retrieval with scope filters; passages returned with locators"])
T("P4.16", "V2 Typed scientific graph in PostgreSQL with evidence-linked relationships and incremental indexing",
  deps=["P4.13", "P2.17"], ev=["test"], w=2, role="Knowledge Graph Engineer", **_V,
  acceptance=["typed nodes and relations (INTRODUCES, EXTENDS, USES, ... CONTRADICTS, CITES, EXPLAINS) with evidence, "
              "revision, time and state (proposed, author_reported, verified, rejected)", "adding a paper never rebuilds the graph"])
T("P4.17", "V2 Multi-hop retrieval (bounded traversal, Personalized PageRank, communities) and deterministic router",
  deps=["P4.15", "P4.16"], ev=["test", "benchmark"], w=2, role="Knowledge Graph Engineer", **_V,
  acceptance=["cycle-safe bounded expansion with context budgets; supporting passages returned with every relation"])
T("P4.18", "V2 GraphRAG framework audit (Microsoft GraphRAG, LightRAG, HippoRAG, pgvector)",
  deps=[], ev=["report"], w=1, role="Knowledge Graph Engineer", **_V,
  acceptance=["algorithms, storage, licences, token costs and dependencies compared; adopt algorithms, not parallel stores"])
T("P5.11", "V2 Paper Summary Engine (quick and extended; Plan C extractive, Plan A cached Gemini)",
  deps=["P2.17", "P4.14"], ev=["test", "probe"], w=2, role="Scientific Reasoning Engineer", **_V,
  acceptance=["problem, key idea, contributions, method, reported results, limitations, link; cache checked first",
              "Plan C works with no paid inference; author claims and RIS interpretation kept apart"])
T("P5.12", "V2 Technical paper blog for arbitrary papers (figures by license, IR and Netron when available)",
  deps=["P5.11", "P2.13"], ev=["test", "probe"], w=2, role="Scientific Reasoning Engineer", **_V,
  acceptance=["never blocked by a failed model export; author-reported, RIS-interpreted and verified statements separated"])
T("P5.13", "V2 Scientific observation extraction (benchmark observations with conditions and provenance)",
  deps=["P2.17"], ev=["test"], w=2, role="Scientific Reasoning Engineer", **_V,
  acceptance=["dataset, split, metric, protocol, schedule, resolution, compute, source locator; missing values kept missing"])
T("P5.14", "V2 Scientific meta-analysis (matched comparisons, ablations, Pareto fronts; no causal claims)",
  deps=["P5.13"], ev=["test", "report"], w=1, role="Scientific Reasoning Engineer", **_V)
T("P5.15", "V2 Research Alpha Learning (residual against matched baselines, with uncertainty; experimental)",
  deps=["P5.14"], ev=["report"], w=1, role="Scientific Reasoning Engineer", **_V,
  acceptance=["no alpha score without sufficient comparable observations; sample size and confounders reported"])
T("P5.16", "V2 Temporal scientific graph and trend intelligence (strict historical cutoffs; experimental forecasting)",
  deps=["P4.16"], ev=["test", "report"], w=1, role="Scientific Reasoning Engineer", **_V)
T("P6.14", "V2 Topic-independent living book compiler (concept table of contents from shared memory and GraphRAG)",
  deps=["P4.17", "P6.11"], ev=["build"], w=2, role="Book Compiler Engineer", **_V,
  acceptance=["any research topic; concepts consolidated, not concatenated blogs; HTML, EPUB and PDF kept"])
T("P7.16", "V2 Multi-user authentication and scopes (global, team, personal) enforced on every query path",
  deps=["P4.13"], ev=["test"], w=2, role="Research Infrastructure Engineer", **_V,
  acceptance=["SQL, vector, graph, cache, jobs and downloads filter by scope; private by default; network location grants nothing"],
  watch=["src/ris/online/auth.py"])
T("P7.17", "V2 Single-flight shared analysis jobs on the durable controller (claim, leases, retries, recovery, progress)",
  deps=["P1.03", "P4.14"], ev=["test"], w=2, role="Research Infrastructure Engineer", **_V,
  acceptance=["twenty equivalent concurrent requests create one active job; results published atomically"],
  watch=["src/ris/online/jobs.py"])
T("P7.18", "V2 RIS Online: search-first research workspace with shared-knowledge indicators",
  deps=["P7.16", "P1.15", "P5.11"], ev=["test", "probe"], w=2, role="Research Infrastructure Engineer", **_V,
  watch=["src/ris/online/app.py", "src/ris/online/static/*"])
T("P7.19", "V2 Docker Compose deployment (prepared for LAN and Tailscale; no public exposure without approval)",
  deps=["P7.16"], ev=["build"], w=1, role="Research Infrastructure Engineer", **_V)
T("P7.20", "V2 Milestone 1 acceptance: users A, B, C on an unseen topic; reuse without generation; measured cache and tokens",
  deps=["P7.18", "P7.17", "P5.12", "P4.15"], ev=["qualification"], w=2, role="Research Infrastructure Engineer", **_V)
T("P7.21", "V2 Multi-user acceptance tests E-H (revision invalidation, isolation, crash recovery, backup and restore)",
  deps=["P7.20"], ev=["qualification"], w=1, role="Research Infrastructure Engineer", **_V)
T("P7.22", "V2 Generalization acceptance on six unseen research domains",
  deps=["P7.20", "P6.14"], ev=["qualification"], w=1, role="Research Infrastructure Engineer", **_V)
T("P7.23", "V2 Token-optimization (T00-T07) and GraphRAG (G00-G07) experiments",
  deps=["P7.20", "P4.17", "P2.18"], ev=["benchmark", "report"], w=1, role="Research Infrastructure Engineer", **_V)
T("P6.15", "Book maths: the papers' equations typeset in PDF and rendered as MathML, not printed as LaTeX source",
  deps=["P3.16"], ev=["test", "probe"], w=1, role="Research Infrastructure Engineer", mandatory=False,
  desc="User request 2026-12-14: in the PDF the LaTeX formula is printed, not the actual formula",
  acceptance=["every paper equation is typeset in the PDF, or printed as source with a note saying why",
              "third-party TeX reaches XeLaTeX only after vetting (standard maths commands and environments) and a "
              "trial run in the book's own class and packages",
              "the papers' macros with arguments are expanded; old font switches become maths commands",
              "every display equation in the HTML edition is MathML"],
  watch=["src/ris/living/pdf.py", "src/ris/modelarch/book.py", "src/ris/living/mathcheck.py"])
T("P7.25", "V2 One package: Studio, search and Workspace in one app, one login, one command (ris up)",
  deps=["P7.24", "P7.16"], ev=["test", "probe"], w=1, role="Research Infrastructure Engineer", mandatory=False,
  desc="User request 2026-12-14: integrate all 3 (RIS Online, Research Workspace, RIS Studio) in 1 package",
  acceptance=["one command starts the database and one app serving search, the workspace and the Studio",
              "the Studio (Engineering Console) stays private: login, an engineer role and a loopback client are "
              "required, and it stays read-only",
              "Studio pages, Netron, figures and books work under /studio; the standalone ris studio still works",
              "book Netron links from the workspace open the integrated viewer"],
  watch=["src/ris/api/studio.py", "src/ris/api/static/*", "src/ris/online/app.py"])
_PB = dict(mandatory=False, role="Research Infrastructure Engineer",
           desc="User request 2026-12-14: RIS V2 Paper Summary and Technical Blog V3 (PB01-PB15)")
T("P5.17", "PB01 Audit of V1 Gemini blogs and V2 Plan C summaries and blogs (depth, maths, attribution, evidence)",
  deps=["P5.11", "P5.12", "P7.12"], ev=["report"], w=1, **_PB,
  acceptance=["measured comparison of the existing artifacts, kept unchanged as the baseline",
              "copied excerpts, repetition, unsupported interpretation and weak evidence associations identified"])
T("P5.18", "PB02 Summary levels S1 quick, S2 technical, S3 research from one canonical representation",
  deps=["P2.17", "P5.11"], ev=["test"], w=1, **_PB,
  acceptance=["all three levels built from one parse and one representation per revision; no re-parsing per level"],
  watch=["src/ris/online/analysis.py", "src/ris/online/representation.py"])
T("P5.19", "PB04-PB06 Technical Blog V3: 19 evidence-conditional sections, mathematics, original figures, IR and Netron",
  deps=["P5.12", "P2.17", "P6.15"], ev=["test", "probe"], w=2, **_PB,
  acceptance=["each section present only with supporting evidence, else marked not applicable with the reason",
              "no invented architecture, graph or runtime claim without an exported artifact",
              "equations vetted and rendered as MathML; author equations kept apart from RIS explanations"],
  watch=["src/ris/online/analysis.py", "src/ris/online/blog_v3.py", "src/ris/online/render.py"])
T("P5.20", "PB07 Structured benchmark observations from the papers' result tables and text (author-reported)",
  deps=["P2.17"], ev=["test"], w=1, **_PB,
  acceptance=["model variant, dataset, metric, value and conditions with locators; unknown fields stay unknown",
              "feeds P5.13 and P5.14; no research alpha scores"],
  watch=["src/ris/online/tables.py"])
T("P5.21", "PB08 Provider-independent explanation: Plan C baseline, Plan A Gemini on the same representation, Plan B",
  deps=["P5.18", "P2.18"], ev=["test", "probe"], w=1, **_PB,
  acceptance=["Plan A writes from selected sections only, behind the budget, with every number checked against them",
              "Plan B only with an approved provider; no NVIDIA completions while the free-only restriction stands",
              "extractive output is never labelled as scientific reasoning"],
  watch=["src/ris/online/plan_a.py"])
T("P6.16", "PB11 Dependency-aware summary and blog versions: section-level reuse on a new revision, history, rollback",
  deps=["P4.14", "P5.19"], ev=["test", "probe"], w=1, **_PB,
  acceptance=["a new revision regenerates only blocks whose source sections changed; earlier versions stay readable",
              "withdrawn or corrected papers flag their cached content"])
T("P4.19", "PB10 GraphRAG readiness: blog sections and summary claims as evidence-linked concept records",
  deps=["P2.17"], ev=["test"], w=1, **_PB,
  acceptance=["stable claim ids with locators and section hashes, ready for P4.16; GraphRAG not claimed"])
T("P7.26", "PB12 Unified paper reader: summaries, blog, maths, figures, architecture, results, related, versions",
  deps=["P7.25", "P5.19"], ev=["test", "probe"], w=1, **_PB,
  acceptance=["cached artifacts shown at once with coverage, generation mode and verification status",
              "deeper analysis requested without repeating finished processing"])
T("P7.27", "PB13 Paper subscriptions: revision checks as bounded jobs on the existing durable controller",
  deps=["P6.16"], ev=["test"], w=1, **_PB,
  acceptance=["no new scheduler; prior versions preserved; material corrections need review"])
T("P7.28", "PB14 Evaluation E00-E07: correctness proxies, coverage, maths, results, entailment, readability, tokens",
  deps=["P5.21", "P2.18"], ev=["benchmark", "report"], w=1, **_PB,
  acceptance=["measured token usage and latency per variant; automated proxies labelled as such",
              "human review sheets prepared for P0.18 and P2.06, not filled on the owner's behalf; E07 only with GraphRAG"])
T("P7.29", "PB15 Acceptance: three papers (vision, LLM, non-AI), S1-S3 and Blog V3, reuse by a second user, revision update",
  deps=["P5.19", "P5.21", "P6.16", "P7.26"], ev=["qualification"], w=2, **_PB)
_PL = dict(mandatory=False, role="Research Infrastructure Engineer",
           desc="User request 2026-12-14: RIS Plan L, local scientific LLM inference (L01-L13)")
# P5.22 and P7.36 were first seeded with a wrong dependency (P5.21, Plan A); the ledger keeps seeded tasks as they
# are, so they are deferred and P5.24 and P7.37 replace them.
T("P5.22", "Plan L engines and provider (superseded by P5.24: seeded with a wrong dependency on Plan A)",
  deps=["P5.21"], ev=["test", "probe"], w=1, **_PL)
T("P5.24", "Plan L engines and provider: hardware discovery, MLX-LM and Splash on loopback, OpenAI-compatible adapter",
  deps=["P5.18", "P2.18"], ev=["test", "probe"], w=1, **_PL,
  acceptance=["engines outside the shared environment, loopback only; health before any request",
              "structured JSON, streaming, timeouts, token telemetry, bounded concurrency, memory measured"],
  watch=["src/ris/llm/local.py", "src/ris/llm/engine.py"])
T("P5.23", "Plan L model registry and routing (superseded by P5.25: depended on P5.22)",
  deps=["P5.22"], ev=["report"], w=1, **_PL)
T("P5.25", "Plan L model registry and task routing from measured resources and quality",
  deps=["P5.24"], ev=["report"], w=1, **_PL)
T("P7.36", "Plan L acceptance (superseded by P7.37: depended on P5.22)",
  deps=["P5.22", "P5.19"], ev=["qualification"], w=1, **_PL)
T("P7.37", "Plan L acceptance: three papers, reuse without inference, fallback to Plan C, measured quality and speed",
  deps=["P5.24", "P5.19"], ev=["qualification"], w=1, **_PL)
T("P7.24", "V2 One login: Research Workspace inside RIS Online (per-user preferences and books, private by default)",
  deps=["P7.16", "P7.18"], ev=["test", "probe"], w=1, role="Research Infrastructure Engineer", mandatory=False,
  desc="User request 2026-12-14: merge the Research Workspace and RIS Online into one login",
  acceptance=["one account and one session open search and the workspace; the key-locked workspace server is retired",
              "preferences, bookmarks, subscriptions and books belong to a user and are private by default",
              "edition files are served only to users who can see the book",
              "the legacy single-user preferences and books are imported to a named account, not shared"],
  watch=["src/ris/online/workspace_store.py", "src/ris/living/workspace.py", "src/ris/living/workspace.js"])

T("P7.30", "One scope-filtered Paper Blog library and five illustrated detector upgrades",
  ev=["test", "probe"], mandatory=False, role="Research Infrastructure Engineer",
  acceptance=["one card per visible paper, newly analysed blogs included automatically",
              "five pinned V3 blogs and all 44 local original figures accessible without widening Studio permissions"],
  watch=["src/ris/online/library.py", "src/ris/online/static/app.js"])

T("P7.31", "Keep Studio figure and architecture explorers in sync with visible analyses",
  ev=["test", "probe"], mandatory=False, role="Research Infrastructure Engineer",
  acceptance=["shared paper figures and captions are browsable alongside local originals",
              "distinguish analysed papers from exported graphs and respect visibility and local engineer access"],
  watch=["src/ris/online/studio_collection.py", "src/ris/api/static/figures.js"])

T("P7.32", "Native macOS RIS app with shared papers and architectures",
  ev=["test", "probe"], mandatory=False, role="Research Infrastructure Engineer",
  acceptance=["launch packaged window from Finder, reuse existing service or start locally",
              "account-scoped paper directory, blog, figures, architecture graphs and workspace"],
  watch=["desktop/*"])

T("P7.33", "Workspace sync across the shared catalog, feeds, follows and book jobs",
  ev=["test", "probe"], mandatory=False, role="Research Infrastructure Engineer",
  acceptance=["Workspace sees scoped catalog changes and Studio explorers",
              "partial updates preserve other devices' changes, live feed refresh preserves cached records on failure"],
  watch=["src/ris/living/workspace.*", "src/ris/online/workspace_store.py"])

# --------------------------------------------------------------------------- gates
PHASES = ["P0", "P1", "P2", "P3", "P4", "P5", "P6", "P7"]
for i, ph in enumerate(PHASES):
    members = [t["task_id"] for t in _tasks if t["phase_id"] == ph and t["mandatory"] and t["profiles"] == ALL]
    deps = members + ([f"{PHASES[i - 1]}.G"] if i else [])
    T(f"{ph}.G", f"{ph} qualification gate", deps=deps, ev=["qualification"], w=1, role="Implementation Supervisor",
      acceptance=["every mandatory task applicable to the active profile is PASSED"])

GRAPH = {"graph_id": "ris-v1-taskgraph-2026-12-13+blueprint-1.0", "tasks": _tasks}

T("P7.34", "Custom Book Generator choices and discoverable build controls",
  ev=["test", "probe"], mandatory=False, role="Research Infrastructure Engineer",
  acceptance=["Choose visible library papers and preview the ordered chapters",
              "Retain detector study controls and verify draft generation and account isolation"],
  watch=["src/ris/living/workspace.*", "src/ris/living/reader.py"])

T("P7.35", "Gemini analysis for library book chapters from public evidence",
  ev=["test", "probe"], mandatory=False, role="Research Infrastructure Engineer",
  acceptance=["Ground chapter explanations in public paper sections with verifiable source references",
              "Protect private inputs, reuse shared results, stop on quota and report chapter coverage"],
  watch=["src/ris/living/reader.py", "src/ris/online/book_analysis.py", "src/ris/living/workspace.*"])

_TS = dict(mandatory=False, role="Research Infrastructure Engineer",
           desc="User request 2026-12-15: Tailscale private research and local inference server (TS01-TS10)")
T("P7.38", "Tailnet research gateway: remote mode with no Studio or engineer powers, /arch Netron and graph routes, "
  "proxy headers never local",
  deps=["P7.25", "P7.16"], ev=["test", "probe"], w=1, **_TS,
  acceptance=["remote listener: no Studio, admin, model loading or Plan A; no engineer role; no this-Mac-only figures",
              "forged X-Forwarded-For, Forwarded, X-Real-IP and Tailscale-User-* headers never make a request local",
              "signed-in readers get Netron, exported ONNX graphs and drawings, Architecture IR; never checkpoints"],
  watch=["src/ris/online/app.py", "src/ris/online/arch.py", "src/ris/online/serve.py"])
T("P5.26", "OpenAI-compatible local inference gateway with keys, allowlisted models, quotas and one shared model queue",
  deps=["P5.24"], ev=["test", "probe"], w=1, **_TS,
  acceptance=["hashed bearer keys, per-key daily quotas, allowlisted model aliases; requests cannot load models",
              "validated fields only, context and output limits, streaming, telemetry without prompt content",
              "one generation at a time, bounded queue answering 429, round-robin between clients, RIS reserved"],
  watch=["src/ris/llm/gateway.py", "src/ris/llm/scheduler.py", "src/ris/llm/local.py"])
T("P7.39", "launchd services, releases and rollback, Tailscale Serve (never Funnel) behind regression checks",
  deps=["P7.38", "P5.26"], ev=["test", "probe"], w=1, **_TS,
  acceptance=["services restart after a crash, stay stopped after a deliberate stop, run committed code only",
              "all listeners on loopback; PostgreSQL and the engine unreachable from the LAN and tailnet",
              "serve-on refuses unless the access-control tests pass; serve-off removes only RIS entries"],
  watch=["deploy/ris-service.sh", "deploy/launchd/com.ris.server.plist.in", "deploy/launchd/com.ris.llm.plist.in"])
T("P7.40", "Cross-device acceptance over the tailnet (TS09): library, figures, Netron, books, inference, denial",
  deps=["P7.39"], ev=["qualification"], w=1, **_TS)

T("P7.41", "Private research server and unified Plan C, Plan A and Plan L policies",
  ev=["test", "probe"], mandatory=False, role="Research Infrastructure Engineer",
  acceptance=["Verify authorization boundaries, policy selection and private evidence",
              "Check runtime and storage, recovery and independent client readiness"],
  watch=["src/ris/online/app.py", "src/ris/living/workspace.*", "src/ris/llm/scheduler.py"])
