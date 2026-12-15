# Research Intelligence Studio

Research Intelligence Studio (RIS) is a macOS app for reading scientific papers, tracing claims to their sources, inspecting model graphs and building illustrated research books. The desktop app and local website use the same library.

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

## What is in the library

This snapshot was measured on **14 December 2026 at 23:48 IST** against the local shared collection. The totals change as people search, analyse papers and add revisions. Account permissions can change what you see.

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

**Figures, Architectures and Studio** require an engineer account on the host Mac. Use **⌘[** and **⌘]** to navigate, **⌘R** to reload and **⌘Q** to quit. External publication links open in the default browser. Save downloads through the macOS save panel.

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

Every analysed paper has three summary levels and a 19-section technical blog, all built from one parse of the paper
and one shared scientific representation:

- **Quick, technical and research summaries** (S1, S2, S3) differ in depth: S3 adds the training setup, ablations,
  positioning and the evidence base.
- **Blog V3** fills a section only when the paper supports it, for example motivation, formulation, equations with the
  authors' variable definitions and stated shapes, original figures with the sentences that cite them, values from the
  papers' result tables with their captions, limitations and directions. Other sections say why they are empty
  ("no exported model graph", "the paper does not propose a neural architecture"). Equations are shown as MathML.
- **The reader** (open a paper in RIS Online) has twelve tabs: the three summaries, the blog, the paper, mathematics,
  figures, architecture and Netron, implementation, results, related research and version history. **Follow** checks
  the paper for new arXiv revisions; a new revision regenerates only the sections whose sources changed.

Who writes the explanations:

| Plan | Engine | Status |
|---|---|---|
| C | none: the paper's own sentences, equations, figures and table values | default for everyone |
| A | Gemini (hosted), engineers only | built; blocked by the free tier's 20 requests per day per model |
| L | a local model on this Mac (Qwen3.5-4B, 4-bit, MLX-LM) | qualified on three papers (`docs/qualification/plan-l-qwen3.5-4b.md`) |
| B | an approved hosted alternative | none approved |

```bash
python -m ris.llm.engine start qwen3.5-4b     # local engine on 127.0.0.1:8090 (separate MLX-LM environment)
python -m ris.llm.qualify qwen3.5-4b          # qualification: units, speed, memory, reuse, fallback to Plan C
python -m ris.llm.engine report               # model registry and task routing
python -m ris.llm.engine stop                 # release the model's memory
```

Model explanations are labelled as such; every number in them must occur in the sections the model was given.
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
3. In **Research Library**, track reading progress, followed papers and bookmarks. The library follows your visible paper catalog and keeps bookmarked feed items. Changes sync on focus and every 15 seconds.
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

**Gemini deep analysis** is optional for engineers on the local app. Preview uses saved material. Building can fetch public arXiv sections or look up a DOI in OpenAlex. RIS sends only public paper passages to Gemini. Your reading topic and private text stay local. Use only a key you have confirmed is free. RIS limits requests and estimated usage, but cannot determine your billing status.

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
  permitted figures, Netron and exported graphs, Architecture IR, the Workspace and your books. The Studio, admin
  pages, model loading and Gemini analysis stay on the Mac.
- **Local model:** an OpenAI-compatible API at `https://<mac>.<tailnet>.ts.net:8443/v1`, with a per-device API key
  (`python -m ris.llm.gateway add-key <device> --save <file>`), model `qwen3.5-4b`.
- **Services:** `deploy/ris-service.sh install` runs RIS and the model as login services (they restart after a crash);
  `serve-on` turns on Tailscale Serve only after the access-control tests pass; `status`, `health`, `logs`,
  `rollback`, `serve-off` and `uninstall` undo or inspect each part.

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

Plan C builds analyses without a hosted language model. Public search, source downloads, metadata refreshes and initial embedding downloads can still use the network. **Ask shared memory** searches indexed content. Keep confidential text out of public search requests.

The current project allows free calls only. Gemini is the only provider confirmed for free use here. Treat a quota response as a reason to use Plan C or wait. Budgets do not guarantee that an API call is free. Plan A can be unavailable, and broad model reasoning remains unqualified. Do not put API keys, account passwords, session tokens, private connection strings or database credentials in Git or screenshots.

The labels **Plan A**, **Plan B** and **Plan C** depend on the view. In analysis they identify hosted or local generation paths. In model inspection they distinguish official artifacts, RIS exports and paper-only evidence. Figure extraction separately records source artwork, PDF regions and rendered alternatives.

## How RIS works

```mermaid
flowchart TD
    Mac[Native Mac window] --> App[Local RIS service]
    Web[Browser] --> App
    App --> Search[Search and paper registry]
    Search --> Providers[Public literature providers]
    Search --> PG[(PostgreSQL and pgvector)]
    App --> Jobs[Durable job controller]
    Jobs --> Parse[Parse sections and extract evidence]
    Parse --> PG
    Parse --> Store[(Content-addressed files)]
    PG --> Reader[Catalog, summaries and blog]
    Store --> Reader
    App --> Studio[Engineering Console]
    Studio --> Netron[Local Netron and architecture IR]
    Studio --> Ledger[(Engineering ledger)]
    App --> Workspace[Research Workspace]
    Workspace --> Jobs
    Jobs --> Books[Quarto review editions]
```

1. **Discovery** merges provider identifiers into canonical paper records. Search status and provenance help explain missing or duplicated results.
2. **Analysis** checks for a matching artifact and shares equivalent requests through a durable job controller. Cache identity includes paper revision, processing versions and generation settings.
3. **Evidence** includes sections, locators, equations, captions, statements and benchmark observations. The analysis pipeline checks source retention permissions. Some works keep only derived content and a source hash.
4. **Retrieval** combines PostgreSQL text search with local 384-dimensional MiniLM embeddings using reciprocal rank fusion. See the [known-item retrieval evaluation](docs/qualification/v2-retrieval-known-item.md).
5. **Presentation** combines visible analyses with local figure records, model exports and book editions. A completed job can add a paper diagram without adding an executable graph.

The [shared-memory decision](docs/adr/ADR-0007-v2-shared-scientific-memory.md) explains the database and scope model. The [scholarly API audit](docs/architecture/v2-scholarly-api-audit.md) covers provider behavior and retention.

## Storage and backups

On the configured Mac, new approved MLX downloads go to `/Volumes/Expansion/RIS Studio/models`. RIS checks a volume marker and keeps hashes in `var/llm/weights`. It verifies the selected snapshot at launch. Leave the drive connected while a model is loaded. If the drive is missing at startup, RIS can use an existing internal Hugging Face snapshot. New MLX downloads require reconnecting the configured drive. Splash uses its normal cache. Databases, account data and service configuration stay on the Mac.

| Location | Contents |
|---|---|
| `var/postgres/data/` | Project database cluster with accounts, preferences, paper records, artifacts, grants and embeddings. |
| `var/private/` | Local credentials and legacy private state. Keep permissions restricted. |
| `var/artifacts/objects/` | Content-addressed source bytes and images. |
| `var/blog/posts/`, `var/figures/` | Original detector posts, figure manifests and local alignment information. |
| `var/models/`, `var/vendor/` | Weights, exports, graph representations and local Netron resources. |
| `var/editions/`, `var/tex/` | Book outputs, review drafts and the project-local TeX distribution. |
| `var/online/jobs.sqlite`, `var/workflow.sqlite` | Durable local job state. |
| `.agent/ledger/tasks.sqlite` | Engineering task state and evidence references. |
| `docs/qualification/` | Dated reports and manifests suitable for comparison across runs. |

The local runtime occupied about 12 GB during desktop packaging. Allow additional space for checkpoints, rendered editions and backups.

**Back up the collection separately from the app.** Finish jobs and pause writes. For a cold backup, stop the application service and the project database before copying the entire runtime directory, including private state and SQLite files. Protect the backup as sensitive data. Keep the matching project revision and engineering ledger. A database dump alone omits the files referenced by hash.

For recovery, test the backup in a separate location with compatible PostgreSQL and pgvector versions. Verify a known paper, an original figure, an ONNX graph and a private book before relying on the restored collection. Copying only the application bundle leaves the library behind.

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
| Search or a job stalls | Inspect provider status, the job stage and network access. The first embedding download can take time. Check the local database before submitting again. |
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
