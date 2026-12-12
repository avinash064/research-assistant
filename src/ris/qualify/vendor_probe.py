"""P0.05: verify vendor repositories and documentation against live remotes; write vendor/manifest.json.

Run: python -m ris.qualify.vendor_probe
Uses the GitHub REST API through the local `gh` CLI (read-only public metadata). Each entry gets a
definitive status: verified | renamed | archived | not_found. ``selected_modules``, ``role`` and
``constraints`` are RIS's proposed usage (curated, not fetched). Exit 0 iff every entry reached a
definitive status (a not_found repository is a valid verification result, not a probe error).
"""

from __future__ import annotations

import json
import subprocess
import sys

import httpx

from ris.common.io import atomic_write_json, utc_now
from ris.common.paths import repo_root
from ris.sources.http import USER_AGENT

# (repo, ecosystem, profiles, role, selected_modules, constraints)
REPOS = [
    ("google/adk-python", "google", "A", "bounded reasoning workflows under the durable controller",
     ["google.adk.agents (LlmAgent, SequentialAgent)", "google.adk.tools"], "never the authoritative controller"),
    ("google/adk-recipes", "google", "A", "reference patterns only", [], "read-only reference"),
    ("googleapis/python-genai", "google", "A", "Gemini API / Vertex AI client (Google Gen AI SDK)", ["google.genai"],
     "budget-limited; structured output via response_schema"),
    ("NVIDIA-AI-Blueprints/deep-researcher-agent", "nvidia", "A,B",
     "AI-Q research assistant blueprint: optional bounded research specialist", ["see P0.15 audit"],
     "invoked as a bounded job; never owns workflow state"),
    ("NVIDIA-AI-Blueprints/rag", "nvidia", "B", "reference RAG pipeline (ingestion/retrieval patterns)", [], "reference"),
    ("NVIDIA/NeMo-Agent-Toolkit", "nvidia", "B", "agent/tool orchestration library for Plan B specialists",
     ["nat workflow config", "function/tool registration", "profiling"], "bounded workflows only"),
    # Successors named by the NeMo Agent Toolkit end-of-life notice (verified here, not assumed).
    ("NVIDIA/NeMo-Fabric", "nvidia", "B", "candidate successor: agent harness / custom agent execution via adapters",
     [], "candidate; see ADR-0003"),
    ("NVIDIA/NeMo-Relay", "nvidia", "B", "candidate successor: agent observability, middleware, governance",
     [], "candidate; see ADR-0003"),
    ("NVIDIA-NeMo/nemo-helix", "nvidia", "B", "candidate successor: agent evaluation, optimization, hardening",
     [], "candidate; see ADR-0003"),
    ("NVIDIA/NeMo-Retriever", "nvidia", "B", "extraction/embedding/reranking microservices (Plan B retrieval)", [],
     "hosted or NIM; GPU required for self-hosting"),
    ("NVIDIA-AI-Blueprints/pdf-to-podcast", "nvidia", "B", "audio overview reference (P8)", [], "P8 only"),
    ("NVIDIA-NeMo/Nemotron", "nvidia", "B", "Nemotron model family recipes and cards", [], "hosted inference in Plan B"),
    ("lfnovo/open-notebook", "oss", "A,B", "NotebookLM-style research workspace (P8.01)", [], "P8 only"),
    ("Future-House/paper-qa", "oss", "A,B,C", "citation-grounded QA reference design", [], "reference"),
    ("stanford-oval/storm", "oss", "A,B,C", "outline-driven long-form synthesis reference", [], "reference"),
    ("docling-project/docling", "oss", "A,B,C", "document conversion (PDF layout, tables, equations)",
     ["docling.document_converter"], "must not alter shared-venv packages; see P0.10"),
    ("opendatalab/MinerU", "oss", "A,B,C", "alternative PDF extraction (fallback candidate)", [], "AGPL-3.0 check"),
    ("grobidOrg/grobid", "oss", "A,B,C", "bibliographic/reference extraction service", [], "Java service; optional"),
    ("tree-sitter/tree-sitter", "oss", "A,B,C", "multi-language parsing for repository intelligence",
     ["py-tree-sitter bindings"], "P3"),
    ("qdrant/qdrant", "oss", "A", "optional vector projection", [], "projection only; not system of record"),
    ("modelcontextprotocol/python-sdk", "oss", "A,B,C", "MCP tool gateway and MCP clients", ["mcp.server.fastmcp", "mcp.client"], "P7.02"),
    ("jupyter-book/jupyter-book", "oss", "A,B,C", "alternative publishing backend", [], "fallback to Quarto"),
    ("quarto-dev/quarto-cli", "oss", "A,B,C", "canonical book publishing backend", ["quarto render (book project)"], "pinned binary"),
    ("huggingface/huggingface_hub", "oss", "A,B,C", "HF Hub client", ["huggingface_hub.HfApi"],
     "already in shared venv (0.36.2); daily papers via REST (P0.06)"),
]

DOCS = [
    ("https://google.github.io/adk-docs/", "Google ADK documentation"),
    ("https://ai.google.dev/gemini-api/docs", "Gemini API documentation"),
    ("https://cloud.google.com/vertex-ai/generative-ai/docs", "Vertex AI generative AI documentation"),
    ("https://cloud.google.com/document-ai/docs", "Google Document AI documentation"),
    ("https://quarto.org/docs/books/", "Quarto books documentation"),
    ("https://docs.nvidia.com/nim/", "NVIDIA NIM documentation"),
    ("https://build.nvidia.com/", "NVIDIA API catalog"),
]


def gh_api(path: str) -> tuple[int, dict | list | None]:
    """Return (http_status, parsed_json). gh exits non-zero on HTTP errors and reports `(HTTP nnn)` on stderr."""
    proc = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        import re

        m = re.search(r"HTTP (\d{3})", proc.stderr)
        return (int(m.group(1)) if m else 0), None
    try:
        return 200, json.loads(proc.stdout)
    except json.JSONDecodeError:
        return 0, None


def probe_repo(full: str) -> dict:
    status, repo = gh_api(f"repos/{full}")
    if status == 404:
        return {"requested": full, "status": "not_found"}
    if status != 200 or not isinstance(repo, dict):
        return {"requested": full, "status": "error", "http_status": status}
    canonical = repo["full_name"]
    branch = repo["default_branch"]
    _, commit = gh_api(f"repos/{canonical}/commits/{branch}")
    rel_status, release = gh_api(f"repos/{canonical}/releases/latest")
    lic = repo.get("license") or {}
    return {
        "requested": full,
        "canonical": canonical,
        "url": repo["html_url"],
        "status": "archived" if repo.get("archived") else ("renamed" if canonical.lower() != full.lower() else "verified"),
        "default_branch": branch,
        "pinned_commit": (commit or {}).get("sha") if isinstance(commit, dict) else None,
        "commit_date": ((commit or {}).get("commit") or {}).get("committer", {}).get("date") if isinstance(commit, dict) else None,
        "latest_release": release.get("tag_name") if rel_status == 200 and isinstance(release, dict) else None,
        "license_spdx": lic.get("spdx_id"),
        "license_name": lic.get("name"),
        "pushed_at": repo.get("pushed_at"),
        "stars": repo.get("stargazers_count"),
        "description": (repo.get("description") or "")[:200],
    }


def probe_doc(url: str) -> dict:
    try:
        r = httpx.get(url, follow_redirects=True, timeout=30, headers={"User-Agent": USER_AGENT})
        return {"url": url, "http_status": r.status_code, "final_url": str(r.url), "reachable": r.status_code < 400}
    except httpx.HTTPError as exc:
        return {"url": url, "http_status": None, "reachable": False, "error": type(exc).__name__}


def main() -> None:
    entries = []
    for full, eco, profiles, role, modules, constraints in REPOS:
        res = probe_repo(full)
        res.update({"ecosystem": eco, "profiles": profiles.split(","), "role": role, "selected_modules": modules,
                    "constraints": constraints, "validation_status": "metadata-verified; not integrated"})
        entries.append(res)
        print(f"{res['status']:9} {full:45} -> {res.get('canonical', '-'):45} {res.get('license_spdx')}"
              f"  {str(res.get('pinned_commit'))[:12]}  {res.get('latest_release')}")
    docs = [dict(probe_doc(u), title=t) for u, t in DOCS]
    for d in docs:
        print(f"doc {d['http_status']} {d['url']}")
    manifest = {"generated_utc": utc_now(), "generator": "python -m ris.qualify.vendor_probe",
                "note": "pinned_commit = default-branch HEAD at probe time; re-pin deliberately when integrating",
                "repositories": entries, "documentation": docs}
    atomic_write_json(repo_root() / "vendor" / "manifest.json", manifest)
    errors = [e["requested"] for e in entries if e["status"] == "error"]
    print(f"\n{len(entries)} repositories: " + ", ".join(
        f"{s}={sum(1 for e in entries if e['status'] == s)}" for s in ("verified", "renamed", "archived", "not_found", "error")))
    if errors:
        print("probe errors: " + ", ".join(errors), file=sys.stderr)
    raise SystemExit(1 if errors else 0)


if __name__ == "__main__":
    main()
