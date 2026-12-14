# Research Intelligence Studio (RIS)

Research Intelligence Studio turns research papers and their code into evidence you can check, and into
illustrated technical books. You read a paper's plain-language summary, open the authors' original figures,
follow the model's computation from the input tensor to a single operator in its exported graph, and trace
every operator back to the paper's equations and the source line that produced it.

The first corpus is **modern transformer-based object detection**:
**DETR, Deformable DETR, DINO, RT-DETR and RF-DETR**. Everything runs on one machine. Progress is recorded in an
evidence-gated Task Ledger, so a step counts as done only when a check confirms it, not because the code
for it was written.

> **Status (14 December 2026).** A working research prototype under the local Plan C profile. 29 tasks have passed
> their evidence gates (22.8% of the weighted plan). The production release gate is still open. See
> [What remains](#status-and-what-remains).

## Contents

- [What it does](#what-it-does)
- [Progress and architecture maturity](#progress-and-architecture-maturity)
- [RIS Online (V2, in progress)](#ris-online-v2-in-progress)
- [How it works](#how-it-works)
- [Getting started](#getting-started)
- [A tour of the Studio](#a-tour-of-the-studio)
- [Original paper figures](#original-paper-figures)
- [Model architecture intelligence](#model-architecture-intelligence)
- [Books and editions](#books-and-editions)
- [Personal research workspace](#personal-research-workspace)
- [Engineering memory: the Task Ledger](#engineering-memory-the-task-ledger)
- [Safety, privacy and reuse rights](#safety-privacy-and-reuse-rights)
- [Testing](#testing)
- [Repository layout](#repository-layout)
- [Status and what remains](#status-and-what-remains)
- [License and acknowledgements](#license-and-acknowledgements)

## What it does

| Capability | Verified result |
|---|---|
| **Paper blog** | Five plain-language posts. Every number in a post is checked against the paper's PDF. The 44 original figures sit beside the matching section, each with the authors' caption, page link and attribution. Six reading modes. |
| **Original figures** | All **44** printed figures of the five papers extracted from the authors' own LaTeX source files, the PDF region and a page render. **44/44** pass the qualification: caption re-found on its page, complete crop, resolution, recomputed hashes, shown in the blog and in the printed book. |
| **Model graphs** | **5 of 5** detectors exported and opened in a self-hosted Netron. All **7,143** tensor shapes confirmed at runtime. ONNX matches PyTorch within 0.001 (DINO and RF-DETR with the top-k selection held fixed; see [results](#model-results)). |
| **Paper-to-graph links** | Paper equations and concepts linked to graph modules, operators and source lines. Figure captions linked to the same graph components. Every link stays *proposed* until a named person reviews it. |
| **Books** | Quarto books in HTML, EPUB and PDF, with vector diagrams generated from the graphs and the original figures printed verbatim. Edition `reference-07` passes the editorial check on all 44 figures. |
| **Sandboxed paper code** | The official DINO and RF-DETR code ran only inside a qualified macOS Seatbelt sandbox: no network, no home-folder reads, writes to its run folder only. |
| **Engineering memory** | A SQLite Task Ledger with sessions, leases, evidence (command, exit code, file hash) and generated hand-off files. **166 tests pass** (4 skipped) with the Studio running. |

## Progress and architecture maturity

*From the [progress and architecture maturity report](docs/reports/2026-12-14-progress-and-architecture-maturity.md),
14 December 2026. Every figure can be re-run from the ledger, the qualification reports or the test suite.*

RIS is **a qualified vertical slice on a foundation that is not yet qualified**.

- **The vertical slice is qualified.** On the five detector papers, the path from paper to original figures to
  model graph to book passes its checks end to end.
- **The foundation is not.** The broader platform the blueprint calls for has none of its mandatory phase gates
  passed: evidence-store persistence, extraction accuracy targets, code intelligence, a knowledge graph, model
  reasoning and release operations.

| Measure | Start (12 Dec) | Now (14 Dec) |
|---|---|---|
| Tasks passed (of 132) | 0 | 33 (18 mandatory, 15 optional extensions) |
| Verified completion, weighted | 0% | 22.8% |
| Phase gates passed | 0 of 8 | 0 of 8 (closest: P0, 11 of 13 mandatory tasks) |
| Evidence records | 0 | 159 |
| Failures recorded and resolved | 0 | 15 of 15 |
| Tests | 0 | 166 passed, 4 skipped |
| Python code | 0 | 13,900 lines in 90 modules |

Maturity of each plane, from **L0** (not started) to **L4** (production: phase gate passed):

| Plane | Capability | Level |
|---|---|---|
| Engineering memory | Task Ledger, sessions, leases, evidence gate | **L3** qualified |
| Persistence | content-addressed artifact store | **L3** qualified |
| Evidence | original figures (44/44) | **L3** qualified |
| Implementation intelligence | model graphs, IR, parity, Netron (5/5 models) | **L3** qualified |
| Interface | RIS Studio and research workspace (local) | **L3** qualified |
| Security | sandbox, secrets, budgets, content-security policy | **L2–L3** |
| Control | durable job controller | **L2** prototype |
| Discovery | Hugging Face listings, paper identity | **L2** prototype |
| Evidence | PDF text with locators, contracts | **L2** prototype |
| Publication | books and editions | **L2** prototype |
| Knowledge | concept graph, retrieval, ranking | **L1–L2** |
| Implementation intelligence | code intelligence (AST index, paper-to-code engine) | **L1** designed |
| Reasoning | provider router, citation verification | **L1** designed |
| Operations | scheduling, backups, failure injection, release | **L1** designed |

**Biggest gap:** no accuracy has been measured against ground truth yet, because the gold annotation set (P0.18,
P2.06) does not exist. **Next:** close P0, build the gold set, finish P1, then mandatory code intelligence. The full
report explains every rating, the strengths and weaknesses, and the order of the next steps.

## RIS Online (V2, in progress)

RIS V2 turns the single-user detector prototype into a multi-user research service over **arbitrary** online
literature. The first working milestone is in place and passes its acceptance run
([report](docs/qualification/v2-milestone1.md)): three authenticated users, live providers, shared memory and
measured reuse. Most of V2 (GraphRAG, meta-analysis, Alpha Learning, topic-independent books, deployment) is
designed in the Task Ledger but **not built yet**; see the [maturity report](docs/reports/2026-12-14-progress-and-architecture-maturity.md).

What works today:

- **Federated search** over arXiv, OpenAlex, Semantic Scholar, Crossref and Hugging Face Papers. Each provider
  reports its own status (ok, throttled, timed out or out of budget), and results are never claimed exhaustive.
  Relevance (RRF + BM25) is reported separately from popularity; scientific quality is not assessed.
- **One canonical paper per work** across arXiv, DOI, OpenAlex and Semantic Scholar identifiers.
- **Shared scientific memory** in PostgreSQL 18 with pgvector ([ADR-0007](docs/adr/ADR-0007-v2-shared-scientific-memory.md)).
  Every row carries a scope (global, team or personal), and every query path filters on it.
- **Local, section-aware parsing.** E-prints are kept only when the paper's license permits; otherwise RIS keeps
  derived evidence and the source hash ([API audit](docs/architecture/v2-scholarly-api-audit.md)).
- **Summaries and technical blogs** built without a language model (Plan C). They quote the authors' own located
  sentences, equations and figures. Original figures appear only under permitting licenses.
- **Exact shared cache and single-flight jobs.** User B gets User A's blog with no new generation, and twenty
  concurrent identical requests run one job.
- **Hybrid retrieval** (PostgreSQL full text + local embeddings, fused by RRF) over everything users have analysed.
- **One login for search and the [Research Workspace](#personal-research-workspace).** The workspace lives at
  `/workspace` in the same app. Preferences, bookmarks, subscriptions and books belong to each user and are
  private by default.

```bash
brew install postgresql@18 pgvector
python -m ris.scimem.server init                          # once: project-local database, 127.0.0.1 only
python -m ris.online.app adduser alice "Alice"            # password from a prompt
python -m ris.online.app grant-role alice engineer        # optional: may open the Studio at /studio
ris up --open                                             # everything at http://127.0.0.1:8770 (add --host for LAN)
python -m ris.online.acceptance                           # the milestone 1 acceptance run
```

**One package.** `ris up` starts the database and one app on one address, behind one login:

| Where | What | Who |
|---|---|---|
| `/` | search, paper summaries and blogs, shared memory | every signed-in user |
| `/workspace` | Research Workspace: fields, feed, library, books | every signed-in user (own data only) |
| `/studio/` | the Studio (Engineering Console): ledger, Netron graphs, figures, docs | engineers, on this machine only |

Every API route requires a login, even on a LAN or Tailscale network. The Studio stays private inside the package:
it needs the engineer role and a client on this machine, and it is read-only. `ris studio` still serves it alone
on loopback, for the qualification tools.

## How it works

```mermaid
flowchart LR
  subgraph Sources
    HF[Hugging Face papers] --> D[Discovery]
    AX[arXiv PDF + LaTeX] --> D
    GH[Official repositories<br/>and checkpoints] --> M
  end
  D --> CAS[(Content-addressed<br/>artifact store)]
  CAS --> E[Evidence<br/>PDF text, equations, figures]
  CAS --> M[Model architecture<br/>export, IR, alignment]
  E --> K[Knowledge<br/>concepts and links]
  M --> K
  K --> S[RIS Studio<br/>read-only]
  K --> B[Paper blog]
  K --> Q[Quarto books<br/>HTML, EPUB, PDF]
  L[(Task Ledger<br/>evidence-gated)] -. records every step .-> D & E & M & K & Q
```

The code is one modular monolith, split into planes with typed interfaces:

| Plane | Packages | Role |
|---|---|---|
| Control | `ris.workflow` | the durable job controller, the only workflow authority |
| Execution | `ris.discovery`, `ris.sources`, `ris.providers` | Hugging Face and arXiv ingestion, polite HTTP, model providers behind adapters |
| Evidence | `ris.extraction`, `ris.figures`, `ris.contracts` | PDF text with verified page locators, original figures, versioned contracts (Research Evidence Bus) |
| Knowledge | `ris.modelarch`, `ris.living.knowledge` | architecture IR, paper-to-graph alignment, concept graph |
| Persistence | `ris.artifacts` | immutable artifacts addressed by SHA-256 |
| Publication | `ris.api`, `ris.blog`, `ris.modelarch.book`, `ris.living` | Studio, blog, books and editions |
| Engineering memory | `ris.memory` | Task Ledger, sessions, evidence gate (`ris-mem`) |

Three provider **profiles** share one evidence schema and the same gates: **Plan A** (Google: Gemini API, Gemini
Notebook MCP), **Plan B** (NVIDIA hosted models), **Plan C** (local and deterministic, the active profile). The
17 rules every change must respect are in [`.agent/ARCHITECTURE_INVARIANTS.md`](.agent/ARCHITECTURE_INVARIANTS.md),
for example: original artifacts are immutable, citations and equations are never fabricated, and a new book
edition needs human approval before it is published.

## Getting started

### Requirements

| Need | Version used | For |
|---|---|---|
| macOS | 27 (Apple silicon) | everything; the sandbox uses macOS Seatbelt |
| Python | 3.12 | everything |
| [uv](https://docs.astral.sh/uv/) | any recent | installs |
| PyTorch, torchvision, transformers, timm | 2.8.0, 0.23.0, 4.57.1, 1.0.22 | model export |
| Docling | 2.158 | figure layout in PDFs |
| [Quarto](https://quarto.org) | 1.11.9 | books; its `chrome-headless-shell` drives the Netron and screenshot checks |
| TinyTeX (XeTeX) | via Quarto, installed under `$RIS_DATA_DIR/tex/TinyTeX` | PDF editions only |

### Install

```bash
git clone git@github.com:avinash064/research-assistant.git
cd research-assistant
uv venv --python 3.12 && source .venv/bin/activate          # in the original workspace: reuse ../.venv-grounding
uv pip install -e ".[pdf,studio,models]" pytest docling
uv pip install torch torchvision transformers timm         # only for the model-export pipeline
cp .env.example .env                                        # fill in only the providers you use
```

In the original workspace, RIS shares the Grounding DINO project's environment `../.venv-grounding`. There, installs
must be additive: run `uv pip install --dry-run` first and never upgrade or downgrade a package that project uses.

### Configure

`.env` is gitignored and never read by the Studio, the sandbox or any log. Every key is optional; Plan C needs none.

| Variable | Used by |
|---|---|
| `HF_TOKEN` | Hugging Face downloads (higher rate limits) |
| `GEMINI_API_KEY` | paper blog (Plan A); every call is checked against a $2/day and $20/month budget |
| `NVIDIA_API_KEY` | Plan B probes (generation stays disabled under the free-only constraint) |
| `TAVILY_API_KEY` | optional web search provider |
| `RIS_NOTEBOOK_PROJECT` | Gemini Notebook MCP (Plan A) |

Runtime data lives in `$RIS_DATA_DIR` (default `var/`, gitignored): the artifact store, models, exports, figure
records, editions and vendor clones. **A fresh clone has no data.** The frozen manifests in `docs/qualification/`
pin every paper version and file hash, so the data can be rebuilt reproducibly.

### Rebuild the local data

```bash
PY=python                                     # or ../.venv-grounding/bin/python in the original workspace
$PY -m ris.qualify.corpus                     # the frozen development and held-out corpora (PDFs into the store)
$PY -m ris.qualify.parser_baseline            # native PDF text with verified page locators (+ Docling)
ris discover hf --kind weekly --period 2026-W49   # Hugging Face weekly listing for the discovery feed
$PY -m ris.modelarch.discovery                # paper -> official repository, checkpoints, licenses
$PY -m ris.modelarch.export                   # fetch with identity checks, export graphs, build the IR
$PY -m ris.modelarch.align                    # paper equations and concepts -> graph modules and operators
$PY -m ris.figures.engine                     # original figures (Plan A/B/C) and figure-to-graph links
ris blog                                      # blog posts (Gemini; `--dry-run` shows the cost first)
$PY -m ris.modelarch.book --render            # the architecture book
```

DINO and RF-DETR are exported from their official repositories, which run only inside the sandbox and only after
the owner's approval is recorded (see [Sandboxed paper code](#sandboxed-paper-code)).

### Start the Studio

```bash
ris up --open            # http://127.0.0.1:8770/studio/ (sign in with an engineer account)
ris studio --open        # or the Studio alone: http://127.0.0.1:8765, read-only, this machine only
```

Links to `127.0.0.1` in this README work only while RIS runs on your machine; Studio links below assume
`ris studio` (inside the package, prefix them with `/studio`).

## A tour of the Studio

### Overview

![Overview](docs/images/studio/01-overview.png)

Progress counts only tasks whose evidence passed its gate. The page shows each phase's mandatory tasks, the
decisions waiting on you ("Needs you") and the tasks whose dependencies are met ("Next ready").

### Tasks and gates

![Tasks and gates](docs/images/studio/02-tasks.png)

Every ledger task with its state, owner role, dependencies and evidence. Open a task to see its acceptance
criteria and the evidence records (commands, exit codes, file hashes) behind its state.

### Paper blog

![Paper blog](docs/images/studio/04-blog.png)

A post opens with its architecture figure near the top. Select an image for full resolution, or follow its page
link to the cited PDF version. The authors' captions and attribution are kept apart from the Gemini-written
explanation. RIS checks every number against the PDF; interpretation still needs a human reader.

![DETR reading modes, original diagram and author caption](docs/images/studio/05-blog-post.png)

Reading modes: **Quick**, **Visual architecture**, **Maths**, **Implementation**, **Experiments** and **Full**.
Visual architecture puts the original figure first, then the exported graph's stages and tensor shapes, then an
embedded Netron viewer.

### Figure explorer and comparison

![Original DETR and Deformable DETR figures side by side](docs/images/studio/17-comparison.png)

Zoom, pan, open a figure full screen, or choose a second paper to compare the published diagrams, model variants,
input sizes and exported stages side by side. The comparison uses exact stage class names: different
implementations can do the same job under different names.

### Discovery feed

![Discovery feed](docs/images/studio/03-discovery.png)

Hugging Face weekly listings (398 papers for 2026-W49) and the qualification runs behind them.

### Architectures

![Architectures](docs/images/studio/06-architectures.png)

Each model card shows how far its sources go:

| Plan | Meaning |
|---|---|
| **A** | an official or author-published artifact (weights or graph) opened in Netron |
| **B** | a graph RIS exported itself, with outputs checked against PyTorch |
| **C** | a conceptual architecture from the paper only, with page and equation locators |

Each model page has four tabs. **Netron**: the self-hosted viewer with an artifact picker (official checkpoint,
Hugging Face weights, ONNX, torch.export `.pt2`, TorchScript).

![DETR in Netron](docs/images/studio/07-detr-netron.png)

**Paper alignment**: paper → equation → module → operator → source code. A link appears only when both the
paper and the exported graph contain the component; otherwise the reason is shown (for example "training only"
for Hungarian matching).

![Paper alignment](docs/images/studio/08-detr-alignment.png)

**IR explorer**: a viewer built from the Architecture IR that works without Netron. Module tree, every operator
with its shapes, and the source line that produced it (from the exporter's own metadata, never guessed). Each
item carries its provenance: *exported*, *static_inferred* or *runtime_verified*.

![IR explorer](docs/images/studio/09-detr-ir.png)

**Artifacts and checks**: export settings, comparisons against PyTorch, and the reason for every failed or
unavailable exporter.

![Artifacts and checks](docs/images/studio/10-detr-checks.png)

### Netron up close

DETR's encoder self-attention: the query-key MatMul (8×625×625) feeds the Softmax, which feeds the value MatMul.

![DETR attention block](docs/images/studio/14-netron-attention.png)

Clicking the Softmax shows its axis, inputs, outputs and export metadata. The stack trace ends at
`transformers@4.57.1 models/detr/modeling_detr.py:515`, the softmax line in `DetrAttention`.

![Operator inspection](docs/images/studio/15-netron-operator.png)

Deformable DETR's multi-scale deformable attention: one GridSample per feature level (100×100, 50×50, 25×25 and
13×13), concatenated and weighted by the attention weights.

![Deformable attention in Netron](docs/images/studio/16-netron-deformable.png)

![RT-DETR in Netron](docs/images/studio/11-rtdetr-netron.png)

### Providers

![Providers](docs/images/studio/13-providers.png)

Plans A, B and C side by side with the qualification evidence behind each provider. Keys are referred to by
name only.

## Original paper figures

RIS keeps every printed figure of a paper as an immutable artifact and never substitutes a web or generated
image. `python -m ris.figures.engine` joins three acquisition plans into one versioned
[`FigureRecord`](contracts/figure_record.schema.json) per figure:

| Plan | Source | Keeps |
|---|---|---|
| **A** | the arXiv LaTeX source: figure environments, `\includegraphics`, captions, labels | the authors' own files, byte for byte (vector PDFs stay vector) |
| **B** | the printed PDF region found by Docling's layout model | a one-page vector PDF of the region, all panels together |
| **C** | the same region rendered with pypdfium2 | a PNG at ≥ 200 dpi and ≥ 1600 px wide; a page link if nothing else works |

The figure number and caption come from the printed PDF, because that is what readers see. They are then
re-found on the page by a second, independent text layer. Line-end hyphens are resolved from the authors' LaTeX
spelling, so "dataset-specific" stays hyphenated and "architec-ture" does not. Unresolved fields are recorded as
unknown, never guessed. Two consecutive runs produce identical records.

**F10 qualification** ([report](docs/qualification/figures-v1.md)): `python -m ris.figures.qualify` checks all
44 figures, including the rendered blog pages in headless Chrome and the printed book.

| Check | Passed |
|---|---|
| caption re-found on its page by an independent text layer | 44/44 |
| what is shown is the whole figure (the authors' single file, or a crop next to its caption) | 44/44 |
| resolution (≥ 1000 px, or the authors' raster at native size) | 44/44 |
| SHA-256 of every stored file recomputed | 44/44 |
| image loaded in the blog with the authors' caption, page link and attribution | 44/44 |
| caption verbatim, image and attribution on one page of the printed book | 44/44 |

Captions also link figures to the exported graphs: 8 proposed figure-to-graph links (DETR 2, Deformable DETR 2,
DINO 0, RT-DETR 3, RF-DETR 1). DINO has none because no DINO caption names a component that also appears in its
inference graph; its denoising is training-only. One limitation: Docling found no printed region for RF-DETR's
Figure 7, so only the authors' file and a page link exist for it.

## Model architecture intelligence

<a id="model-results"></a>

| Model | Plan | What was verified |
|---|---|---|
| DETR (ResNet-50) | A + B | Official checkpoint and Hugging Face weights match their recorded hashes. ONNX, torch.export and TorchScript match PyTorch (largest difference 2.3e-5). 897/897 tensor shapes confirmed at runtime. Netron shows exactly the 896 operators in the IR. |
| Deformable DETR | A + B | Exports match PyTorch. 1,793/1,793 shapes confirmed. 48 GridSample operators: 12 deformable-attention modules × 4 feature levels. |
| DINO (4-scale, ResNet-50) | A + B | Official IDEA-Research code in the sandbox. The authors' checkpoint loads strictly (626 tensors, 0 missing, 0 unexpected). 2,360/2,360 shapes confirmed. |
| RT-DETR (ResNet-50-vd) | A + B | Exports match PyTorch. 1,198/1,198 shapes confirmed. 8,400 decoder tokens: 80² + 40² + 20². |
| RF-DETR (base) | A + B | Official Roboflow code in the sandbox; the weights' MD5 equals the package's own weight table. 895/895 shapes confirmed. |

Netron opened 20 of 21 artifacts. The pinned viewer cannot parse `aten::promote_types` in RF-DETR's `.pt2` file,
which passed its own output check.

**Why DINO and RF-DETR need a two-part parity check.** Both keep the top-k of thousands of proposals, and their
lowest kept scores differ by about 3e-6. ONNX Runtime and PyTorch round slightly differently, so they keep a
different proposal or order, and every later output moves. A plain comparison then fails even for a correct graph.
[`ris.modelarch.parity`](src/ris/modelarch/parity.py) splits the graph at the TopK node. The proposal scores match
PyTorch to 1.2e-5 (DINO) and 2.5e-5 (RF-DETR). With PyTorch's own selection fed in, the outputs match to 7e-5 and
4.9e-4, within the 0.001 tolerance. These checks measure export fidelity; they do not reproduce the papers'
detection accuracy. Details: [architecture qualification](docs/qualification/architecture-qualification-v1.md).

### Sandboxed paper code

Paper repositories' own code runs only after the owner's approval is recorded in
[`docs/approvals/`](docs/approvals/), and only inside a qualified macOS Seatbelt sandbox
([`ris.modelarch.sandbox`](src/ris/modelarch/sandbox.py)). The profile denies everything by default:

- no network (internet, DNS, loopback or UDP);
- no reads of the home folder or `.env`;
- writes to its own run folder only;
- no starting other programs;
- no keychain, pasteboard or URL-session services.

`python -m ris.modelarch.sandbox qualify` proves each restriction: the same action must succeed in a control run
outside the sandbox and fail inside it. Packages only the sandboxed code needs live in a separate folder, so the
shared environment stays unchanged.

## Books and editions

- **Architecture book** (`python -m ris.modelarch.book --render`, sources in [`books/architectures/`](books/architectures/)):
  one chapter per model with a stage diagram and an operator view generated from the IR, module and tensor-shape
  tables, the paper's equations from its LaTeX source, source references and a comparison chapter. Netron links
  appear in the HTML edition only, where the local Studio can serve them.
- **Illustrated editions** (`python -m ris.modelarch.book --illustrated <name> --render`, then
  `python -m ris.living.pdf $RIS_DATA_DIR/editions/<name>`): the same book plus every original figure in its
  chapter, as HTML, EPUB and PDF. Editions are immutable; a correction becomes a new edition, and the previous one
  is preserved.
- **Editorial check** (`python -m ris.figures.bookcheck <edition>`): reads the printed PDF and requires, per figure,
  the authors' caption letter for letter with their hyphens, the image, and the attribution with reuse policy on
  the same page. It also requires vector IR diagrams in the PDF, SVG in the EPUB, and Netron links in HTML only.

| Edition | Figures passing | Notes |
|---|---|---|
| `reference-04` | 18/44 | one caption lost the authors' hyphens; 26 attributions floated 1–3 pages from their figure; dead Netron links in the EPUB |
| `reference-07` | **44/44** | source line inside each caption, captions verbatim, 10 vector diagrams (no raster), Netron links in HTML only ([report](docs/qualification/book-figures-reference-07.md)) |

A separate scientific draft, **Modern Transformer-Based Object Detection: Theory, Mathematics, Architecture and
Implementation**, covers 14 shared concepts, five detector implementations and 25 related readings, with all 44
original figures ([build and qualification record](docs/qualification/living-books.md)).

![Shared foundations in the extended detector book](docs/images/studio/20-living-book.png)

## Personal research workspace

The workspace is part of the same package and login: sign in once at http://127.0.0.1:8770 and open
**Research Workspace** in the header, or go to `/workspace` (signed out, it sends you to the sign-in page first).
For engineers, its Engineering Console link and the library's paper, architecture and figure views open the Studio
at `/studio/`, and Netron links in books open the Studio's viewer.

```bash
ris up                                                   # search, shared memory, the workspace and the Studio
python -m ris.online.app import-workspace <user>         # once: move the earlier single-user workspace to an account
```

Each user's preferences, bookmarks, reading progress and subscriptions are stored in shared memory under that user.
Book jobs are deduplicated, so two people asking for the same selection share one build, but each sees only the books
they requested or that were granted to their team. Book pages are served only to users who can see the book, in a
sandbox without scripts or forms. The earlier key-locked server on port 8790 is retired; `import-workspace` gives its
preferences and books to one named account and shares nothing.

![Choosing research interests in the local workspace](docs/images/studio/18-research-fields.png)

Choose fields and subfields across ten disciplines, add custom terms and exclusions, bookmarks and reading
progress. The feed keeps the original rank and votes, and scores title overlap, controlled concepts, methods,
repository availability and date separately. Unclassified papers stay visible. Answers come with source passages,
page links and evidence IDs.

![The local weekly discovery feed](docs/images/studio/19-personal-feed.png)

The **Custom Book Generator** builds a draft from chosen papers, repositories, depth and formats, with a preview
before building. **Book Edition History** lists drafts and downloads. Subscriptions check newly ingested listings
every 30 minutes and queue at most one matching public paper per interval. Review and reuse clearance stay manual.

## Engineering memory: the Task Ledger

Engineering progress lives in `.agent/ledger/tasks.sqlite`, never in a conversation. The ledger holds 132
tasks in phases P0–P7, each with dependencies, acceptance criteria and the evidence kinds it needs.

```bash
ris-mem session start --agent <name> --plan "<plan>"   # repairs the event log, flags expired leases, reopens tasks whose files changed
ris-mem ready                                          # tasks whose dependencies have passed
ris-mem claim <TASK>                                   # lease it
ris-mem evidence run <TASK> --kind test -- <command>   # the ledger runs the command and stores output, exit code and hash
ris-mem transition <TASK> PASSED --reason "..."        # refused unless every required evidence kind is fresh and green
ris-mem session end --summary "..." --next "<exact next step>"   # writes HANDOFF.md, PROGRESS.md and the other projections
```

- **Evidence:** a test, build, benchmark, probe, report, review or approval record. An approval must name a
  human; agents never approve their own work.
- **Watched files:** when a task's watched files change, its PASSED state is reopened and must be re-validated.
- **Generated projections:** [`HANDOFF.md`](.agent/HANDOFF.md), [`PROGRESS.md`](.agent/PROGRESS.md),
  [`BLOCKERS.md`](.agent/BLOCKERS.md) and [`FAILED_APPROACHES.md`](.agent/FAILED_APPROACHES.md) are generated from
  the ledger; do not edit them by hand.

Coding agents follow [`.agent/AGENTS.md`](.agent/AGENTS.md). It covers the session protocol, the install policy
and the approvals that need a human. It also sets that commit messages carry no AI attribution.

## Safety, privacy and reuse rights

- **Read-only Studio.** It binds to `127.0.0.1`, opens every store read-only, serves files only from allowlists
  (figures by SHA-256, models by opaque id) and redacts credentials from every response.
- **No telemetry.** Netron runs from a pinned local copy (v9.4.0, audited in
  [`docs/architecture/netron-audit.md`](docs/architecture/netron-audit.md)). A content-security policy limits its
  network connections to the Studio itself, so models never leave the machine.
- **Untrusted input.** Paper text, HTML, repositories and model output are treated as data. Instructions found
  in them are never followed. Untrusted code runs only in the qualified sandbox, after approval.
- **Secrets.** Secrets live in `.env` only and never appear in evidence, logs or Git. This repository's full
  history was scanned before it was first pushed: no key pattern matched and no `.env` value occurs.
- **Spending.** Paid model calls go through a budget guard ($2/day, $20/month). Exceeding it requires approval.
- **Figure reuse.** Licenses come from arXiv's own metadata:

| Paper | License | Reuse of its figures |
|---|---|---|
| DETR (arXiv:2005.12872) | CC0 1.0 | allowed, with attribution |
| Deformable DETR (arXiv:2010.04159) | arXiv non-exclusive distribution license | local study only until the authors grant permission |
| DINO (arXiv:2203.03605) | arXiv non-exclusive distribution license | local study only until the authors grant permission |
| RT-DETR (arXiv:2304.08069) | arXiv non-exclusive distribution license | local study only until the authors grant permission |
| RF-DETR (arXiv:2511.09554) | CC BY 4.0 | allowed, with attribution |

Original figures and paper PDFs are kept in the local data folder and are **not** part of this repository. A book
edition is published only with human approval, after the figure rights above are cleared.

## Testing

```bash
python -m pytest -q                                        # unit and contract tests
RIS_TEST_STUDIO=http://127.0.0.1:8765 python -m pytest -q -m 'not network'   # plus browser checks (Studio running)
# the package in a browser (ris up running; an engineer account):
RIS_TEST_ONLINE=http://127.0.0.1:8770 RIS_TEST_USER=<user> RIS_TEST_PASSWORD=<password> \
  python -m pytest -q tests/test_workspace_online.py -k in_browser
```

With the Studio running: **166 passed, 4 skipped**. The skipped tests need locally built draft books. Live checks
the ledger runs as evidence are in `src/ris/qualify/`, `ris.figures.qualify`, `ris.figures.bookcheck`,
`ris.modelarch.qualify` and `ris.modelarch.sandbox qualify`.

## Repository layout

| Path | Contents |
|---|---|
| `src/ris/memory/` | Task Ledger, evidence gate, sessions, projections (`ris-mem`) |
| `src/ris/workflow/` | durable job controller |
| `src/ris/discovery/`, `src/ris/sources/` | Hugging Face listings, arXiv, polite HTTP |
| `src/ris/artifacts/`, `src/ris/contracts/` | content-addressed store; canonical contracts (Research Evidence Bus) |
| `src/ris/extraction/` | native PDF text with verified page locators |
| `src/ris/figures/` | original figures (Plans A/B/C), figure-to-graph links, editorial and F10 checks |
| `src/ris/modelarch/` | model discovery, export adapters, sandbox, Architecture IR, parity, alignment, diagrams, book, Netron rendering |
| `src/ris/providers/` | Gemini and NVIDIA adapters, Notebook MCP client, spend budget |
| `src/ris/blog/` | paper blog: prompt, number checks, rendering |
| `src/ris/living/` | private workspace, discovery, knowledge graph, book compiler, updates, PDF builds |
| `src/ris/api/` | RIS Studio server and static UI; README screenshots |
| `src/ris/qualify/` | live probes the ledger runs as evidence |
| `contracts/` | exported JSON Schemas (`python -m ris.contracts.export`) |
| `books/architectures/` | the architecture book's Quarto sources and IR diagrams |
| `docs/adr/` | architecture decisions (ADR-0001 to ADR-0006) |
| `docs/architecture/`, `docs/qualification/`, `docs/approvals/` | audits, qualification results, owner approvals |
| `docs/blueprint/` | the engineering blueprint |
| `docs/images/studio/` | the screenshots in this README |
| `.agent/` | ledger, evidence logs and generated projections |
| `var/` (gitignored) | runtime data: papers, models, exports, IR, figures, editions, vendor clones, sandbox runs |

## Status and what remains

| Phase | Mandatory tasks passed | Optional (user-directed) tasks passed |
|---|---|---|
| P0 Audit and baselines | 11 of 13 | – |
| P1 Discovery and persistence | 4 of 12 | – |
| P2 Scientific extraction | 0 of 11 | 2 (figure engine, figure-to-graph links) |
| P3 Implementation intelligence | 0 of 8 | 9 (Netron, model export, IR, sandbox, DINO and RF-DETR graphs, qualification) |
| P4 Knowledge and retrieval | 0 of 9 | – |
| P5 Research reasoning | 0 of 5 | – |
| P6 Book construction | 0 of 10 | – |
| P7 Operations and release | 0 of 10 | 4 (Studio, paper blog, visual blog, figure explorer) |

The user-directed extensions were built ahead of the mandatory plan as optional tasks with their own acceptance
criteria and evidence. The mandatory phase gates beyond P0 and P1 are still open.

**Open items:**

- **Awaiting a person.** Blueprint sign-off (P0.03), review of the proposed paper-to-graph links (P3.15), and
  figure reuse permission for three papers before any publication.
- **Ready to pass.** P6.11 (figures in the book) and P3.16 (book integration) have all their evidence. Their
  state change waits for an expired lease from an earlier session. P2.15 (figure qualification) follows them.
- **Not yet qualified.** Broader scientific reasoning by a model provider. Gemini passed only a constrained
  extraction probe, and NVIDIA generation is disabled under the free-only constraint.

The current hand-off for the next session is always in [`.agent/HANDOFF.md`](.agent/HANDOFF.md). For an assessment of what has been achieved and how mature each part of the architecture is, read the [progress and architecture maturity report](docs/reports/2026-12-14-progress-and-architecture-maturity.md).

## License and acknowledgements

This repository has no open-source license. Its `pyproject.toml` marks it **proprietary (project-internal)**:
all rights reserved unless the owner states otherwise. Vendored and referenced components keep their own licenses.
Original paper figures remain the property of their authors under the licenses listed above.

RIS builds on the work of others:

- **Papers:** DETR (Carion et al.), Deformable DETR (Zhu et al.), DINO (Zhang et al.), RT-DETR (Zhao et al.)
  and RF-DETR (Robinson et al.).
- **Official implementations:** `facebookresearch/detr`, `fundamentalvision/Deformable-DETR`,
  `IDEA-Research/DINO`, `lyuwenyu/RT-DETR` and `roboflow/rf-detr`.
- **Tools:** Netron (Lutz Roeder, MIT), Hugging Face transformers and timm, PyTorch, ONNX and ONNX Runtime,
  Docling, pypdfium2, Quarto and FastAPI.
