# Research Intelligence Studio (RIS)

Research Intelligence Studio lets you read a detector paper, inspect its original figures and follow the
model’s computation from input tensors to individual operators. The local Studio brings those views together
for **DETR, Deformable DETR, DINO, RT-DETR and RF-DETR**.

## What we achieved

As of 14 December 2026, all five papers have illustrated explainers and inspectable computational graphs.
Starting with DETR, you can open the authors’ architecture diagram, check its caption against the PDF, then
inspect the encoder’s attention operators in Netron. The [Studio tour](#a-tour-of-the-studio) shows each step.

| Capability | Verified result |
|---|---|
| Paper blog | Five posts with **44 original figures**, source pages, author attribution and six reading modes. [Browser checks](.agent/evidence/probes/P7.13__probe__20261213T193935334915Z.log) |
| Figure explorer | Compare two models side by side, inspect tensor flow and see which exported stage classes they share. Eight figure-to-graph links await human review. |
| Model inspection | **5 of 5 graphs** inspected in local Netron. All **7,143 tensor shapes** checked at runtime for the tested inputs. [Results and limits](#model-results-in-this-version) |
| Architecture book | Quarto produced an illustrated HTML, EPUB and 68-page PDF reference draft alongside the original editions. [Book preview](#the-generated-architecture-book) |
| Validation | **168 tests passed** with the local Studio running, including browser checks for images, reading modes and graph inspection. [Test log](.agent/evidence/tests/P7.15__test__20261213T201230648293Z.log) |

**Project status.** Under the local Plan C profile, 29 of 112 applicable tasks have passed, or 22.8% by task weight. Seven new tasks expanded the scope. Their tests and draft builds await acceptance.
The production release gate is still pending. See [progress by phase](.agent/PROGRESS.md) and the [current handoff](.agent/HANDOFF.md).

## Personal research workspace

The [Research Workspace](http://127.0.0.1:8790/) runs separately from the read-only Engineering Console.
Start the two services in separate terminals from the `research assistant/` directory.

```bash
../.venv-grounding/bin/ris studio --port 8786
# In the second terminal
../.venv-grounding/bin/python -m ris.living.workspace
```

Unlock the workspace with the local key in `var/private/workspace.key`. On macOS,
`pbcopy < var/private/workspace.key` copies it without printing it. Keep it private.
The workspace authenticates API requests and restricts writes to preferences, public search requests and
book jobs. Draft links are readable on this machine. Preferences live separately in `var/private/`.

![Choosing research interests in the local workspace](docs/images/studio/18-research-fields.png)

Choose multiple fields or subfields across ten disciplines. Add custom terms, exclusions, bookmarks and
reading progress. The feed preserves original rank and votes. It scores title overlap, controlled concepts,
methods, repository availability and observation date independently. A score describes personal relevance.
Unclassified papers remain visible. The assistant returns source passages with page links and evidence IDs.

![The local weekly discovery feed](docs/images/studio/19-personal-feed.png)

## Modern Transformer-Based Object Detection

**Theory, Mathematics, Architecture and Implementation** is a separate scientific book draft.
The [extended edition](http://127.0.0.1:8790/edition/J-56dae172ef344a83/source/_book/index.html)
covers 14 shared concepts, five detector implementations and 25 related readings. It includes all 44 original
figures from the five core papers. The [reading manifest](docs/qualification/detector-reading-v2.json)
preserves the eight held-out papers separately. See the [build and qualification record](docs/qualification/living-books.md).

![Shared foundations in the extended detector book](docs/images/studio/20-living-book.png)

In **Custom Book Generator**, select papers, repositories, depth, reading scope, content and output formats.
Preview the contents before building. Only the detector corpus currently supports book synthesis.
The **Book Edition History** lists drafts and their downloads. An update can be requested by public arXiv ID.
For recurring checks, choose an interval and subscribe to the finished job ID under **My Research Fields**.
While the workspace runs, it checks newly ingested local listings every 30 minutes and queues at most one
matching public paper per subscription interval. Ingest fresh listings with `ris discover hf`.
Review and reuse clearance remain manual. The [illustrated architecture reference](http://127.0.0.1:8790/edition/reference-04/_book/index.html)
and the original book remain separate.

## Start the Studio

```bash
cd "research assistant"
../.venv-grounding/bin/ris studio --open      # http://127.0.0.1:8765, read-only, this machine only
```

Run the command from the parent workspace with the existing Python 3.12 environment. The examples use
the populated local data directory (`var/` by default, configurable through `RIS_DATA_DIR`). A fresh checkout
does not include downloaded papers, generated posts, models or exports.

Open the [paper blog](http://127.0.0.1:8765/#/blog), [compare DETR and Deformable DETR](http://127.0.0.1:8765/#/figures/2005.12872/2010.04159)
or browse the [model graphs](http://127.0.0.1:8765/#/arch). The screenshots below show the local Studio.

Studio is read-only and listens on `127.0.0.1`. It serves allowlisted files and redacts credentials.
The pinned Netron viewer runs locally, with browser connections restricted to Studio. Reading saved posts
and inspecting models works locally. Generating new posts uses the configured provider.

## A tour of the Studio

### Overview

![Overview](docs/images/studio/01-overview.png)

Progress counts tasks that passed their evidence gates. It shows each phase's mandatory
tasks, the decisions waiting on you ("Needs you"), and the tasks whose dependencies are met ("Next ready").

### Tasks & gates

![Tasks and gates](docs/images/studio/02-tasks.png)

Every ledger task, with its state, owner role, dependencies and evidence. Click a task to see its acceptance
criteria and the evidence records (commands, exit codes, file hashes) behind its state.

### Paper blog

![Paper blog](docs/images/studio/04-blog.png)

Open a post to see its architecture figure near the top. Select an image to open it at full resolution,
or follow its page link to the cited PDF version. The authors’ captions and attribution appear separately
from the Gemini-written explanation. RIS checks numbers against the PDF. Interpretation still needs review.

![DETR reading modes, original diagram and author caption](docs/images/studio/05-blog-post.png)

Choose **Quick**, **Visual architecture**, **Maths**, **Implementation**, **Experiments** or **Full**.
The architecture view puts the original figure first. The exported graph shows stage connections and tensor
shapes, with an embedded Netron viewer for inspecting individual operators. Equations appear where available.

### Figure explorer

![Original DETR and Deformable DETR figures side by side](docs/images/studio/17-comparison.png)

Zoom, pan or open a figure in fullscreen. Choose a second paper to compare the original diagrams, model
variants, input dimensions and exported stages. The comparison uses exact stage class names. Different
implementations can perform the same function under different names.

| Paper | Original figures | Proposed figure-to-graph links |
|---|---:|---:|
| DETR | 12 | 2 |
| Deformable DETR | 6 | 2 |
| DINO | 8 | 0 |
| RT-DETR | 10 | 3 |
| RF-DETR | 8 | 1 |
| **Total** | **44** | **8** |

Each proposed link records a phrase from the authors’ caption and a matching graph module or operator.
No DINO caption met both conditions. DINO’s figures and graph remain independently available.
The [alignment code](src/ris/figures/align.py) keeps proposals separate from named reviews.
Check each paper’s reuse terms before redistributing its figures.

### Discovery feed

![Discovery feed](docs/images/studio/03-discovery.png)

Hugging Face weekly paper listings (398 papers for 2026-W49) and the qualification runs behind them.

### Architectures

![Architectures](docs/images/studio/06-architectures.png)

Each card shows the available sources for a model. These model-level labels are separate from the project’s provider profile.

| Plan | Meaning |
|---|---|
| **A** | an official or author-published artifact (weights or graph) opened in Netron |
| **B** | a graph RIS exported itself, with outputs checked against PyTorch (parity) |
| **C** | a conceptual architecture from the paper only, with page and equation locators |

Each model page has four tabs.

**Netron.** The self-hosted Netron viewer with an artifact picker (official checkpoint, Hugging Face weights,
ONNX, torch.export `.pt2`, TorchScript).

![DETR in Netron](docs/images/studio/07-detr-netron.png)

**Paper alignment.** Links run paper → equation → module → operator → source code. A link appears only when both
the paper and the exported graph contain the component. Otherwise the reason is shown (for example "training only"
for Hungarian matching). Every link stays *proposed* until a named person reviews it.

![Paper alignment](docs/images/studio/08-detr-alignment.png)

**IR explorer.** A viewer that works without Netron, built from the Architecture IR. It shows the module tree,
each operator with its input and output shapes, and the source line that produced it (taken from the exporter's
own metadata, never guessed). Each item carries its provenance: *exported*, *static_inferred* or
*runtime_verified*. For DETR, runtime execution confirmed all 897 tensor shapes.

![IR explorer](docs/images/studio/09-detr-ir.png)

**Artifacts and checks.** This tab lists export settings, comparisons against PyTorch and reasons for failed or unavailable exports.

![Artifacts and checks](docs/images/studio/10-detr-checks.png)

### Netron up close

The "open full window" link opens Netron on its own. These views show the computational graph in detail.

DETR's encoder self-attention, zoomed out. The query/key MatMul (8×625×625) feeds the Softmax, which feeds the
value MatMul:

![DETR attention block](docs/images/studio/14-netron-attention.png)

Operator inspection. Clicking the Softmax opens its properties: the axis attribute, inputs and outputs, and the
export metadata, whose stack trace ends at `transformers@4.57.1 models/detr/modeling_detr.py:515`, the softmax line in
`DetrAttention`:

![Operator inspection](docs/images/studio/15-netron-operator.png)

Deformable DETR's multi-scale deformable attention. There is one GridSample per feature level (100×100, 50×50,
25×25 and 13×13), concatenated and weighted by the attention weights:

![Deformable attention in Netron](docs/images/studio/16-netron-deformable.png)

RT-DETR in the Studio's Netron tab:

![RT-DETR in Netron](docs/images/studio/11-rtdetr-netron.png)

### The generated architecture book

`python -m ris.modelarch.book --render` builds a Quarto book (HTML and EPUB) from the IR and the alignments. The
Studio serves it at `/arch-book/`. Each model chapter has a stage diagram built from the IR, a module table,
tensor-shape explanations, an operator-level view, the paper's equations (from the arXiv LaTeX source) and source
references. Every edge label is a tensor shape from the graph.

![Book chapter diagram](docs/images/studio/12-arch-book.png)

![Book comparison chapter](docs/images/studio/12b-arch-book-comparison.png)

### Providers

![Providers](docs/images/studio/13-providers.png)

Plans A, B and C side by side (Gemini, NVIDIA, local tools). Each provider shows the qualification evidence
behind it. Keys are referred to by name only.

## Model results in this version

| Model | Plan | What was verified |
|---|---|---|
| DETR (ResNet-50) | A + B | Official checkpoint and Hugging Face weights match their recorded hashes. ONNX, torch.export and TorchScript match PyTorch (largest difference 2.3e-5). 897/897 tensor shapes confirmed at runtime. Netron shows exactly the 896 operators in the IR. |
| Deformable DETR | A + B | Exports match PyTorch. 1,793/1,793 shapes confirmed. 48 GridSample operators, which is 12 deformable-attention modules × 4 feature levels. |
| RT-DETR (ResNet-50-vd) | A + B | Exports match PyTorch. 1,198/1,198 shapes confirmed. 8,400 decoder tokens, which is 80² + 40² + 20². |
| RF-DETR (base) | A + B | Graph exported from the official Roboflow implementation. All 895 shapes confirmed. Four of five artifacts opened in Netron. |
| DINO (4-scale, ResNet-50) | A + B | Graph exported from the official IDEA-Research implementation. All 2,360 shapes confirmed. Three of three artifacts opened in Netron. |

**What the checks establish.** Netron opened 20 of 21 artifacts across the five models. The pinned viewer
could not parse `aten::promote_types` in RF-DETR’s `.pt2` file. That export passed its own output check.

DINO and RF-DETR required a separate ONNX comparison. Near-tied scores changed proposal ordering between
runtimes, so direct output comparisons failed. With PyTorch’s top-k selections held fixed, the maximum
differences were 0.000070 for DINO and 0.00049 for RF-DETR, both within the 0.001 tolerance.
These checks measure export behavior. They do not reproduce the papers’ detection accuracy.
See the [architecture qualification report](docs/qualification/architecture-qualification-v1.md).

## What remains

- **Scientific review.** The model and figure links are proposed. The local drafts require review of the scientific interpretations and image reuse terms before publication.
- **Reasoning providers.** Gemini passed a constrained public-sentence extraction probe. Broader reasoning needs qualification. NVIDIA generation remains disabled under the free-only constraint.
- **Human review.** Blueprint sign-off and paper-to-graph review are pending. See the [handoff](.agent/HANDOFF.md)
  and [blockers](.agent/BLOCKERS.md).

## Running paper code in a sandbox

Paper repositories' own code runs only after the owner's approval (recorded in `docs/approvals/`) and only inside
a qualified macOS Seatbelt sandbox (`ris.modelarch.sandbox`). The sandbox has no network (internet, DNS or
loopback), cannot read the home folder or `.env`, writes only to its run folder, cannot start other programs, and
cannot reach the keychain or pasteboard. `python -m ris.modelarch.sandbox qualify` proves each restriction: the
action must succeed in a control run outside the sandbox and fail inside it. Packages that only the sandboxed code
needs live in `var/sandbox/site`, so the shared venv stays unchanged.

## Commands

Run these from `research assistant/`. To repeat the local browser checks, start Studio in a separate terminal
and use the populated corpus with headless Chrome available.

```bash
PY=../.venv-grounding/bin/python             # shared venv (Python 3.12); do not create another
RIS_TEST_STUDIO=http://127.0.0.1:8765 $PY -m pytest -q -m 'not network' -W ignore -p no:logging

# Studio and blog
../.venv-grounding/bin/ris studio --open
../.venv-grounding/bin/ris blog --arxiv 2005.12872 --dry-run
$PY -m ris.api.screenshots                   # retake the standard Studio views (Studio must be running)

# Rebuild local figure records from the corpus, then restore links using the existing graph exports
$PY -m ris.figures.engine
$PY -m ris.figures.align

# Model-architecture pipeline (N01-N08)
$PY -m ris.qualify.netron_probe              # re-check the pinned Netron source audit
$PY -m ris.modelarch.discovery               # paper -> official repo, HF repos, checkpoints, licenses
$PY -m ris.modelarch.export [model ...]      # fetch with identity checks, run every adapter, build the IR
$PY -m ris.modelarch.align                   # paper equations and concepts -> graph modules and operators
$PY -m ris.modelarch.netron_render           # open every artifact in headless Netron (count must equal the IR)
$PY -m ris.modelarch.book --render           # architecture book, HTML + EPUB
$PY -m ris.modelarch.qualify                 # per-model Plan A/B/C qualification report
$PY -m ris.modelarch.sandbox qualify         # prove the sandbox restrictions

# Task Ledger
../.venv-grounding/bin/ris-mem session start --agent <name> --plan "<plan>"
../.venv-grounding/bin/ris-mem ready         # next READY tasks
```

Installs into the shared venv must be additive only. Run `uv pip install --dry-run` first, and do not upgrade or
downgrade packages the Grounding DINO work uses.

## Layout

| Path | Contents |
|---|---|
| `src/ris/memory/` | Task Ledger, evidence gate, sessions, projections (`ris-mem`) |
| `src/ris/workflow/` | durable job controller (the only workflow authority) |
| `src/ris/discovery/`, `src/ris/sources/` | Hugging Face listings, arXiv, polite HTTP |
| `src/ris/artifacts/`, `src/ris/contracts/` | content-addressed store, canonical contracts (REB v1) |
| `src/ris/extraction/` | native PDF extraction with verified locators |
| `src/ris/providers/` | Gemini text and Notebook MCP clients, spend budget |
| `src/ris/blog/` | paper blog: prompt, number checks, rendering |
| `src/ris/living/` | private workspace, discovery, evidence projection, compiler, update review and PDF builds |
| `src/ris/figures/` | original graphics, PDF regions, captions, source pages and graph links |
| `src/ris/modelarch/` | discovery, export adapters, Architecture IR, alignment, diagrams, book, Netron rendering, sandbox |
| `src/ris/api/` | RIS Studio server and static UI; README screenshots |
| `src/ris/qualify/` | live probes the ledger runs as evidence |
| `books/architectures/` | generated architecture book (Quarto sources; `_build` is generated) |
| `docs/adr/`, `docs/architecture/`, `docs/qualification/`, `docs/approvals/` | decisions, audits, results, owner approvals |
| `docs/images/studio/` | the screenshots in this README |
| `.agent/` | ledger, evidence and generated projections |
| `var/` (gitignored) | runtime data: models, exports, IR, vendor clones (Netron, DINO, RF-DETR), sandbox runs |

## Claude Code integration

`.mcp.json` registers the Gemini Notebook MCP server (`gemini-notebook-api`). A `headersHelper` mints a
short-lived ADC token on demand. Prerequisites are listed in `docs/adr/ADR-0004-gemini-notebook-mcp-workspace.md`.
