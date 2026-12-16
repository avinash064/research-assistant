# Research Intelligence Studio

Research Intelligence Studio (RIS) is a macOS app for reading scientific papers, tracing claims to their sources, inspecting model graphs and building illustrated research books. The desktop app and local website use the same library.

**Looking for the architecture?** Start with the [system diagram](#system-architecture), follow [a paper from search to publication in the library](#from-search-to-paper-blog), or trace [how a book is built and updated](#book-generation-and-revision-workflow).

**Already installed?** Open **RIS Studio.app** on your Desktop and sign in with your RIS account. Start in **All Papers**. If the local service is running, you can also open the [paper catalog](http://127.0.0.1:8770/#/catalog) in a browser.

**New to RIS?** The [user manual](docs/USER_MANUAL.md) ([PDF](docs/USER_MANUAL.pdf)) walks through every page with screenshots, on the Mac and on a phone.

**First time setting up the project?** See [Installation](#installation). The Mac app uses the original project folder, its Python environment and the local database. Keep those in place.

![RIS Studio showing published architecture diagrams beside an exported detector model](docs/images/studio/architecture-library.png)

*The architecture explorer separates diagrams published by the authors from computational graphs exported and inspected locally. Screenshots show the collection at the time of each check.*

## Guide

- [What is in the library](#what-is-in-the-library) · [Desktop controls](#desktop-controls) · [First walkthrough](#first-walkthrough)
- [Search and analysis](#search-and-analysis) · [Paper Blog](#paper-blog) · [Figures and comparisons](#figures-and-comparisons)
- [Architecture and Netron](#architecture-and-netron) · [Research Workspace](#research-workspace) · [Books and editions](#books-and-editions)
- [Installation](#installation) · [Accounts and access](#accounts-and-access) · [Other devices on your tailnet](#other-devices-on-your-tailnet) · [Configuration](#configuration)
- [How RIS works](#how-ris-works) · [Storage and backups](#storage-and-backups) · [Troubleshooting](#troubleshooting)
- [Testing and evidence](#testing-and-evidence) · [Development](#development) · [Limitations](#limitations) · [Licenses and credits](#licenses-and-credits)

### Architecture and workflow guide

- [System architecture](#system-architecture) · [From search to Paper Blog](#from-search-to-paper-blog) · [Choosing a reasoning plan](#choosing-a-reasoning-plan)
- [Retrieval and private questions](#retrieval-and-private-questions) · [From a paper diagram to a computational graph](#from-a-paper-diagram-to-a-computational-graph)
- [Book generation and revision workflow](#book-generation-and-revision-workflow) · [Job state and recovery](#job-state-and-recovery) · [Local API](#local-api)

## What is in the library

**16 December 2026, host check.** PostgreSQL contained 283 distinct papers with public provider records and 419 public sections. The public Paper Blog query returned 37 current posts, including 23 V3 and 14 earlier posts. The Expansion snapshot contained 283 records. Counts vary by account and revision.

**Earlier full collection audit.** This snapshot was measured on **14 December 2026 at 23:48 IST** against the local shared collection. The totals change as people search, analyse papers and add revisions. Account permissions can change what you see.

| Collection | Local snapshot | What the count means |
|---|---:|---|
| All Papers | 243 | Catalog records. Some contain only metadata and a link to the publication. |
| Paper Blog | 30 | One entry per analysed paper, including 11 V3 and 19 earlier V2 entries. |
| Figures | 28 papers | 120 image entries, including the 44 original detector figures, plus 99 caption-only entries. |
| Architectures | 30 entries | Five exported models, five additional papers with architecture diagrams, and 20 other paper records. |
| Detector graphs | 7,013 operators | Five ONNX graphs with 6,951 operators carrying source references. |
| Tested tensor shapes | 7,143 | Runtime checks on the recorded test inputs across the five detectors. |

A catalog record, a downloaded PDF, a written analysis and an executable model are separate things. Adding a paper to the catalog does not automatically download its PDF or run its repository.

## Desktop controls

The Mac window opens **All Papers**. Use the top bar or **View** menu to change sections. The links below open the same local service in a browser. Desktop and browser sign-ins are separate.

| Shortcut | Section | Use it to |
|---|---|---|
| ⌘1 | [All Papers](http://127.0.0.1:8770/#/catalog) | Find a saved work by title, author or identifier. Filter by blog availability. |
| ⌘2 | [Search](http://127.0.0.1:8770/#/search) | Search public literature or retrieve passages from shared memory. |
| ⌘3 | [Paper Blog](http://127.0.0.1:8770/#/blog) | Read technical analyses, summaries and previous versions. |
| ⌘4 | [Figures](http://127.0.0.1:8770/studio/#/figures) | Inspect original figures, captions and side-by-side comparisons. |
| ⌘5 | [Architectures](http://127.0.0.1:8770/studio/#/arch) | Filter diagrams and exported graphs, then open Netron. |
| ⌘6 | [Workspace](http://127.0.0.1:8770/workspace) | Set interests, manage reading progress and build books. |
| ⌘7 | [Studio](http://127.0.0.1:8770/studio/) | Inspect engineering progress, evidence, provider checks and project documents. |

The **Figures, Architectures and Studio** desktop shortcuts open engineering views and require an engineer account on the Mac. Other readers can open permitted figures and graphs through Workspace. Use **⌘[** and **⌘]** to navigate, **⌘R** to reload and **⌘Q** to quit. External publication links open in the default browser. Save downloads through the macOS save panel.

Closing the window leaves the shared service available for background jobs. Sign out before handing the Mac to another person.

## First walkthrough

Use DETR to follow one paper from its published evidence to an exported model.

1. Press **⌘1**, enter `2005.12872` and choose **Read blog**. The paper title opens the reader directly.
2. Open **Original Paper** to check the paper version. Choose **Scientific Figures** to inspect the figures and follow their page links.
3. Open **Architecture and Netron** and follow the Studio link. In Netron, select an operator to see its inputs, outputs and attributes.
4. Open **Paper alignment** to inspect proposed links between paper passages, equations, modules and lines of code. Use **IR explorer** for the operator and tensor records.
5. Open [DETR beside Deformable DETR](http://127.0.0.1:8770/studio/#/figures/2005.12872/2010.04159) and compare the two architectures.
6. Press **⌘6** and open **Custom Book Generator** to choose library papers or create a detector study.

## Search and analysis

| Question | Where to start | What happens |
|---|---|---|
| Do I already have this paper? | **All Papers** | Filters the records visible to your account locally. |
| What has been published recently? | **Search** | Sends the submitted query and filters to public providers. |
| Where did a paper discuss this method? | **Search → Ask shared memory** | Retrieves passages from indexed papers with source references. |
| What matches my interests? | **Workspace → Personalized Discovery Feed** | Ranks the local feed using saved topics, exclusions and other preferences. |

Live search combines arXiv, OpenAlex, Semantic Scholar, Crossref and Hugging Face Papers. Check each provider's status when a result looks incomplete. A timeout, quota or rate limit can reduce coverage. Ranking estimates relevance. Popularity and scientific quality require separate judgment.

### Analyse an arXiv paper

1. Choose a result with an arXiv ID. Review its abstract and publication links.
2. Select **Analyse (Plan C)** if an analysis is missing. The job fetches the public paper, parses its sections, indexes the content and prepares summaries and a blog.
3. Watch the status line for the job ID and processing stage. Reopening a matching completed analysis reuses stored work.
4. Choose **Follow for new revisions** to include the paper in periodic checks. **Version History** keeps earlier artifacts accessible.

DOI and OpenAlex records can be browsed and opened at their sources. The current analysis and revision workflow uses arXiv identifiers. Source retrieval needs a network connection. Local analysis can also require an initial model download for embeddings.

## Paper Blog

![Paper Blog showing illustrated detector posts, edition badges and filters](docs/images/studio/04-library.png)

Filter by title, identifier or edition. The library prefers V3 and falls back to V2 for earlier papers. While visible, it checks for newly completed analyses every 15 seconds. The packaged Studio's **Paper blog** menu opens this same library.

| Reader view | What to inspect |
|---|---|
| Quick, Technical and Research Summary | Three reading depths generated from the same paper representation. |
| Full Technical Blog | Up to 19 sections covering motivation, methods, mathematics, figures, implementation, evaluation and future work. |
| Mathematics | Equations, variable definitions and stated dimensions where available. |
| Scientific Figures | Captions, references in the text, available images and source-page links. |
| Architecture and Netron | Model evidence, dimension information and links to available exported graphs. |
| Implementation | Links extracted from the paper and available training or inference passages. Verify repository identity before relying on a link. |
| Experimental Results | Author-reported values and ablations. Inspect the dataset, metric and conditions alongside each value. |
| Related Research and Version History | Related papers, revision history, generation mode and stored versions. |

**Reading the evidence.** Plan C uses local parsing, extraction and templates. An author quotation describes what the paper reports. A measured runtime result describes a check RIS actually ran. A proposed alignment still needs review. A section marked **Needs Plan A** requires a model-generated explanation. Missing evidence can also mean the parser could not extract it.

The five original detector explainers remain available through **Read the original illustrated explainer** in the local engineer's figure gallery. Their six reading modes are Quick, Visual architecture, Maths, Implementation, Experiments and Full.

<details>
<summary>See the original illustrated DETR reader</summary>

![DETR reader with original diagram, page reference and attribution](docs/images/studio/05-blog-post.png)

</details>

## Summaries, Blog V3 and local models

The V3 pipeline builds three summary levels and a 19-section technical blog from one parse of the paper and one shared scientific representation.

- **Quick, technical and research summaries** (S1, S2, S3) differ in depth: S3 adds the training setup, ablations,
  positioning and the evidence base.
- **Blog V3** fills a section only when the paper supports it, for example motivation, formulation, equations with the
  authors' variable definitions and stated shapes, original figures with the sentences that cite them, values from the
  papers' result tables with their captions, limitations and directions. Other sections say why they are empty
  ("no exported model graph", "the paper does not propose a neural architecture"). Equations are shown as MathML.
- **The reader** (open a paper in RIS Online) has twelve tabs: the three summaries, the blog, the paper, mathematics,
  figures, architecture and Netron, implementation, results, related research and version history. **Follow** checks
  the paper for new arXiv revisions; a new revision regenerates only the sections whose sources changed.

### Who writes the explanations?

| Plan | Engine | Status |
|---|---|---|
| C | Extracts the paper's own sentences, equations, figures and table values | default for everyone |
| A | Gemini (hosted), eligible engineers | Requires a confirmed free key and remaining quota |
| L | a local model on this Mac (Qwen3.5-4B, 4-bit, MLX-LM) | [Tested on three papers](docs/qualification/plan-l-qwen3.5-4b.md). Human evaluation is pending. |
| B | an approved hosted alternative | none approved |

```bash
python -m ris.llm.engine start qwen3.5-4b     # local engine on 127.0.0.1:8090 (separate MLX-LM environment)
python -m ris.llm.qualify qwen3.5-4b          # qualification: units, speed, memory, reuse, fallback to Plan C
python -m ris.llm.engine report               # model registry and task routing
python -m ris.llm.engine stop                 # release the model's memory
```

RIS labels model explanations and screens numerical claims against the supplied sections.
Quality is measured with automatic proxies only until the human-reviewed evaluation set exists
(ledger tasks P0.18 and P2.06). See ADR-0008 for the Plan L design and its open decisions.

## Figures and comparisons

![Two published detector diagrams and their linked model information](docs/images/studio/17-comparison.png)

Use **Paper** to pick an edition and **Compare with** to add a second one. Move between figures with the arrows or selector. Drag to pan, zoom, choose **Fit**, or open the figure full screen. A **Caption only** entry links back to the paper when RIS has no displayable image. A paper with no extracted figures remains accessible through All Papers.

The packaged Figures and Architectures indexes check for new visible analyses every 20 seconds while open. The original detector manifests preserve the authors' printed figure numbers, including lettered appendix figures. When both papers have exported graphs, the comparison also shows stage flow and shared, added or removed class names. Two implementations can perform the same function under different class names.

For the original five papers, RIS collects source artwork, PDF regions and page renders where available. The [figure verification report](docs/qualification/figures-v1.md) covers the 44 original figures. Its results do not extend automatically to newly analysed papers. Eight caption-to-graph links remain proposals.

## Architecture and Netron

Choose **Computational graphs** in the Architectures filter to narrow the list to executable model artifacts. **Paper diagrams** shows published diagrams for papers without exported graphs. **Paper only** keeps other analyses discoverable.

![DETR computation graph in the embedded Netron viewer](docs/images/studio/07-detr-netron.png)

<a id="model-results"></a>

| Model | ONNX operators | Operators with source | Shapes verified | Available Netron graph formats |
|---|---:|---:|---:|---|
| [DETR](http://127.0.0.1:8770/studio/#/arch/detr-r50) | 896 | 896 | 897 | ONNX, PT2, TorchScript |
| [Deformable DETR](http://127.0.0.1:8770/studio/#/arch/deformable-detr) | 1,755 | 1,742 | 1,793 | ONNX, PT2, TorchScript |
| [DINO](http://127.0.0.1:8770/studio/#/arch/dino-4scale) | 2,298 | 2,273 | 2,360 | ONNX, TorchScript |
| [RT-DETR](http://127.0.0.1:8770/studio/#/arch/rt-detr-r50vd) | 1,184 | 1,178 | 1,198 | ONNX, PT2, TorchScript |
| [RF-DETR](http://127.0.0.1:8770/studio/#/arch/rf-detr-base) | 880 | 862 | 895 | ONNX, TorchScript |

### Inspect a model

- **Netron** opens the default ONNX graph. Use the artifact buttons inside Studio to switch formats. V3 links for different formats currently land on the same model page. A weights file may show parameters alone.
- **Paper alignment** connects source passages and equations with candidate modules or operators. Nineteen mappings await human review. Training-only concepts such as matching and losses can be absent from an inference export.
- **IR explorer** opens RIS's intermediate representation of modules, operators, tensors, shapes and source locations. A source location may refer to the implementation used for the export, such as Transformers or timm.
- **Artifacts and checks** records provenance, file hashes and runtime checks. Look here before interpreting a discrepancy.

<details>
<summary>See examples of paper alignment, graph inspection and artifact checks</summary>

![Proposed paper-to-module links](docs/images/studio/08-detr-alignment.png)
![DETR intermediate representation explorer](docs/images/studio/09-detr-ir.png)
![Recorded graph artifacts and checks](docs/images/studio/10-detr-checks.png)
![Attention operations in Netron](docs/images/studio/14-netron-attention.png)
![Deformable attention graph](docs/images/studio/16-netron-deformable.png)

</details>

### What the model checks establish

The five ONNX exports were compared with PyTorch on recorded inputs. **DINO and RF-DETR have conditional parity**. Near-tied proposal scores can change the top-k selection or ordering across runtimes. The downstream comparison holds PyTorch's selection fixed. These tests check export fidelity and tensor shapes. Reproducing the papers' detection accuracy requires separate evaluation.

Netron opened 13 of 14 graph files in the format audit. The pinned viewer rejects RF-DETR PT2 at `aten::promote_types`. DINO has no PT2 graph in this collection. The broader [architecture qualification](docs/qualification/architecture-qualification-v1.md) counts weight files too, which explains its result of 20 out of 21 artifacts.

## Research Workspace

![Research interests, filters and reading depth in the workspace](docs/images/studio/18-research-fields.png)

1. In **My Research Fields**, select disciplines and subfields. Add custom topics, exclusions and preferred content. Choose overview, technical or advanced reading depth and select **Save interests**.
2. Open **Personalized Discovery Feed**. Switch between daily and weekly listings. **Historical search** sends the submitted keywords to the selected public source.
3. In **Research Library**, track reading progress, followed papers, bookmarks, recent reading, private notes and collections. The library follows your visible paper catalog and keeps bookmarked feed items. Changes sync on focus and every 15 seconds.
4. Use **Research Assistant** to find supporting passages. Follow the evidence links and check the original context before citing a result.
5. Open **Custom Book Generator** and **Book Edition History** to create and review editions.

Preferences, progress and subscriptions belong to your account. Identical book requests can share one build. A user sees editions they requested or received access to through a team.

## Books and editions

![Shared foundations from the transformer detector study book](docs/images/studio/20-living-book.png)

### From my library

1. Open **Workspace → Custom Book Generator → From my library**. Select a research field or choose **Custom field** and enter your own. Enter a topic for the book title.
2. Search the visible catalog by title, paper ID or author. Filter to analysed, bookmarked or followed papers. Select up to 50 papers. Each selection adds a chapter. Use the arrows to change the order.
3. Choose abstracts, Paper Blog excerpts and notes, scientific figures and architecture material independently. **Preview contents** shows the available excerpts and image counts for each paper. A paper with no selected material appears as a citation.
4. Choose HTML, EPUB or PDF and select **Build draft**. Open the result in **Book Edition History**.

By default the generator assembles saved material locally. The field and topic label the private collection. Image availability depends on the selected Paper Blog edition.

Choose a [reasoning plan](#choosing-a-reasoning-plan) before building. **Gemini deep analysis** requires an engineer account and, over the tailnet, a separate remote grant. Preview uses saved material. Building can fetch public arXiv sections or look up a DOI in OpenAlex. RIS sends only public paper passages to Gemini. Your reading topic and private text stay local. Use only a key you have confirmed is free. RIS limits requests and estimated usage, but cannot determine your billing status.

The generator checks each explanation against a short matching phrase and screens unsupported numbers. Verify interpretations in the paper. Book Edition History shows the evidence available for each chapter. A quota response stops further Gemini calls for that build. RIS can reuse cached results or run the installed local model (Plan L) and labels the source. **Retry missing analysis** creates a new draft. A paper without usable text can still appear as a citation. This mode does not invent diagrams or export new models.

### Detector study

1. Choose **Workspace → Custom Book Generator → Detector study**. Enter a reading topic, select depth and choose selected, foundations or extended coverage.
2. Select detector papers and repositories. Include original figures, diagrams, mathematics, code, Netron links and experiments as needed.
3. Select HTML, EPUB or PDF. Choose **Preview contents**, check the chapter plan and select **Build draft**.
4. Open **Book Edition History** to see your jobs, chapter drafts and granted reference editions. The requested job appears first, even when RIS reuses an existing build. Active jobs refresh every 2.5 seconds while visible. Use **Refresh jobs** for an immediate check. Open a completed edition through its format link. Interactive Netron links belong to HTML.
5. To revise a successful draft, expand **Propose a chapter update**, enter a public arXiv ID and choose **Request review draft**. Compare the new edition with the earlier one before accepting any change.

Choose **Retry build** on a failed study draft or **Build next edition** on a completed one. Each draft has one successor, so repeated clicks return the same job. To continue, use the newest draft. Earlier files stay intact.

For recurring review drafts, add the completed job ID to **Book subscription job IDs** under **My Research Fields**. The running service checks subscriptions periodically, normally every 30 minutes. A requested update remains a draft. Publication requires separate review and reuse clearance.

### Recorded editions

| Edition | Evidence |
|---|---|
| Architecture reference | [Quarto sources](books/architectures/) include per-model chapters, stage diagrams, tensor tables, equations and comparisons. |
| Illustrated reference 08 | The [67-page PDF report](docs/qualification/book-figures-reference-08.md) records all 44 figures passing the placement, caption and attribution checks. |
| Modern Transformer-Based Object Detection | The [living books report](docs/qualification/living-books.md) covers a 73-page draft with five detector implementations, 25 related readings and 14 shared concepts. |
| Mask DINO update | A separate 75-page candidate changed foundations and synthesis while seven other chapter source hashes stayed identical. |

## Installation

### Existing Mac installation

Open **RIS Studio.app** on the Desktop. The app checks the local service on port **8770** and starts it if necessary. If macOS asks for Desktop folder access, RIS needs it to read the project and local data stored there.

To use the browser instead, open Terminal in the repository root, the folder containing `pyproject.toml`, and run the following. The command examples throughout this guide assume this working directory and the shared environment.

```bash
export PATH="$PWD/../.venv-grounding/bin:$PATH"
python -V
python -m ris.scimem.server status
```

If the service is already running, open [RIS Online](http://127.0.0.1:8770/). Otherwise start it with the following command.

```bash
ris up --open
```

The engineering-only `ris studio` command runs a standalone, read-only console over the original local manifests. Use the packaged app or `ris up` for the combined library, account system, live analyses and Workspace.

### Set up from source

**A clean checkout contains code, documentation and manifests.** The live PostgreSQL database, accounts, original downloads, model weights, exports, private books and tool installations live outside Git. To reproduce an existing collection, restore its coordinated backup. A new database starts empty.

| Component | Tested installation or purpose |
|---|---|
| macOS and Swift | Apple silicon, macOS 27, Swift 6.4, AppKit and WebKit. The build script also uses Git, `iconutil`, `sips` and `codesign`. |
| Python | 3.12.16 in the shared sibling directory `../.venv-grounding`. Package metadata supports Python 3.12 and 3.13. |
| PostgreSQL | PostgreSQL 18 with pgvector and the Python `psycopg` driver. The project manages a separate cluster on loopback port 54329. |
| Online app | FastAPI, Uvicorn and the packages in [pyproject.toml](pyproject.toml). The database driver is an additional dependency. |
| Retrieval and model tools | PyTorch 2.8.0, torchvision 0.23.0, Transformers 4.57.1, timm 1.0.22, Hugging Face Hub and the ONNX packages. |
| Documents | pypdfium2, Pillow and Docling for PDF text, layout and images. Quarto 1.11.9 for math rendering and books. Local TinyTeX for PDF output. |
| Model viewer | Pinned Netron source at `var/vendor/src/netron/source/`. See the [Netron audit](docs/architecture/netron-audit.md). |

**1. Check the shared environment.** In this workspace RIS shares Python with another project. Inspect the proposed dependency changes first. Preserve the other project's installed versions. The package extras alone do not install the entire scientific toolchain.

```bash
export PATH="$PWD/../.venv-grounding/bin:$PATH"
test -x ../.venv-grounding/bin/python
uv pip install --dry-run --python ../.venv-grounding/bin/python -e ".[pdf,studio,models]" "psycopg[binary]" pytest
```

If the plan is additive and compatible, install those packages and check the existing scientific dependencies.

```bash
uv pip install --python ../.venv-grounding/bin/python -e ".[pdf,studio,models]" "psycopg[binary]" pytest
python -c 'import ris, psycopg, fastapi, torch, torchvision, transformers, timm, huggingface_hub, PIL, docling'
```

**2. Initialize a new development database.** Skip this section for an existing library. Install the database tools if missing. The initialization command creates and starts a project-specific cluster. The migration command creates the schema before the first account is added.

```bash
brew install postgresql@18 pgvector
python -m ris.scimem.server init
python -c 'from ris.scimem import db; c = db.connect(); print(db.migrate(c)); c.close()'
python -m ris.online.app adduser researcher "Local Researcher"
```

Choose a unique password of at least 10 characters at the prompt. The example account name is a placeholder. For a trusted operator who needs the engineering views, grant the engineer role.

```bash
python -m ris.online.app grant-role researcher engineer
ris up --open
```

**3. Populate the collection.** Use Search to register papers and **Analyse (Plan C)** for supported arXiv works. Existing detector assets require a separate preparation process described under [Development](#development). The original book corpus is pinned in the [corpus manifest](docs/qualification/corpus-v1.json).

### Build or update the desktop app

The [build script](desktop/build.sh) compiles the native window, generates an icon, copies tracked backend and frontend files and signs the bundle locally. Run it from the project root. Quit the existing desktop window before replacing the bundle.

```bash
desktop/build.sh "$HOME/Desktop"
codesign --verify --deep --strict "$HOME/Desktop/RIS Studio.app"
open "$HOME/Desktop/RIS Studio.app"
```

Without a destination, the build goes to `var/desktop/`. The app records the project path at build time and uses the sibling Python environment. Rebuild after moving the project. The app is locally signed, uses the host's installed dependencies and is intended for this Mac. It has no Apple notarization or portable data installer.

A running backend can continue serving its earlier code after a rebuild. Finish active jobs, stop the old RIS process gracefully and reopen the app. See [Troubleshooting](#troubleshooting).

## Accounts and access

- **Reader account.** Search, browse the visible catalog, use local analysis and manage a personal workspace.
- **Engineer account.** Includes the read-only Studio views on the local host. A remote browser cannot use these views solely by having the role.
- **Visibility.** Shared analyses have global, team or user scope. Public-source analyses may be reused by other accounts. Workspace preferences and book access are managed separately.
- **Sign-in.** RIS stores salted password hashes. Session tokens expire after 12 hours. Use a new sign-in after expiry. The retired single-user workspace key cannot sign in to this app.

Existing administrators can manage accounts from the project directory. Substitute the intended user and team identifiers. Account creation prompts for a password. Grant engineer access only when appropriate.

```bash
python -m ris.online.app adduser reader "Research Reader"
python -m ris.online.app addteam vision "Vision Group" reader
# To grant engineering access
python -m ris.online.app grant-role reader engineer
```

To remove the role later, run the following command.

```bash
python -m ris.online.app revoke-role reader engineer
```

The earlier single-user workspace can be imported once for a named owner with `python -m ris.online.app import-workspace USER_ID`. Verify the destination account before importing private books or preferences.

## Other devices on your tailnet

The Mac can serve the library and its local language model to your other devices over Tailscale, privately (Tailscale
Serve, never Funnel). The full guide is [deploy/README.md](deploy/README.md).

- **Library:** `https://<mac>.<tailnet>.ts.net/` with your RIS account: search, All Papers, summaries, blogs,
  permitted figures, Netron and exported graphs, Architecture IR, the Workspace and your books. Studio, administration and model management stay on the Mac. Remote Plan A requires an engineer account explicitly listed in `var/online/remote-gemini.json` and confers no remote engineering role.
- **Local model:** an OpenAI-compatible API at `https://<mac>.<tailnet>.ts.net:8443/v1`, with a per-device API key
  (`python -m ris.llm.gateway add-key <device> --save <file>`), model `qwen3.5-4b`.
- **Services:** `deploy/ris-service.sh install` runs RIS and the model as login services (they restart after a crash);
  `serve-on` turns on Tailscale Serve only after the access-control tests pass; `status`, `health`, `logs`,
  `rollback`, `serve-off` and `uninstall` undo or inspect each part.

### Verify a private deployment

Run these checks on the Mac from the repository root. The status command prints the address for your own tailnet.

```bash
deploy/ris-service.sh status
deploy/ris-service.sh health
```

On 16 December 2026 both private HTTPS routes responded from the host Mac. The research listener returned 404 for Studio. The [tailnet acceptance report](docs/qualification/tailnet-server-acceptance.md) records the host-side checks. Test from a separate authorized device before relying on remote access. Use the [deployment guide](deploy/README.md) for client checks, key creation and revocation.

If the status command cannot find the login services but the listeners are healthy, inspect the current processes and launchd session before starting another copy. A live HTTP response confirms availability now. It does not prove that the services will restart after login.

## Configuration

| Setting | Purpose |
|---|---|
| `RIS_REPO_ROOT` | Project root for the ledger, book sources and documentation. |
| `RIS_DATA_DIR` | Runtime directory. Defaults to `var/` under the project. The native launcher sets this to the project's `var/`. |
| `RIS_SCIMEM_PORT` | Local PostgreSQL port, default 54329. Must agree with the initialized cluster. |
| `RIS_SCIMEM_DSN` | Optional database connection override for the Python client. Treat it as a secret. The normal desktop setup uses the managed local cluster. |
| `RIS_QUARTO` | Path to the Quarto executable when it is outside the standard lookup locations. |
| `HF_TOKEN` | Optional authentication for Hugging Face downloads. |
| `GEMINI_API_KEY`, `RIS_PLAN_A_MODEL` | Optional Gemini access and model selection for deeper analysis. |
| `NVIDIA_API_KEY` | Optional adapter configuration. NVIDIA generation remains outside the current free-only setup. |

### Network use and costs

Plan C builds analyses without a hosted language model. Public search, source downloads and metadata refreshes can still use the network. The embedding loader expects a locally cached MiniLM snapshot. **Ask shared memory** searches indexed content. Keep confidential text out of public search requests.

The current project allows free calls only. Gemini is the only provider confirmed for free use here. Treat a quota response as a reason to use Plan C or wait. Budgets do not guarantee that an API call is free. Plan A can be unavailable, and broad model reasoning remains unqualified. Do not put API keys, account passwords, session tokens, private connection strings or database credentials in Git or screenshots.

The labels **Plan A**, **Plan B** and **Plan C** depend on the view. In analysis they identify hosted or local generation paths. In model inspection they distinguish official artifacts, RIS exports and paper-only evidence. Figure extraction separately records source artwork, PDF regions and rendered alternatives.

## How RIS works

RIS runs as a **modular monolith** on the Mac. The desktop window and web browsers send requests to one Python application. Its modules share paper identifiers, permissions and job handling. PostgreSQL holds the searchable scientific records. The filesystem holds source bytes, model files and rendered editions. Quarto and the local language model run as separate processes when needed.

For example, opening DETR in three places gives you three views of the same work. **Paper Blog** explains the paper, **Architecture Explorer** exposes the exported computation, and **Workspace** can include the analysis in a book. Each view depends on different evidence. A diagram can be available long before a runnable model exists.

### System architecture

```mermaid
flowchart TB
    Local["Desktop and Mac browser"] --> Host
    Device["Tailnet browser"] -->|HTTPS 443| Reader
    Client["Inference client"] -->|HTTPS 8443| Gateway
    subgraph Mac["Mac mini"]
        subgraph App["RIS server · one process"]
            Host["8770 · Local app"] --> Library["Research API and Workspace"]
            Host -->|Local engineer| Studio["Studio and Netron"]
            Reader["8771 · Research only"] --> Library
            Library --> Jobs["Paper and book jobs"]
            Jobs --> Queue["Inference scheduler"]
            Gateway["8780 · API key"] --> Queue
        end
        Library --> PG[("PostgreSQL and pgvector · 54329")]
        Jobs --> PG
        Jobs --> Files["Artifact store"]
        Jobs --> Books["Quarto editions"]
        Queue --> MLX["MLX-LM · 8090"]
    end
    Files -->|New paper files| Drive["Expansion"]
    MLX -->|Weights| Drive
    PG -->|Public snapshot| Drive
```

Tailscale Serve terminates HTTPS on ports 443 and 8443. The diagram shows the private server configuration in [serve.py](src/ris/online/serve.py). A desktop-only launch can have fewer listeners. All five numbered application, model and database ports above bind to loopback in the server configuration. Tailscale Serve forwards only the two research and inference routes.

| Entry point | Authentication | What happens after access is granted |
|---|---|---|
| Desktop or local browser on 8770 | RIS account | Read papers and use Workspace. Local engineers can inspect Studio, administer limits and manage models. |
| Private HTTPS on 443 → 8771 | Tailnet access and RIS account | Read permitted scientific content, open exported graphs, analyse papers and work with granted books. Studio and administrative routes remain unavailable. |
| Private HTTPS on 8443 → 8780 | Tailnet access and a RIS inference key | List allowed models or submit chat completions. A key gives no library session or access to a reader's books. |
| Internal model on 8090 | Called by RIS on the Mac | Execute inference. Clients should use the gateway so queuing, limits and model selection apply. |
| PostgreSQL on 54329 | Project database connection | Persist identities, source records, sections, vectors, analysis versions, account preferences and grants. |

**Where the code lives.** [desktop/main.swift](desktop/main.swift) owns the window. [app.py](src/ris/online/app.py) authenticates requests and mounts the reader and Studio routes. [workspace.py](src/ris/living/workspace.py) handles preferences, plans and edition access. The [workflow controller](src/ris/workflow/jobs.py) manages durable execution. The [gateway](src/ris/llm/gateway.py) and [scheduler](src/ris/llm/scheduler.py) coordinate local inference.

### From search to Paper Blog

Follow a request for **End-to-End Object Detection with Transformers** through the system. Its canonical paper ID is `arxiv:2005.12872`. The identifier stays stable across revisions.

1. **Find the paper.** Search public sources or open [DETR in the local reader](http://127.0.0.1:8770/#/paper/arxiv:2005.12872). The [registry](src/ris/online/registry.py) preserves provider identifiers and prefers arXiv, DOI, OpenAlex and Semantic Scholar IDs in that order. A catalog entry can exist with metadata alone.
2. **Request a result.** Choose the V3 blog and Plan C. RIS resolves the requested revision and looks for a visible artifact matching the requested output, processing versions and generation settings. The reader can use the same API for summaries.
3. **Reuse or queue.** An accessible cache hit returns an artifact ID with zero generation calls. On a miss, RIS checks the daily analysis allowance and submits a durable job. Equivalent concurrent requests can share the same job.
4. **Collect evidence.** The worker checks source permissions, fetches the revision, parses sections and stores permitted text or excerpts. It records source references and indexes passages. Retained bytes are addressed by their SHA-256 digest so duplicate content can be reused.
5. **Build the article.** A [shared representation](src/ris/online/representation.py) collects equations, figure references, experimental observations and other extracted material. [Blog V3](src/ris/online/blog_v3.py) uses it for summary levels and article sections. A missing source remains a visible gap. A model explanation is labelled separately.
6. **Read the result.** The client checks job status and loads the artifact. The [blog library](src/ris/online/library.py) selects one current entry per visible paper directly from valid artifacts. A new analysis can appear without a manual rebuild of a second blog index.

```mermaid
sequenceDiagram
    participant R as Reader
    participant A as RIS API
    participant D as PostgreSQL
    participant W as Workflow controller
    R->>A: Request blog.v3 for a paper and plan
    A->>D: Resolve access, revision and cached artifact
    alt Visible result exists
        D-->>A: Artifact ID
        A-->>R: Ready, zero generation calls
    else Analysis required
        A->>W: Submit or join equivalent job
        W-->>A: Job ID
        A-->>R: Pending
        W->>W: Parse, extract and validate evidence
        W->>D: Store sections and versioned results
        R->>A: Check job status
        A-->>R: Result or failure state
        R->>A: Request authorized artifact
        A->>D: Check visibility and read content
        A-->>R: Article, provenance and figure references
    end
```

**Why the latest post matters.** The list prefers V3 over the older blog format. Within a format it orders revisions numerically, then prefers a Gemini result on the same revision, then uses creation time and artifact ID. Rebuilding V3 for v1 after v3 therefore leaves v3 on top. Open **Version History** to compare alternatives. The [followed-paper checker](src/ris/online/updates.py) queues a Plan C analysis when it finds a newer arXiv revision. An unchanged model explanation can be reused when its exact input and model identity still match.

### Choosing a reasoning plan

| Choice in a library book | Processing path | If evidence or inference is missing |
|---|---|---|
| Plan C · Extractive (`EXTRACTIVE`) | Assemble saved extracts, figures and citations. No language model is required. | Keep the available material, including a citation-only chapter where necessary. |
| Plan L · Local only (`LOCAL_ONLY`) | Use saved public evidence and the Mac's local model. Skip Gemini and external chapter lookups. | Reuse a validated local result or retain source excerpts when generation cannot be validated. |
| Plan A · Gemini with local fallback (`HYBRID`) | For eligible accounts, use cached results or submit public passages to the configured free Gemini provider. | A quota response stops further Gemini calls for that build. RIS can use Plan L and finally extracts. |

Paper analysis uses the short codes `c`, `l` and `a`. A fresh paper analysis can still fetch the public paper and its metadata when the reasoning model runs locally. Private Workspace questions offer evidence retrieval and optional Plan L interpretation. They have no Gemini route.

The local model and external API clients share a bounded queue. The gateway checks keys, allowed models, request size and usage limits. A disconnected stream releases its slot. Request statistics include timing and token counts. A gateway response does not become a scientific record. See [local inference design](docs/adr/ADR-0008-plan-l-local-inference.md) and [measured gateway checks](docs/qualification/tailnet-server-acceptance.md).

### Retrieval and private questions

**Search** asks public providers for publications. **Ask shared memory** searches existing records. **Research Assistant** lets you narrow a question to indexed passages, a paper, a collection or an accessible HTML book.

For example, select DETR and ask *How does bipartite matching affect training?* Read the passages first. Enable Plan L for an interpretation, then follow the numbered sources to check each claim.

- For indexed sections, [retrieval.py](src/ris/online/retrieval.py) applies the account's visible scopes and any paper filter. It combines PostgreSQL keyword ranks with similarity ranks from 384-dimensional MiniLM embeddings using reciprocal rank fusion. If local embeddings are unavailable, section search can use the keyword results.
- For a paper or collection, [assistant.py](src/ris/online/assistant.py) can include visible abstracts and blog content. For a book, it checks the edition grant and ranks text from the HTML index. This does not search every page of an EPUB or PDF.
- The optional local answer must pass citation-range and numerical checks. If it fails, the interface retains the sources. A valid citation number alone cannot establish that the passage supports the interpretation.
- Notes, collections, preferences and reading history belong to the account. The interface can send the previous turn to the Mac for context. Conversation turns are excluded from the shared evidence library.

See the [shared-memory design](docs/adr/ADR-0007-v2-shared-scientific-memory.md), [retrieval evaluation](docs/qualification/v2-retrieval-known-item.md) and [scholarly API audit](docs/architecture/v2-scholarly-api-audit.md).

### From a paper diagram to a computational graph

For DETR, open the paper's architecture figure and then its registered ONNX export in Netron. The figure explains the authors' design. The export shows the operations produced by one implementation for a particular input configuration.

| Evidence | Where it comes from | What you can check |
|---|---|---|
| Published diagram | Original artwork or a permitted PDF region with caption and page | Components and connections described by the authors |
| Architecture intermediate representation (IR) | Structured model records, source references and recorded tensor observations | Which modules, shapes and implementation locations have evidence |
| Computational graph | An approved model export registered for viewing | Operator order, tensor connections and available dimensions in Netron |
| Validation report | Recorded runtime checks and output comparisons | What was tested, on which inputs, and where parity is conditional |

Finding a repository link does not authorize executing its code. A paper can have a complete blog and a diagram with no export. See [Architecture and Netron](#architecture-and-netron) for the five detector checks and [arch.py](src/ris/online/arch.py) for the files available to readers.

### Book generation and revision workflow

```mermaid
flowchart TD
    Pick["Select and order papers"] --> Preview["Preview visible evidence"]
    Preview --> Submit["Submit draft and grant access"]
    Submit --> Mode{"Book type"}
    Mode -->|Library| Assemble["Assemble saved chapters"]
    Mode -->|Deep analysis| Check["Validate explanations per chapter"]
    Mode -->|Detector study| Study["Use detector assets and study plan"]
    Check --> Assemble
    Assemble --> Render["Render requested formats"]
    Study --> Render
    Render --> History["Book Edition History"]
    History --> Review["Inspect sources and outputs"]
    Review -->|Retry missing analysis| New["New draft with its own job ID"]
```

**Preview** resolves the selected papers against the signed-in account and shows what can be included. **Build draft** captures the selection and chapter inputs, queues the work and grants access to the requester. For deep books, the worker records chapter progress and checks each explanation against an exact supporting phrase and the source's numbers. The [book analysis module](src/ris/online/book_analysis.py) can retry an invalid local result once using a shorter source.

The [library renderer](src/ris/living/reader.py) and [detector compiler](src/ris/living/compiler.py) serve different book types. In **Book Edition History**, inspect the chapter coverage and open the requested HTML, EPUB or PDF output. A retry creates a separate draft. The [living book update path](src/ris/living/updates.py) proposes scoped changes against a base edition. A newer paper analysis leaves an existing edition intact. Publication still requires editorial approval.

### Job state and recovery

The same controller implementation uses separate job files for online analysis and book work. PostgreSQL remains the searchable index. The engineering task ledger tracks implementation evidence independently of reader jobs.

| State or symptom | What RIS does | What to inspect |
|---|---|---|
| `PENDING` | Waits for an eligible worker or a retry delay | The job ID and queue, before submitting another request |
| `RUNNING` | A worker holds a time-limited lease and can save checkpoints | Current stage or chapter, storage availability and provider status |
| Worker interrupted | Recovery can move an expired lease back to pending | Service health and attempt history. Some stages may run again. |
| `SUCCEEDED` | Stores a result for the reader or edition history | Actual plan, citations, omitted sections and output links |
| `FAILED` or `CANCELLED` | Records the terminal state | Failure details and previous good edition before retrying |

If the desktop seems stale, compare the signed-in account, selected revision and job state first. Next check which release is running. The installed service uses a committed source snapshot and the desktop bundle contains its own backend copy. Editing the checkout alone does not update either copy.

## Storage and backups

On the configured Mac, new approved MLX downloads go to `/Volumes/Expansion/RIS Studio/models`. RIS checks a volume marker and keeps hashes in `var/llm/weights`. It verifies the selected snapshot at launch. Leave the drive connected while a model is loaded. If the drive is missing at startup, RIS can use an existing internal Hugging Face snapshot. New MLX downloads require reconnecting the configured drive. Splash uses its normal cache. Databases, account data and service configuration stay on the Mac.

| Location | Contents |
|---|---|
| `var/postgres/data/` | Project database cluster with accounts, preferences, paper records, artifacts, grants and embeddings. |
| `var/private/` | Local credentials and legacy private state. Keep permissions restricted. |
| `var/artifacts/objects/` and `var/artifacts/artifacts.sqlite` | Existing local files, content hashes and source URI records. |
| `/Volumes/Expansion/RIS Studio/papers/objects/` | Newly retained paper files and figures addressed by their SHA-256 digest. |
| `/Volumes/Expansion/RIS Studio/papers/catalog.jsonl` | Searchable public record snapshot refreshed about once a minute while the server and verified drive are available. |
| `var/logs/heartbeat.json` | Last maintenance timestamp, storage status, free space and record count. |
| `var/blog/posts/`, `var/figures/` | Original detector posts, figure manifests and local alignment information. |
| `var/models/`, `var/vendor/` | Weights, exports, graph representations and local Netron resources. |
| `var/editions/`, `var/tex/` | Book outputs, review drafts and the project-local TeX distribution. |
| `var/online/jobs.sqlite`, `var/workflow.sqlite` | Durable local job state. |
| `.agent/ledger/tasks.sqlite` | Engineering task state and evidence references. |
| `docs/qualification/` | Dated reports and manifests suitable for comparison across runs. |

### Check Expansion and recover data

```bash
python -m ris.artifacts.papers --search DETR
python -m ris.artifacts.papers --verify
```

The first command searches the snapshot without querying PostgreSQL. The second checks the configured volume, hashes the external objects it finds and verifies model files against their manifests. Hash verification can take several minutes. Existing local objects stay in place. New external writes require the expected volume marker, write access and a 5 GiB reserve. If the drive disappears, reconnect it and retry affected jobs. Indexed metadata can still be available while a PDF or figure is inaccessible.

The public snapshot excludes account notes, private abstracts and query history. The drive stores ordinary paper files separately from encrypted backups. Protect physical access to the drive. A JSONL snapshot cannot restore accounts, job state or editions.

**Back up the collection separately from the app.** During a quiet period with no running jobs, run `python deploy/recovery.py backup`. It creates authenticated encrypted archives on the Mac and Expansion. Keep the matching `.hmac` file and a secure offline copy of the recovery key. Use the [recovery guide](deploy/OPERATIONS.md) to verify an archive and rehearse restoration into an isolated PostgreSQL instance. The first backup predates external paper storage. Later backups include the external paper directory.

## Troubleshooting

| Symptom | What to check |
|---|---|
| The app cannot find the project | Confirm the original folder and `../.venv-grounding/bin/python` exist. Check macOS Desktop permissions. Rebuild if the project moved. |
| Port 8770 is busy | Identify the listener using the commands below. If it is the intended RIS instance, open it directly. Avoid starting a second worker. |
| Desktop shows an older interface | Confirm the process serving 8770, then reload with ⌘R. A rebuild updates the bundled files. An older running backend may still need a restart. |
| Studio shows only the original five papers | Open the packaged [Studio](http://127.0.0.1:8770/studio/). The standalone console intentionally uses its original manifests. |
| Figures or Architectures is unavailable | Confirm the engineer role, an active sign-in and a connection from the host Mac. |
| A paper is missing a blog | Check the catalog filter, paper ID and analysis status. DOI-only and OpenAlex-only entries can still link to the publication. |
| Only a caption appears | Follow the source link. Extraction or reuse restrictions may prevent display of the image. |
| A figure has no graph | A model export needs separate implementation evidence. Use the **Computational graphs** filter to see available exports. |
| A Netron format fails | Select ONNX in Studio. Check the local viewer files and the model's **Artifacts and checks** tab. |
| Search or a job stalls | Inspect provider status, the job stage and network access. Check that MiniLM is available in the local cache. Check the local database before submitting again. |
| A book fails to build | Check Quarto, available disk space and the job record. PDF also needs XeTeX under `var/tex/TinyTeX/bin/universal-darwin/`. |
| A finished book is missing | Confirm the signed-in account, book grant and job ID. Refresh **Book Edition History**. |
| Service returns 401, 404 or 429 | Sign in again for 401. Check the resource, role and local-host requirement for 404. For 429, inspect whether the app or an upstream provider reached a limit. |

### Local diagnostics

Run these read-only checks from the repository root.

```bash
lsof -nP -iTCP:8770 -sTCP:LISTEN
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8770/
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8770/api/catalog
python -m ris.scimem.server status
python -c 'from ris.qualify.quarto_probe import quarto_path; print(quarto_path())'
ris-mem verify
```

Expect HTTP 200 for the sign-in shell and HTTP 401 for the catalog without credentials. For a foreground `ris up`, use Ctrl+C in its terminal after jobs finish. For a desktop-started service, quit the window, identify the RIS Python listener and quit that specific process using Activity Monitor. If a cold backup requires the database to stop, run `python -m ris.scimem.server stop` after the service exits. Reopening the application starts the managed database again.

## Testing and evidence

### Recorded checks

| Check | Result and scope |
|---|---|
| [Regression suite](.agent/evidence/tests/P7.32__test__20261214T180314651879Z.log) | 209 passed, 11 skipped. Some checks require a running app, a specific edition, a browser or a native desktop environment. |
| [Native desktop probe](.agent/evidence/probes/P7.32__probe__20261214T180307188778Z.log) | Signed in with a disposable account, loaded the catalog, blogs, figures, all five ONNX graphs and Workspace. The collection then contained 216 records and 28 blogs. |
| [Studio collection probe](.agent/evidence/probes/P7.31__probe__20261214T173020621148Z.log) | Checked diagram previews, graph filtering, comparisons, caption-only entries, visibility and automatic refresh in an isolated database. |
| [Online acceptance](docs/qualification/v2-milestone1.md) | Three accounts exercised live search, cross-user reuse and authenticated retrieval. Twenty equivalent concurrent requests shared one job. |
| [Illustrated book check](docs/qualification/book-figures-reference-08.md) | Verified printed figure placement, captions and attribution for the original detector set. |

### Run the checks

These examples assume the shared Python environment and an initialized project database. The native probe compiles a test window, creates a disposable database and account, and reads the local public collection. It requires the detector assets. The Chrome probe additionally needs a compatible local browser.

```bash
python -m pytest -q
RIS_TEST_DESKTOP=1 python -m pytest -qs tests/test_workspace_online.py -k 'mac_desktop or desktop_catalog'
RIS_TEST_BLOG_LIBRARY=1 python -m pytest -qs tests/test_workspace_online.py -k 'illustrated_library or studio_collection'
ris-mem verify
```

For a manual smoke test, open All Papers, search for DETR, load a figure, open one ONNX graph, switch back to Workspace and confirm the expected account's editions. Use a dedicated test account when testing permissions. Never paste live credentials into a test log.

## Development

### Repository map

| Path | Responsibility |
|---|---|
| [desktop/](desktop/) | Swift window, WebKit navigation, downloads, app icon, native probe and packaging. |
| [src/ris/cli.py](src/ris/cli.py) | Application entry points for startup, discovery, jobs, legacy blogs and standalone Studio. |
| [src/ris/online/](src/ris/online/) | Authentication, catalog, search, artifact cache, analysis, revision checks, reader frontend and Studio collection. |
| [src/ris/scimem/](src/ris/scimem/) | PostgreSQL lifecycle, migrations and visibility rules. |
| [src/ris/sources/](src/ris/sources/) and [discovery/](src/ris/discovery/) | Provider clients, public paper metadata and feed ingestion. |
| [src/ris/workflow/](src/ris/workflow/) | Durable jobs, checkpoints, recovery and retries. |
| [src/ris/artifacts/](src/ris/artifacts/), [contracts/](src/ris/contracts/) and [extraction/](src/ris/extraction/) | Content-addressed files, evidence schemas and document parsing. |
| [src/ris/figures/](src/ris/figures/) | Figure acquisition, alignment, page checks and book verification. |
| [src/ris/modelarch/](src/ris/modelarch/) | Model discovery, sandbox, export, parity, architecture IR, alignment, diagrams and Netron. |
| [src/ris/blog/](src/ris/blog/) and [providers/](src/ris/providers/) | Original explainers, numeric checks, model adapters and usage budgets. |
| [src/ris/living/](src/ris/living/) | Workspace, personalization, book planning, compilation, updates and PDF rendering. |
| [src/ris/api/](src/ris/api/) | Read-only Engineering Console, original figure explorer, model viewer and evidence pages. |
| [src/ris/memory/](src/ris/memory/) and [.agent/](.agent/) | Engineering ledger, session history, evidence and generated progress views. |
| [tests/](tests/) and [docs/qualification/](docs/qualification/) | Automated tests, measured results and qualification reports. |

### Local API

The application uses the same HTTP interface from the browser and WebKit. See [online/app.py](src/ris/online/app.py) for the routes, [workspace.py](src/ris/living/workspace.py) for book and preference operations, and [studio.py](src/ris/api/studio.py) for the mounted engineering views.

| Request | Purpose |
|---|---|
| `POST /api/login`, `POST /api/logout`, `GET /api/me` | Start a session, end it or inspect the current account. |
| `GET /api/catalog`, `GET /api/blog` | Visible paper metadata and current blog entries. |
| `POST /api/search`, `GET /api/retrieve?q=...` | Search providers or retrieve stored evidence. |
| `GET /api/papers/{paper_id}` | Paper details, related records and analysis versions. |
| `POST /api/papers/{paper_id}/analyze` | Request an analysis. For local V3 use `{"kind":"blog.v3","plan":"c"}`. |
| `GET /api/jobs/{job_id}`, `GET /api/artifacts/{artifact_id}` | Inspect progress or read an accessible result. |
| `GET /api/workspace/home`, `GET /api/workspace/books` | Read personal workspace settings and book jobs. |
| `PATCH /api/workspace/preferences` | Update selected profile fields or individual paper settings. |
| `POST /api/workspace/question` | Retrieve evidence with optional local interpretation. |
| `POST /api/workspace/reader/plan`, `POST /api/workspace/reader/books` | Preview a library selection or submit a draft. |
| `POST /api/workspace/reader/{job}/retry` | Retry missing analysis as a new draft for an accessible deep book. |
| `GET /arch/api/architectures`, `GET /arch/view/{model_id}` | List registered architectures or open an available ONNX export in Netron. |
| `GET /studio/api/collection` | Visible analysis evidence for Studio. |
| `GET /studio/api/architectures`, `GET /studio/api/figures` | Local model registry and original figure manifests. |

The packaged API uses the session cookie or a bearer token. Cookie-authenticated writes require the `X-RIS-Request: 1` header after login. Keep the service on loopback. Current application defaults include a 12-hour session, a 120-request-per-minute limit per account and a daily analysis budget of 30. See [auth.py](src/ris/online/auth.py).

### Prepare detector assets

These are maintainer operations. They can fetch large files, update local manifests and regenerate outputs. Keep a backup and check [existing approvals](docs/approvals/) before running any external implementation. Reading papers and opening existing graphs requires no model execution.

| Task | Entry point |
|---|---|
| Inspect the frozen paper set | [Corpus manifest](docs/qualification/corpus-v1.json) and [corpus builder](src/ris/qualify/corpus.py) |
| Check source parsing | `python -m ris.qualify.parser_baseline` |
| Audit the pinned local viewer | `python -m ris.qualify.netron_probe` |
| Discover model sources | `python -m ris.modelarch.discovery` |
| Export an approved detector | `python -m ris.modelarch.export detr-r50` |
| Derive graph alignments | `python -m ris.modelarch.align` |
| Extract the original detector figures | `python -m ris.figures.engine` |
| Queue missing V3 editions from existing illustrated posts | `python -m ris.online.library --user USER_ID` with the worker running |
| Render a new illustrated edition | `python -m ris.modelarch.book --illustrated EDITION_NAME --render` |
| Inspect a printed edition | `python -m ris.figures.bookcheck EDITION_NAME` |

Replace example identifiers with actual values. Use a fresh edition name for each candidate. After rendering HTML and EPUB, run `python -m ris.living.pdf var/editions/EDITION_NAME` for the PDF. The original DINO and RF-DETR workflows use approved repository revisions under a qualified macOS sandbox. Keep repository execution, graph export, output comparison and scientific review as separate checks. See the [architecture design](docs/architecture/model-architecture-intelligence.md) and [sandbox implementation](src/ris/modelarch/sandbox.py).

### Engineering memory

**Studio → Tasks & gates** shows task state, dependencies, evidence and acceptance criteria. The [progress report](.agent/PROGRESS.md) is generated from the engineering ledger. Weighted completion can change when requirements expand or earlier evidence needs review.

Before starting engineering work, read the [operating policy](.agent/AGENTS.md), [architecture invariants](.agent/ARCHITECTURE_INVARIANTS.md) and [handoff](.agent/HANDOFF.md). Use `ris-mem` to maintain state. Leave generated projections untouched.

```bash
ris-mem status
ris-mem ready
ris-mem show P7.32
ris-mem verify
```

For historical context, see the [architecture maturity report](docs/reports/2026-12-14-progress-and-architecture-maturity.md), [decisions](docs/adr/), [open blockers](.agent/BLOCKERS.md) and [previous failures](.agent/FAILED_APPROACHES.md).

## Limitations

- **Release status.** RIS is a local research prototype. The production gate remains open. A successful build or browser test does not constitute scientific acceptance.
- **Coverage.** Catalog entries can lack full text. Online provider coverage, extraction quality and figure access vary by paper.
- **Code links.** The Implementation tab can contain incomplete, malformed or dependency-only links. Verify the official repository and pinned revision in Studio. The V3 reader does not provide a full interactive source-code walkthrough.
- **Graph coverage.** Five detector exports are available. Paper diagrams and inferred mappings require separate interpretation. Operator source references do not establish paper-to-code equivalence.
- **Books.** The detector book pipeline produces review drafts. General-purpose book generation and automatic publication are outside the current implementation.
- **Portability.** The app depends on its Mac installation and live data. A fresh checkout or copied app bundle cannot reconstruct a private library.

## Licenses and credits

The project is proprietary and intended for internal use, as recorded in [pyproject.toml](pyproject.toml). Third-party software, papers, figures, model implementations and weights retain their own terms. The following table summarizes the project's recorded handling of the original figures. Confirm permissions before sharing an edition.

| Paper | Implementation recorded by the project | Recorded figure handling |
|---|---|---|
| DETR, Carion et al. | `facebookresearch/detr` | CC0 1.0. RIS retains attribution. |
| Deformable DETR, Zhu et al. | `fundamentalvision/Deformable-DETR` | Local study. Permission review pending for redistribution. |
| DINO, Zhang et al. | `IDEA-Research/DINO` | Local study. Permission review pending for redistribution. |
| RT-DETR, Zhao et al. | `lyuwenyu/RT-DETR` | Local study. Permission review pending for redistribution. |
| RF-DETR, Robinson et al. | `roboflow/rf-detr` | CC BY 4.0. Preserve attribution and license information. |

RIS uses AppKit, WebKit, FastAPI, PostgreSQL, pgvector, PyTorch, Transformers, timm, ONNX, ONNX Runtime, Netron, Docling, pypdfium2 and Quarto. The project records upstream provenance in the [vendor audit](docs/architecture/vendor-audit.md) and [Netron audit](docs/architecture/netron-audit.md).
