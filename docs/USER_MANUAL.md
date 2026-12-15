# Research Intelligence Studio: user manual

Research Intelligence Studio (RIS) is a private research library that runs on one Mac mini. It finds papers across
the main scholarly indexes, explains them section by section, shows their original figures, equations and code, and
opens their model architectures in Netron. Everything one person analyses is kept, so everyone else with access
reads it at once instead of analysing it again.

This manual is for everyone who uses RIS. Sections 1–9 are for every reader, on the Mac or on another device.
Section 10 is for developers who call the local language model. Section 11 is for the owner, who runs the Mac.

Screenshots were taken from the running system on 16 December 2026.

**Contents**

1. [Opening RIS and signing in](#1-opening-ris-and-signing-in)
2. [Finding papers](#2-finding-papers)
3. [Analysing a paper](#3-analysing-a-paper)
4. [Reading a paper](#4-reading-a-paper)
5. [Architectures in Netron](#5-architectures-in-netron)
6. [The Paper Blog](#6-the-paper-blog)
7. [The Research Workspace](#7-the-research-workspace)
8. [Books](#8-books)
9. [Using RIS on a phone or another computer](#9-using-ris-on-a-phone-or-another-computer)
10. [The local language model API](#10-the-local-language-model-api)
11. [For the owner: running the Mac](#11-for-the-owner-running-the-mac)
12. [Troubleshooting](#12-troubleshooting)
13. [Glossary](#13-glossary)

---

## 1. Opening RIS and signing in

| Where you are | How to open RIS |
|---|---|
| On the Mac mini | Double-click **RIS Studio** on the Desktop, or open `http://127.0.0.1:8770` in a browser |
| On another device in the tailnet | Open `https://avinashs-mac-mini.tail2aff7c.ts.net` (Tailscale must be on, see [section 9](#9-using-ris-on-a-phone-or-another-computer)) |

![Sign-in page](images/manual/01-sign-in.png)

*The sign-in page. Being on the same network is not enough: every person needs their own RIS account.*

1. Enter your user name and password and select **Sign in**.
2. Your session lasts 12 hours. After that, RIS asks you to sign in again.
3. Select **Sign out** (top right) on a shared computer.

Accounts are created by the owner ([section 11.4](#114-accounts)). Ask the owner if you do not have one or have
forgotten your password.

**The top bar** has the same links on every page:

| Link | What it opens |
|---|---|
| **Search** | Search across the scholarly indexes ([2.1](#21-search)) |
| **All Papers** | Every paper RIS has saved ([2.2](#22-all-papers)) |
| **Paper Blog** | Every paper with a technical blog ([section 6](#6-the-paper-blog)) |
| **Research Workspace** | Your fields, feed, library and books ([section 7](#7-the-research-workspace)) |
| **Engineering Console**, **Limits**, **Models** | Owner only, and only on the Mac ([section 11](#11-for-the-owner-running-the-mac)) |

Next to your name, *26/49 analyses today* means you have started 26 new analyses today out of a daily allowance of
49. Reading analyses that already exist never counts.

---

## 2. Finding papers

### 2.1 Search

![Search results](images/manual/02-search.png)

*A search for "parameter-efficient adapters for vision transformers". The line under the box shows each index and how
many results it returned; "2 new to shared memory" means two of the papers had never been seen by RIS before.*

1. Type a research topic in the search box. Add a **published-from date** or an **author** to narrow it.
2. Select **Search**. RIS asks arXiv, OpenAlex, Semantic Scholar, Crossref and Hugging Face Papers at the same time,
   merges duplicates (the same paper from several indexes) and ranks the results.
3. Each result shows its identifier, date, relevance, which indexes found it and its citation count, plus one label:

| Label | Meaning |
|---|---|
| **Needs analysis** | RIS has the paper's details but has not analysed it yet: use one of the buttons below it |
| **Read blog** | An analysis exists: open it at once |
| **No arXiv source: cannot be analysed yet** | The paper has a DOI but no arXiv version. RIS analyses papers from their arXiv source, so it can list this paper but not analyse it. The paper's own page links to the publisher |

Results are never exhaustive: an index can be slow, rate-limited or down. When one fails, its status says so and
the others still answer.

**Ask shared memory** (lower on the Search page) searches the text of papers RIS has already analysed, by meaning
as well as by words, and shows the matching passages.

### 2.2 All Papers

![All Papers](images/manual/03-all-papers.png)

*All Papers: 269 saved records, 36 of them with technical blogs. Analysed papers come first and show **Read blog**.*

- Type in the filter box to find a paper by title, author or identifier.
- The menu on the right switches between all records and analysed papers only.
- Every arXiv paper has the analysis buttons described in [section 3](#3-analysing-a-paper), so you can start an
  analysis without opening the paper.

---

## 3. Analysing a paper

An analysis turns a paper into summaries, a technical blog and structured evidence. There are three ways to do it,
called plans. They all read the same parsed paper; they differ in who writes the explanations.

| Button | Plan | What it does | Time | Who can use it |
|---|---|---|---|---|
| **Analyse · Plan C** / **Plan C · no model** | C | Uses no language model. Builds the summaries and blog from the paper's own sentences, equations, figures and tables | Seconds | Everyone |
| **Plan L · local model** / **Local model analysis (Plan L)** | L | Adds explanations written by the Qwen 3.5 4B model running on the Mac. Nothing leaves the Mac | About a minute | Everyone |
| **Plan A · Gemini** / **Deeper analysis (Plan A)** | A | Adds explanations written by Google Gemini | Minutes, subject to Gemini's free daily quota | Engineers on the Mac; elsewhere only with the owner's grant |

What happens when you press a button:

1. **If the analysis already exists** (someone ran it before, with the same paper version and plan), it opens at
   once and does not count against your daily allowance.
2. **If someone else is running the same analysis right now**, you join their job instead of starting another.
3. **Otherwise** a new job starts. The button area shows its progress; when it finishes it shows **Done · Read
   blog**. You can leave the page: the job keeps running and the result is saved for everyone.

If the local model is not running, Plan L starts it by itself (it takes a few seconds). If it cannot start, you get
the Plan C analysis and a note saying so.

When your daily allowance is used up, new analyses are refused until midnight UTC; analyses that already exist still
open.

---

## 4. Reading a paper

Open a paper from Search, All Papers or the Paper Blog.

![A paper page](images/manual/04-paper-page.png)

*The paper page for "Reward Model Ensembles Help Mitigate Overoptimization" (arXiv 2310.02743), showing its Quick
Summary.*

### 4.1 The header

- **Title, authors, date and identifier.**
- **Green labels** list what already exists for this paper, for example *Blog available*, *summary.s1 available*
  (the three summary levels are s1, s2 and s3) and *18 of 19 sections with evidence*.
- **Grey labels** give the plan and model of the analysis you are looking at (*Plan L · local qwen3.5-4b*), the
  paper version it was made from (*revision v2*) and the paper's license (*CC BY 4.0*). The license decides whether
  its figures can be shown off the Mac ([4.4](#44-figures-and-licenses)).
- **The plan buttons.** A filled button is the plan you are reading. A plan that already exists switches the page to
  it; one that does not exist starts it.
- **Follow for new revisions.** When the authors post a new version on arXiv, RIS analyses it automatically and keeps
  the earlier one. A followed paper shows **Following: new revisions are analysed**.

### 4.2 The tabs

| Tab | What it shows |
|---|---|
| **Quick Summary** | The problem and key idea in a few lines |
| **Technical Summary** | Contributions, method and main results |
| **Research Summary** | Motivation, formulation, method, experiments and limitations, for a research reader |
| **Full Technical Blog** | Up to 19 sections, from motivation to references ([4.3](#43-the-technical-blog)) |
| **Original Paper** | The abstract, with links to the arXiv page and PDF (or to the publication, for papers with only a DOI) |
| **Mathematics** | The paper's equations, rendered, with each variable explained where the authors define it |
| **Scientific Figures** | The original figures with their captions and the sentences that cite them |
| **Architecture and Netron** | The reconstructed architecture, tensor sizes and the link into Netron ([section 5](#5-architectures-in-netron)) |
| **Implementation** | The paper's code repository, if one exists |
| **Experimental Results** | The paper's reported results and the conditions behind them |
| **Related Research** | Papers in the library that are closest to this one |
| **Version History** | Every analysis of this paper, by version and plan |

![Full technical blog](images/manual/07-full-blog.png)

*The Full Technical Blog. The yellow note at the top says how the text was made. Green boxes are explanations
written by RIS (here by the local model, named in the box); grey boxes are quotations from the paper.*

**Read the colours before you trust a sentence:**

| Box | What it is | How far to trust it |
|---|---|---|
| Grey, with a section name underneath | A quotation from the paper | The authors' own claim, located in the paper; RIS has not independently verified it |
| Green, labelled **RIS explanation** | Text written by a language model from the sections listed under it ("from sections 0, 1, 3") | Its numbers were checked against those sections; its reasoning was not reviewed |
| Section marked "not applicable" with a reason | RIS found nothing in the paper to support this section | — |

### 4.3 The technical blog

The blog has up to 19 sections: research motivation, problem formulation, contributions, method, mathematical
foundations, a step-by-step explanation of the maths, original architecture figures, a figure-by-figure
interpretation, the reconstructed architecture, tensor dimensions and complexity, the Netron graph, a source-code
walkthrough, training and inference, results, ablations, limitations, related research, research directions and
references. A section appears only when the paper supports it; otherwise it says why it is missing (for example
"the paper does not propose a neural architecture").

### 4.4 Figures and licenses

![Scientific Figures tab](images/manual/08-figures.png)

*The Scientific Figures tab: the paper's original figure, its caption, attribution and a link to its page in the
paper.*

Every figure is shown with its original caption, an attribution line (figure number, authors, title, arXiv version
and license) and a **page** link to where it appears in the paper.

Whether the image itself is shown depends on the paper's license:

- **Open licenses** (CC BY, CC0 and similar): the figure is shown everywhere, on the Mac and on other devices.
- **arXiv's default license** (the "non-exclusive distribution license"): RIS may show the figure only for reading
  on the Mac. Other devices get the caption, the sentences that cite it and the page link, and a note explaining why.
  This is not an error. See [section 9](#9-using-ris-on-a-phone-or-another-computer).

### 4.5 Mathematics

![Mathematics tab](images/manual/10-mathematics.png)

*The Mathematics tab for DETR. The first equation is rendered; the second is shown as LaTeX source.*

Equations are rendered as mathematics, with the authors' definitions of each symbol underneath. An equation is
shown as its LaTeX source instead when it uses commands RIS will not typeset safely, such as macros the authors
defined for their own paper. The content is the same; only the rendering differs.

### 4.6 Implementation

![Implementation tab](images/manual/12-implementation.png)

*The Implementation tab for DETR: the authors' repository, linked in the paper, pinned to the exact commit, with its
license.*

RIS looks for the paper's code in the paper itself, on Hugging Face Papers and in a GitHub search for the paper's
arXiv number, and labels what it finds:

| Label | Meaning |
|---|---|
| the authors' code, linked in the paper | The paper links it as its own code |
| listed on Hugging Face Papers | The paper's page on Hugging Face names it |
| found by GitHub search … not confirmed as the authors' code | A repository's README cites the paper; it may or may not be the authors' |
| cited in the paper as a tool or resource it uses, not its own code | A tool the paper uses (for example PyTorch or TensorRT), not its implementation |

Repositories are pinned to a commit but never downloaded or run. When nothing is found, the tab lists every place
RIS looked.

### 4.7 Experimental results

![Experimental Results tab](images/manual/13-results.png)

*Experimental Results: the paper's sentences about its experiments, each with the section it comes from. Tables are
shown with the model, column, value and dataset as printed.*

Numbers are the authors' reported values; the table captions give their conditions. RIS has not reproduced them.

### 4.8 Version history

![Version History tab](images/manual/09-versions.png)

*Version History: every analysis of the paper, with the paper version (v1, v2), the plan and when it was made.
**Open** shows any earlier one.*

Earlier analyses are never deleted. When a paper gets a new version, RIS regenerates only the sections whose source
changed and keeps the rest.

---

## 5. Architectures in Netron

For papers with an exported model graph, the **Architecture and Netron** tab links into Netron, a viewer for neural
network graphs that runs inside RIS.

![Architecture tab](images/manual/11-architecture.png)

*The Architecture and Netron tab: the reconstructed architecture, tensor sizes from the paper, and the link to the
exported ONNX graph.*

![DETR in Netron](images/manual/14-netron.png)

*DETR's exported graph in Netron: every operator (Conv, Add, Relu, MaxPool, ...) with the tensor shape on each
connection, from the 1×3×800×800 input image down.*

Using Netron:

- **Scroll** or use the **+** and **−** buttons (bottom left) to zoom; **drag** to move around.
- **Select an operator** to see its attributes, inputs, outputs and weight shapes.
- The **☰** menu (top left) has search, which finds an operator by name (for example "Softmax"), and export.

Which papers have a graph:

| Graph | Papers | How it was made |
|---|---|---|
| Exported ONNX graph | The five detectors: DETR, Deformable DETR, DINO, RT-DETR, RF-DETR | Exported from the authors' official code and checked when it ran |
| Built from the model's configuration | SAM 2, the reward-model paper (Pythia) | Built from the published configuration with random weights: the structure is exact, the weights are not |
| Drawing of the trained model (SVG) | SAM 2, the reward-model paper | Netron's drawing of the real trained weights; the weights were deleted afterwards |

Other papers say why they have no graph (for example, no code exists, or making one would mean running the authors'
code, which needs the owner's approval).

---

## 6. The Paper Blog

![Paper Blog](images/manual/15-paper-blog.png)

*The Paper Blog: every analysed paper, newest analysis first. A thumbnail appears when original figures can be shown
here.*

- Filter by title or paper ID, or choose an edition (V3 is the current blog format).
- Select a paper to open it on its Full Technical Blog tab.
- New analyses appear here by themselves.

---

## 7. The Research Workspace

The Research Workspace is your personal space: your fields of interest, a feed ranked for you, your library and your
books. Open it from **Research Workspace** in the top bar. Use the menu on the left to move between its sections;
**← Search and shared memory** goes back.

![My Research Fields](images/manual/16-workspace.png)

*My Research Fields: tick the fields and subfields you follow. They rank your feed.*

| Section | What you do there |
|---|---|
| **My Research Fields** | Tick fields and subfields; add your own topics and exclusions |
| **Personalized Discovery Feed** | New papers ranked by your fields |
| **Research Library** | Search and filter the papers in your library |
| **Paper Blog** | The blog posts, inside the Workspace |
| **Architecture Explorer** | Every model with a graph: **Open Netron**, and **Inspect architecture JSON** for its Architecture IR. Engineers on the Mac go to the Console's Architectures page instead |
| **Scientific Figure Explorer** | Choose a paper and see its original figures with captions |
| **Research Comparison** | Choose two papers and read them side by side |
| **Custom Book Generator** | Choose papers and build a book from them ([section 8](#8-books)) |
| **Research Assistant** | Choose where to look (all indexed passages, a collection, one of your books or one paper), then ask a question; the answer comes with the passages it is based on |
| **Book Edition History** | Your books and their downloads |

![Personalized Discovery Feed](images/manual/17-workspace-feed.png)

*The Personalized Discovery Feed: this week's Hugging Face papers ranked by your fields, with why each matches and a
**Bookmark** button.*

- Choose **daily** or **weekly** and select **Refresh feed** to fetch the latest listing.
- **Historical search** looks up older papers in one public index. Only the words you type are sent to that index;
  nothing else about you or your library is.
- **Bookmark** keeps a paper in your library.

Your fields, bookmarks and reading history are private to your account.

---

## 8. Books

RIS can turn a set of papers into a book: chapters with the explanations, equations, original figures (where the
license allows), architecture graphs and references.

**To build one:** open **Custom Book Generator** in the Workspace, choose papers from your library, check the chapter
plan it proposes, and build. The book appears in **Book Edition History** when it is ready.

![Book Edition History](images/manual/18-book-history.png)

*Book Edition History: each book with its state, date and downloads (HTML, PDF, EPUB). Reference edition 08 is the
detector book with typeset equations.*

- Select **HTML** to read the book in the browser, or **PDF** / **EPUB** to download it.
- **Build next edition** rebuilds a book with newer analyses; earlier editions stay available.
- **Propose a chapter update** adds a newer paper (by arXiv identifier) to a chapter, for review.

![A book](images/manual/19-book-edition.png)

*A book in the browser: chapters on the left, contents on the right.*

Books are generated, not reviewed: each says so on its first page. Do not publish one before an editor has checked
it. Each person sees only the books they built or were given access to.

---

## 9. Using RIS on a phone or another computer

Any device in the owner's Tailscale network (tailnet) can use the library.

**One-time setup on the device**

1. Install Tailscale (App Store, Google Play or [tailscale.com/download](https://tailscale.com/download)).
2. Sign in to Tailscale with an account the owner has added to the tailnet.
3. Open `https://avinashs-mac-mini.tail2aff7c.ts.net` and sign in with your RIS account.

![Phone: All Papers](images/manual/23-phone-library.png)
![Phone: open-license figure](images/manual/24-phone-figures.png)
![Phone: Mac-only figure](images/manual/25-phone-mac-only.png)

*On a phone: All Papers; a paper with an open license (CC BY 4.0), whose figure is shown; a paper under arXiv's
default license, which shows the caption and a note instead of the image.*

What is the same as on the Mac: search, All Papers, every summary and blog, equations, open-license figures, Netron,
the Workspace, your books and their downloads, and starting Plan C or Plan L analyses.

What stays on the Mac:

| Not available on other devices | Why |
|---|---|
| Figures under arXiv's default license | The license allows reading them on the Mac only |
| Engineering Console, Limits, Models | Owner tools, available only on the Mac itself |
| Plan A (Gemini), unless the owner grants it to your account | It uses a limited quota |

If the address does not open, check that Tailscale is on. Off the tailnet the address does not exist at all, and
that is intended.

---

## 10. The local language model API

Developers can use the Qwen 3.5 4B model running on the Mac from any device in the tailnet, with any client that
speaks the OpenAI chat-completions API.

| Setting | Value |
|---|---|
| Base URL | `https://avinashs-mac-mini.tail2aff7c.ts.net:8443/v1` |
| API key | Your own key, from the owner ([11.5](#115-api-keys-for-the-local-model)) |
| Model | `qwen3.5-4b` |

```python
from pathlib import Path
from openai import OpenAI

client = OpenAI(base_url="https://avinashs-mac-mini.tail2aff7c.ts.net:8443/v1",
                api_key=Path("~/ris-llm.key").expanduser().read_text().strip())
reply = client.chat.completions.create(
    model="qwen3.5-4b", max_tokens=300,
    messages=[{"role": "user", "content": "Explain self-attention in three sentences."}])
print(reply.choices[0].message.content)
```

Streaming (`stream=True`) works. What to expect, as measured over the tailnet: the first token after about 0.05 s,
then about 55 tokens per second.

**Limits**

- One generation runs at a time; others wait their turn, and clients take turns fairly. When more than 8 requests
  are waiting, new ones get *429 queue full*: retry after a few seconds.
- Text only (no images or tools); at most 64 messages, 120,000 characters and 2,048 output tokens per request.
- Each key has a daily quota of requests and tokens.
- Prompts and replies are not stored; only token counts and timings are. A reply from the model is not checked
  scientific evidence.

`deploy/llm_client_check.py` in the repository tests a key and measures speed from any device with Python.

---

## 11. For the owner: running the Mac

These tasks need the owner's engineer account, on the Mac itself.

### 11.1 Models

![Models page](images/manual/20-models.png)

*Models: the model running now (Qwen 3.5 4B, MLX 4-bit) with **Stop**, and the catalog of other local models with
their variants and whether each fits this Mac.*

- **Load** starts a model already on the Mac.
- A model that is not on the Mac asks first: choose a **quantized** variant (smaller, faster, slightly less accurate)
  or **full precision**, see its size and whether it fits, and tick the approval box. Nothing downloads without that.
- Variants that do not fit (memory or disk) are greyed out with the reason.

### 11.2 Limits

![Limits page](images/manual/21-limits.png)

*Daily analysis limits: each account's new analyses today and its limit.*

Set a number and select **Save**. Leave a field empty for the default (30); 0 allows reading cached analyses only.
Reading existing analyses never counts.

### 11.3 Engineering Console

![Engineering Console](images/manual/22-studio.png)

*The Engineering Console (Studio): verified progress, phase gates, decisions waiting for you, and the next tasks.
It is read-only.*

The Console shows the project's engineering state from its task ledger: which tasks are verified, what is blocked
and what needs your sign-off ("Needs you"). It opens only for engineers on the Mac.

### 11.4 Accounts

Run these in the `research assistant` folder (each asks for the new password):

```
../.venv-grounding/bin/python -m ris.online.app adduser <user> "<Display Name>"
../.venv-grounding/bin/python -m ris.online.app grant-role <user> engineer      # Console, Models, Limits on the Mac
../.venv-grounding/bin/python -m ris.online.app set-limit <user> <number|default>
```

Passwords need at least 10 characters. Give the engineer role only to people who run the Mac.

### 11.5 API keys for the local model

```
../.venv-grounding/bin/python -m ris.llm.gateway add-key <device-or-person> --save ~/that-device.ris-key
../.venv-grounding/bin/python -m ris.llm.gateway list-keys
../.venv-grounding/bin/python -m ris.llm.gateway revoke-key K-xxxxxxxx
../.venv-grounding/bin/python -m ris.llm.gateway usage
```

The key is shown or saved once; RIS keeps only a fingerprint of it. Copy the file to the device (for example with
Taildrop) and delete it from the Mac.

### 11.6 Services, power cuts and remote access

RIS runs as two background services on the Mac: the server (the app, the remote reader and the model gateway) and
the local model. They start at login and restart after a crash.

```
deploy/ris-service.sh status      # services, listeners, Tailscale Serve
deploy/ris-service.sh health      # every part, including the tailnet addresses
deploy/ris-service.sh logs server # or: logs llm
deploy/ris-service.sh restart server
deploy/power-recovery.sh status   # what happens after a power cut, step by step
```

After a power cut the Mac starts by itself, logs in automatically and starts everything; the library is back about
a minute after power returns. Automatic login means anyone with physical access gets the owner's session: keep the
Mac somewhere secure (`sudo deploy/power-recovery.sh disable` turns automatic login off).

Remote access goes through Tailscale Serve, which is private to the tailnet. `deploy/ris-service.sh serve-off`
removes it; `serve-on` restores it after the security tests pass. Restrict who may connect with the access policy in
`deploy/tailscale/policy-example.hujson`.

The full operator guide is [deploy/README.md](../deploy/README.md); storage and recovery are in
[deploy/OPERATIONS.md](../deploy/OPERATIONS.md).

---

## 12. Troubleshooting

| What you see | What to do |
|---|---|
| The tailnet address does not open | Turn Tailscale on and check the device is signed in to the right tailnet. If it still fails, the owner runs `deploy/ris-service.sh health` |
| "authentication required" or you are back at sign-in | Your 12-hour session ended: sign in again |
| A figure shows only its caption and a note | The paper's license allows its figures on the Mac only ([4.4](#44-figures-and-licenses)) |
| "No arXiv source: cannot be analysed yet" | The paper has no arXiv version; open it at the publisher from its page |
| An analysis is refused with a daily limit message | Your allowance is used up until midnight UTC; existing analyses still open. The owner can raise it ([11.2](#112-limits)) |
| Plan L gave a Plan C result with a note | The local model could not start; the owner checks `deploy/ris-service.sh logs llm` |
| Plan A is refused | It needs an engineer account on the Mac, or the owner's grant elsewhere; Gemini's free quota also resets daily |
| Search shows an index as failed or slow | That index is rate-limiting or down; results from the others still appear. Try again later |
| An equation appears as LaTeX code | It uses commands RIS does not typeset; the content is complete ([4.5](#45-mathematics)) |
| API calls return 429 "queue full" | The model is busy; retry after a few seconds |
| API calls return 401 | The key is wrong or revoked; ask the owner for a new one |

---

## 13. Glossary

| Term | Meaning |
|---|---|
| **arXiv** | The open repository of research papers RIS analyses from |
| **Analysis** | The summaries, blog and evidence RIS builds for one version of one paper with one plan |
| **Plan C / L / A** | No language model / the local model on the Mac / Google Gemini |
| **Shared memory** | Everything RIS has saved, reused by every account allowed to see it |
| **Revision** | A version of a paper on arXiv (v1, v2, ...) |
| **Author quotation** | Text copied from the paper, with its location |
| **RIS explanation** | Text written by a language model from listed sections; numbers checked, reasoning not reviewed |
| **ONNX** | A standard file format for neural network graphs, opened by Netron |
| **Netron** | The graph viewer built into RIS |
| **Architecture IR** | RIS's record of a model's graph: operators, tensor shapes and where each came from |
| **Tailnet** | The owner's private Tailscale network; only its devices can reach RIS from outside the Mac |
| **Engineer** | An account that can use the owner tools on the Mac |
