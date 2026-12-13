# Research Intelligence Studio: what we achieved and how mature the architecture is

*Progress report, 14 December 2026. Every number below comes from the Task Ledger, the qualification reports in
`docs/qualification/` or the test suite, and can be re-run.*

## Summary

In about 24 hours of development (first commit 12 December 2026, 21:44 UTC), Research Intelligence Studio (RIS)
went from an empty directory to a working research system. On five object-detection papers it does three things:

1. It reads the paper and checks that every number in the plain-language summaries it writes occurs in the PDF.
   This is a **numerical presence check**, not verification of the scientific claims around those numbers.
2. It extracts all 44 of the authors' original figures and verifies each one.
3. It exports each detector's computational graph and links the paper's equations and figures to the graph's
   operators and source lines.

Each step is checked by an automated qualification, and every check's output is recorded as evidence.

The system is best described as **a qualified vertical slice on a non-qualified foundation**. Technical qualification of the slice means its defined checks pass; it does not imply complete semantic or scientific editorial qualification of the outputs.

- **The vertical slice is qualified.** On the five-paper corpus, the path from paper to figures to model graph to
  book passes its checks end to end.
- **The foundation is not.** The broader platform the blueprint calls for has none of its mandatory phase gates
  passed: evidence-store persistence, extraction accuracy targets, code intelligence, a knowledge graph, model
  reasoning and release operations.

The Task Ledger puts verified completion at **22.8% of the weighted plan**. **33 of 132 tasks have passed.** No
phase gate has passed yet; the closest is P0 with 11 of 13 mandatory tasks.

## What we achieved

| Area | Result | Evidence |
|---|---|---|
| Paper blog | Five plain-language posts. Every multi-digit or decimal number must occur in the PDF; unmatched numbers are removed or the post is flagged. All five passed with nothing removed. This is a numerical presence check, not complete claim verification. | P7.12 |
| Original figures | All **44** printed figures of the five papers, from the authors' own LaTeX files (Plan A), the printed PDF region (Plan B) and a page render (Plan C). **44/44** pass the defined acceptance checks (caption re-found on its page, complete crop, resolution, recomputed hashes, attribution, shown in blog and book); this is not an editorial review of what each figure means. | P2.13, `figures-v1.md` |
| Model graphs | **5/5** detectors exported (ONNX, torch.export, TorchScript) and opened in a self-hosted Netron. **7,143/7,143** tensor shapes confirmed at runtime. Exports match PyTorch within 0.001; for DINO and RF-DETR the ONNX parity is **conditional**: it holds only with PyTorch's top-k proposal selection held fixed (unconditional comparison fails because near-equal scores reorder). | P3.12–P3.17, `architecture-qualification-v1.md` |
| Official paper code | DINO and RF-DETR built from their official repositories inside a qualified macOS sandbox. DINO's checkpoint loads strictly (626 tensors, 0 missing); RF-DETR's weights match the vendor's own MD5. | P3.18–P3.20 |
| Paper-to-graph links | Paper equations and concepts linked to graph modules, operators and source lines; figure captions linked to the same components (8 links). All are *proposed* until a person reviews them. | P3.15, P2.14 |
| Books | Quarto books in HTML, EPUB and PDF with vector diagrams generated from the graphs. Edition `reference-07` passes the editorial check on all 44 figures, up from 18/44 for `reference-04`. | P6.11, P3.16, `book-figures-reference-07.md` |
| RIS Studio | A read-only local dashboard: progress, tasks, discovery feed (398 Hugging Face papers for 2026-W49), blog, figure explorer, model comparison, Netron and an IR explorer. | P7.11, P7.13, P7.14 |
| Research workspace | A private, authenticated workspace for research fields, a personal feed and book jobs. A 73-page detector draft covers 14 shared concepts and 25 related readings. | P7.15, P6.12 (awaiting review) |

### Results that needed more than "it runs"

**Parity for detectors that select proposals.** DINO and RF-DETR keep the top-k of thousands of proposals, and
their lowest kept scores differ by about 3e-6. ONNX Runtime and PyTorch round slightly differently, so a plain
output comparison failed (difference 1.9) even though the graph is correct. Running one ONNX graph twice, with and
without graph optimisations, reproduced the same swap. That showed the failure comes from the selection step,
not from a wrong graph. The fix splits the check at the selection:

- the proposal scores match PyTorch to 1.2e-5;
- with PyTorch's selection fed into the graph, the outputs match to 7e-5 (DINO) and 4.9e-4 (RF-DETR).

A unit test confirms the check still rejects a genuinely wrong graph.

**A sandbox proven, not assumed.** The official code of two papers ran under a deny-by-default macOS Seatbelt
profile. Each of the 13 restrictions was tested both ways: the action succeeds in a control run outside the
sandbox and fails inside it. The restrictions cover network, DNS, loopback, home-folder and `.env` reads, writes
outside the run folder, starting programs, and keychain and pasteboard access. The extra packages the paper code
needed went into a sandbox-only folder, so the shared research environment did not change.

**Editorial review of the printed book.** A reader-level check of the PDF found three defects that the builds
and earlier checks had missed:

- one caption lost the authors' hyphens ("datasetspecific");
- 26 of 44 attributions floated 1–3 pages away from their figure;
- the EPUB contained five Netron links that cannot work in an e-book.

All three were fixed in the generator, and the check is now a reusable command.

## How mature the architecture is

Maturity scale used below:

| Level | Meaning |
|---|---|
| L0 | not started |
| L1 | designed: contract, task and acceptance criteria exist |
| L2 | prototype: works on the corpus and has tests, but is not measured against its targets |
| L3 | qualified on the development corpus: evidence-gated checks pass on the five papers |
| L4 | production: phase gate passed, including accuracy targets, crash recovery, security audit and release |

| Plane | Capability | Level | Basis |
|---|---|---|---|
| Engineering memory | Task Ledger, sessions, leases, evidence gate | **L3** | P0.01 passed. Used across 10 sessions by two agent types (Claude Code and Codex): 811 events and 159 evidence records. The lease rule held in practice (it refused a premature takeover). Watched-file changes reopen tasks. |
| Persistence | content-addressed artifact store | **L3** | P1.01 passed; every figure and model artifact is addressed by SHA-256 and re-hashed in qualification. PostgreSQL persistence (P4.04) not started. |
| Control | durable job controller | **L2** | P1.03 passed. Blueprint conformance (P1.10) and crash-recovery tests (P1.08) are still open. |
| Discovery | Hugging Face listings, paper identity | **L2** | P1.02 and P1.04 passed. arXiv retrieval (P1.05), OpenAlex backfill (P1.06), deduplication (P1.07) and coverage (P1.09) are open. |
| Evidence | PDF text with locators, contracts | **L2** | Parser baseline (P0.10) and contracts (P0.13) passed. The Evidence Bus store (P2.01), LaTeX and Docling adapters and every accuracy target (P2.07, P2.08, P2.10) are open. |
| Evidence | original figures | **L3** | P2.13 and P2.14 passed; F10 qualification 44/44 recorded (P2.15 passes once its dependency does). |
| Implementation intelligence | model graphs, IR, parity, Netron | **L3** | P3.10–P3.14 and P3.17–P3.20 passed on all five models. |
| Implementation intelligence | code intelligence (AST index, code retrieval, paper-to-code engine) | **L1** | Mandatory P3.01–P3.08 not started. The paper-to-graph links (P3.15) await human review. |
| Knowledge | concept graph, retrieval, ranking | **L1–L2** | A detector evidence graph exists (P4.12, validating). Mandatory P4 tasks (taxonomy, typed graph, retrieval recall ≥ 90%, classification F1 ≥ 0.85) are not started. |
| Reasoning | provider router, citation verification | **L1** | The blog uses Gemini behind a budget guard and number checks. The mandatory reasoning plane (P5) is not started, and P5.02L is blocked under the free-only NVIDIA constraint. |
| Publication | books and editions | **L2** | Editions build in three formats and pass the editorial check. The claim-verification gate (P6.06), the incremental patch engine (P6.07) and human-approved publication (P6.09) are open. |
| Interface | RIS Studio, research workspace | **L3** (local) | P7.11, P7.13 and P7.14 passed, with browser-driven checks in the test suite. |
| Security | sandbox, secrets, budgets, CSP | **L2–L3** | Sandbox qualified (P3.18). Secrets stay in `.env`, and a full-history scan before the first push found none. The security audit (P7.09) is open. |
| Operations | scheduling, backups, failure injection, release | **L1** | P7.01–P7.10 not started (except as the Studio slices above). |

### How it matured

| Measure | Start (12 Dec) | Now (14 Dec) |
|---|---|---|
| Tasks passed (of 132) | 0 | 33 |
| Verified completion (weighted) | 0% | 22.8% |
| Evidence records | 0 | 159 (59 test, 54 probe, 23 build, 13 report, 6 qualification, 2 approval, 2 other) |
| Failures recorded and resolved | 0 | 15 of 15 |
| Architecture decisions (ADRs) | 0 | 6 |
| Tests | 0 | 166 passed, 4 skipped |
| Python code | 0 | 13,900 lines in 90 modules; 26 test files |

The maturing happened in this order:

1. **Foundation (P0, part of P1).** Engineering memory, audits, contracts, the frozen corpora, the parser baseline,
   provider probes, the artifact store, the job controller and Hugging Face discovery.
2. **First user-facing slices.** RIS Studio, then the paper blog with number checks.
3. **Model architecture intelligence.** Netron audit and integration, export adapters, the Architecture IR,
   paper-to-graph alignment, the architecture book and Plan A/B/C qualification.
4. **Running untrusted code safely.** A qualified sandbox, then the DINO and RF-DETR graphs from official code, and
   the selection-conditioned parity method.
5. **Original figures.** Three-plan extraction, figure-to-graph links, the visual blog, the figure explorer and
   figures in the books.
6. **Living books.** The research workspace, a detector evidence graph, a draft compiler and scoped updates.
7. **Hardening.** Editorial review of the printed book, deterministic outputs (repeat runs produce identical
   records), and the GitHub repository.

## Strengths and weaknesses

**Strengths**

- *Evidence before claims.* A task passes only with fresh evidence of the required kinds. Failures are recorded
  with reproduction steps and a fallback, and all 15 were resolved.
- *Honest uncertainty.* Links stay proposed until reviewed, unresolved figure fields are recorded as unknown, and
  limitations appear in the reports.
- *Reproducibility.* Paper versions, repository commits and file hashes are pinned. Figure records come out
  byte-identical on a second run.
- *Safety.* Untrusted code runs only in a sandbox proven by a control run. The Studio is read-only and local,
  Netron has no telemetry, and model spending is budgeted.

**Weaknesses**

- *No accuracy measured against ground truth.* The gold annotation set (P0.18) and the human-reviewed extraction
  set (P2.06) do not exist, so no extraction, alignment or retrieval accuracy target has been measured.
- *The vertical slice ran ahead of the foundation.* The user-directed extensions (15 optional tasks passed)
  outpaced the mandatory plan: 18 mandatory tasks have passed, all of them in P0 and P1. Several capabilities duplicate
  work that mandatory tasks will formalise, for example P2.09 versus the figure engine.
- *Reasoning is unqualified.* No model provider is qualified for scientific reasoning beyond constrained
  extraction.
- *Single machine.* Everything assumes macOS, one shared Python environment and a local data folder. No
  scheduling, backups or release process exist yet.
- *Human decisions are waiting.* Blueprint sign-off (P0.03), review of the paper-to-graph links (P3.15), figure
  reuse permission for three papers, and approval before any book edition is published.

## Recommended next steps, in order

1. **Close P0.** Get the blueprint sign-off (P0.03) and expand the frozen corpus to 30 papers and 5 pinned
   repositories (P0.16).
2. **Build the gold set** (P0.18, P2.06). Every accuracy target in P2–P5 depends on it.
3. **Finish P1:** arXiv retrieval, deduplication, crash recovery and blueprint conformance. Then make the Evidence
   Bus store (P2.01) the single home for the figure and text evidence that already exists.
4. **Mandatory code intelligence** (P3.01–P3.08): pin repositories, build the AST and symbol index and the
   paper-to-code alignment engine, and measure precision against the gold set (target ≥ 90%).
5. **Reviews and rights:** review the proposed links (P3.15), obtain figure permission for Deformable DETR, DINO
   and RT-DETR, then submit `reference-07` for publication approval.

*Housekeeping in progress at the time of writing:* P6.11 and P3.16 have all their evidence. They pass once an
earlier session's leases expire (00:05 UTC, 14 December). P2.15 then passes on its recorded qualification.
