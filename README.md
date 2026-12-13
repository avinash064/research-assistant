# Research Intelligence Studio (RIS)

RIS turns research papers and their implementations into evidence-backed technical books. It runs discovery,
then evidence extraction, then a knowledge layer, then book generation. Engineering progress lives in a
persistent, evidence-gated Task Ledger, not in any conversation.

This README covers the version of 14 December 2026: the **RIS Studio** dashboard, the **paper blog** and the
**model-architecture explorer** (Netron, the Architecture IR, paper-to-graph alignment and the generated
architecture book). Every screenshot below is a real capture of the local Studio. `python -m ris.api.screenshots`
takes them again.

> Status: phase P0 under Plan C (local). 21 of 99 applicable tasks have passed their evidence gates. The current
> truth is in `.agent/HANDOFF.md` and `.agent/PROGRESS.md`, which are generated from the ledger.

## Start the Studio

```bash
cd "research assistant"
../.venv-grounding/bin/ris studio --open      # http://127.0.0.1:8765, read-only, this machine only
```

The Studio only reads data. It listens on `127.0.0.1` only, serves files from a fixed allowlist, and never shows
API keys. Netron runs from a pinned local copy, and the browser blocks every connection that page tries to make
to anywhere except the Studio itself. Your models are never sent to an outside service.

## A tour of the Studio

### Overview

![Overview](docs/images/studio/01-overview.png)

Progress counts only tasks whose evidence passed its gate, never "code written". It shows each phase's mandatory
tasks, the decisions waiting on you ("Needs you"), and the tasks whose dependencies are met ("Next ready").

### Tasks & gates

![Tasks and gates](docs/images/studio/02-tasks.png)

Every ledger task, with its state, owner role, dependencies and evidence. Click a task to see its acceptance
criteria and the evidence records (commands, exit codes, file hashes) behind its state.

### Paper blog

![Paper blog](docs/images/studio/04-blog.png)

![A blog post](docs/images/studio/05-blog-post.png)

Plain-language posts about the corpus papers, written by Gemini. Every number in a post is checked against the
paper's PDF, and each key-number card shows the page it came from. Wording and interpretation are not checked, so
each post is labelled "AI-written summary, not verified evidence". To write a post for any arXiv paper:
`ris blog --arxiv <id>` (`--dry-run` shows the cost first).

### Discovery feed

![Discovery feed](docs/images/studio/03-discovery.png)

Hugging Face weekly paper listings (398 papers for 2026-W49) and the qualification runs behind them.

### Architectures

![Architectures](docs/images/studio/06-architectures.png)

One card per corpus model. Each card shows the plan the model reached:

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
*runtime_verified*. Here every tensor shape was confirmed by running the graph (897 of 897).

![IR explorer](docs/images/studio/09-detr-ir.png)

**Artifacts and checks.** Each export adapter's outcome, its output parity against PyTorch, and its configuration.
Failures and unavailable back-ends are listed with the reason; they are never hidden.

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
| RF-DETR (base) | A | Official Roboflow weights open in Netron (weights only). **In progress:** a graph from the official `roboflow/rf-detr` code in the sandbox below. |
| DINO (4-scale) | C | Architecture as stated in the paper, with page and equation locators. **In progress:** a graph from the official `IDEA-Research/DINO` code and checkpoint in the sandbox below. |

A model counts as integrated only after a real artifact of it has been opened and inspected in Netron.
`docs/qualification/architecture-qualification-v1.md` has the full checks.

### Running paper code in a sandbox

Paper repositories' own code runs only after the owner's approval (recorded in `docs/approvals/`) and only inside
a qualified macOS Seatbelt sandbox (`ris.modelarch.sandbox`). The sandbox has no network (internet, DNS or
loopback), cannot read the home folder or `.env`, writes only to its run folder, cannot start other programs, and
cannot reach the keychain or pasteboard. `python -m ris.modelarch.sandbox qualify` proves each restriction: the
action must succeed in a control run outside the sandbox and fail inside it. Packages that only the sandboxed code
needs live in `var/sandbox/site`, so the shared venv stays unchanged.

## Commands

```bash
PY=../.venv-grounding/bin/python             # shared venv (Python 3.12); do not create another
$PY -m pytest -q                             # full test suite

# Studio and blog
../.venv-grounding/bin/ris studio --open
../.venv-grounding/bin/ris blog --arxiv 2005.12872 --dry-run
$PY -m ris.api.screenshots                   # retake the README screenshots (Studio must be running)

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
