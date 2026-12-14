"""Local, draft-only book jobs. Rendering never changes the active publication."""

import json
import re
import subprocess
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ris.common.io import atomic_write_json, atomic_write_text, sha256_file, utc_now
from ris.common.paths import data_dir
from ris.living.illustrate import literal, verify
from ris.living.knowledge import CONCEPTS, ORDER, SPECS
from ris.modelarch import book
from ris.qualify.quarto_probe import quarto_path
from ris.workflow.jobs import Controller

TITLE = "Modern Transformer-Based Object Detection: Theory, Mathematics, Architecture and Implementation."
EVOLUTION = {
    "detr-r50": "Start with a fixed supply of slots. A global assignment makes the training objective independent of label ordering. At inference the decoder already emits a set. Inspect the encoder score tensor to locate the cost of spatial interaction.",
    "deformable-detr": "Replace exhaustive spatial reads with learned offsets around reference points. This changes the cost of reading a fine feature map. More scales can improve access to small objects while adding memory traffic. Follow the sampled tensors through the weighted sum.",
    "dino-4scale": "Separate the problem of initializing queries from that of learning a stable assignment. Denoising provides an auxiliary training signal. Look for refinement in the prediction path, but use the paper to study the label-dependent supervision.",
    "rt-detr-r50vd": "Move costly within-scale interactions to a coarser map and fuse scales separately. Reducing arithmetic alone does not predict latency. Measure memory transfers, precision, image size and postprocessing on the same device.",
    "rf-detr-base": "Begin with a pretrained visual representation and search over detector configurations. Compare candidates under a fixed deployment budget. A reported result for the nano model cannot be assigned to this base export.",
}
DERIVATION = r"""
## Assignment and attention

For two targets and two prediction slots, let the rows index targets. There are only two assignments.
For the cost matrix below, the diagonal costs three units and the swapped assignment costs seven.

$$
C=\begin{pmatrix}1&4\\3&2\end{pmatrix},\qquad
\hat\sigma=\arg\min_{\sigma\in S_2}\sum_{i=1}^{2} C_{i,\sigma(i)}.
$$

Switching the columns swaps the minimizing assignment and preserves its cost. With extra slots, match each
target once and supervise unused slots as background. Matching chooses the pairing before the loss is computed.

For a head with width $d$, let the query and key matrices have $m$ and $n$ rows. Each dot product adds
$d$ terms. Assuming independent zero-mean unit-variance terms, the sum has variance $d$. Dividing by
$\sqrt{d}$ gives unit variance before the row-wise softmax.

$$
A=\operatorname{softmax}(QK^\top/\sqrt{d}),\qquad Y=AV.
$$

The score matrix has $mn$ entries. For self-attention on a $25\times25$ map, one head materializes
$625^2=390625$ scores in a direct implementation. For sampled cross-attention, $L$ levels and $K$
samples per level give $mLK$ sample locations per head. Interpolation and projection still cost work.
These are worked examples, not measured latency or accuracy.
"""


class Selection(BaseModel):
    # 1.6: the papers' equations are typeset in the PDF after vetting and a trial run; macros with arguments expand.
    # 1.5 selections stay valid so updates of earlier editions keep working.
    compiler_version: Literal["1.5", "1.6"] = "1.6"
    model_config = ConfigDict(extra="forbid", str_max_length=200)
    field: str = "Computer Vision"
    subfield: str = "Object detection"
    topic: str = "Transformer detectors"
    papers: list[str] = Field(
        default_factory=lambda: list(ORDER), min_length=1, max_length=5
    )
    repositories: list[str] = Field(default_factory=lambda: list(ORDER), max_length=5)
    depth: Literal["overview", "technical", "advanced"] = "advanced"
    coverage: Literal["selected", "foundations", "extended"] = "foundations"
    diagrams: bool = True
    originals: bool = True
    maths: bool = True
    netron: bool = True
    code: bool = True
    experiments: bool = True
    formats: list[Literal["html", "epub", "pdf"]] = Field(
        default_factory=lambda: ["html", "epub"], min_length=1, max_length=3
    )
    frequency: Literal["manual", "daily", "weekly", "monthly"] = "manual"

    @model_validator(mode="after")
    def validate_ids(self):
        if set(self.papers + self.repositories) - set(ORDER) or len(
            set(self.papers)
        ) != len(self.papers):
            raise ValueError("Use distinct qualified paper identifiers")
        if self.field != "Computer Vision" or self.subfield != "Object detection":
            raise ValueError("Only detector evidence is available for synthesis")
        return self


def plan(s):
    return (
        ["index"]
        + (["foundations"] if s.coverage != "selected" else [])
        + s.papers
        + ["synthesis"]
        + (["related"] if s.coverage == "extended" else [])
    )


def citation(ev):
    page = ev["locator"]["page"]
    return f"[{ev['paper_key']}v{ev['paper_version']}, p. {page}]({ev['source_uri']}#page={page})"


def foundations(s, graph):
    lines = [
        "# Shared foundations",
        "The explanations below are editorial synthesis. Page links identify candidate supporting passages for review.",
    ]
    refs = {}
    for concept, (_, definition) in CONCEPTS.items():
        ids = [
            e["source"]
            for e in graph["edges"]
            if e["subject"] in {"Paper:" + m for m in s.papers}
            and e["relation"] == "mentions"
            and e["object"] == "Concept:" + concept
            and e["state"] != "rejected"
        ]
        if ids:
            refs[concept] = ids
            lines.extend(
                [
                    "## " + concept.capitalize(),
                    definition,
                    " · ".join(citation(graph["evidence"][i]) for i in ids),
                ]
            )
    if s.maths and "matching" in refs and "dense attention" in refs:
        lines.append(DERIVATION)
    # Only reorder known concepts. User-supplied text never enters executable markup.
    terms = set(re.findall(r"[a-z]{4,}", s.topic.lower()))
    focus = [c for c in refs if terms & set(c.split())]
    if focus:
        lines.insert(
            2,
            "Suggested starting concepts for this topic include "
            + ", ".join(focus)
            + ".",
        )
    return "\n\n".join(lines), refs


def synthesis(s, graph):
    lines = [
        "# Comparing design choices",
        "Compare the role of each change under the same input and training budget.",
    ]
    for mid in s.papers:
        lines.append(f"- {SPECS[mid]['label']} · @sec-{mid}")
    if len(s.papers) > 1:
        lines.append(
            "A change in attention alters where features are read. Denoising changes which labels supervise the decoder. "
            "These interventions can coexist, so compare them independently before attributing a performance difference to either one."
        )
    if s.experiments:
        lines += [
            "## Reported experiments",
            "These are excerpts from the original papers. Each observation retains its own model variant and setting. No experiment here has been independently reproduced.",
        ]
        for e in graph["edges"]:
            if (
                e["relation"] != "describes"
                or e["subject"][6:] not in s.papers
                or not e["object"].startswith("Experiment:")
            ):
                continue
            ev = graph["evidence"][e["source"]]
            quote = graph["nodes"]["Claim:" + e["source"]]["text"]
            if quote not in ev["content"]:
                raise ValueError("Unsupported experiment")
            if quote.count("\n") <= 4:
                lines.append(
                    "> " + literal(quote.replace("\ufffe", "")) + "\n\n" + citation(ev)
                )
    lines += [
        "## Limits and open questions",
        "The five exports differ in input size, initialization and decoder configuration. Their operator counts cannot rank detector accuracy. Compare proposals before and after top-k selection. A change in membership can affect every query through self-attention.",
        "A useful next experiment holds the backbone, dataset split, augmentation and image size fixed while varying the sampling rule. Report small-object precision and latency separately, then repeat across seeds. Until those measurements exist, the causal effect remains open.",
    ]
    return "\n\n".join(lines)


def draft(s, directory, data):
    graph = json.loads((data / "knowledge/detectors.json").read_text())
    foundation, refs = foundations(s, graph)
    chapters = plan(s)
    related, supplementary = "", {}
    if "related" in chapters:
        from ris.living.related import reading

        related, supplementary = reading(data)
    atomic_write_json(
        directory / "plan.json",
        dict(
            schema_version="1",
            selection=s.model_dump(),
            chapters=chapters,
            supplementary=supplementary,
            concept_evidence=refs,
            dependencies={
                mid: [
                    c
                    for c, ids in refs.items()
                    if any(
                        graph["evidence"][i]["paper_key"]
                        == "arxiv:" + SPECS[mid]["arxiv_id"]
                        for i in ids
                    )
                ]
                for mid in s.papers
            },
        ),
    )
    # Reuse the qualified reference generator, never regenerate the original tracked book.
    book.main(["--illustrated", directory.name + "/source"])
    work = directory / "source"
    for mid in ORDER:
        path = work / (mid + ".qmd")
        if mid not in s.papers:
            path.unlink()
            continue
        text = path.read_text()
        if not s.originals:
            text = text.split("## Reading the original figures")[0]
        if not s.netron:
            text = re.sub(r"::: \{\.content-visible.*?\n:::", "", text, flags=re.S)
        if not s.diagrams:
            text = re.sub(r"^!\[.*?\]\(figures/.*?\.svg\).*$", "", text, flags=re.M)
        if not s.code or mid not in s.repositories:
            text = re.sub(r"^(Source:|[-] \*\*Official code).*$", "", text, flags=re.M)
        if not s.maths:
            text = re.sub(
                r"From the paper's LaTeX.*?(?:\$\$\n.*?\n\$\$|```latex.*?```)",
                "",
                text,
                flags=re.S,
            )
        if s.depth != "advanced":
            text = re.sub(
                r"## Operator-level view.*?(?=## From the paper)", "", text, flags=re.S
            )
        if s.depth == "overview":
            text = re.sub(r"## Modules.*?(?=## From the paper)", "", text, flags=re.S)
        atomic_write_text(
            path,
            text.replace(
                "## Architecture at a glance",
                EVOLUTION[mid] + "\n\n## Architecture at a glance",
            ),
        )
    for f in (work / "figures").iterdir():
        if not any(f.name in (work / (m + ".qmd")).read_text() for m in s.papers):
            f.unlink()
    (work / "comparison.qmd").unlink()
    atomic_write_text(
        work / "index.qmd",
        "# Reader’s guide {.unnumbered}\n\nLocal editorial draft for review. "
        "Original images retain their stated licenses. Permission for redistribution is unresolved. "
        "The selected topic is a reading preference. Coverage is restricted to the listed detector papers.\n\n"
        "Read the graph as an exported computation. A runtime shape holds for its example input. Static inference estimates structure. "
        "A proposed alignment needs human review. Neither kind of graph evidence reproduces benchmark accuracy.",
    )
    if "foundations" in chapters:
        atomic_write_text(work / "foundations.qmd", foundation)
    atomic_write_text(work / "synthesis.qmd", synthesis(s, graph))
    if related:
        atomic_write_text(work / "related.qmd", related)
    config = (
        "project:\n  type: book\nbook:\n  title: "
        + json.dumps(TITLE)
        + "\n  chapters:\n"
    )
    config += "".join("    - " + name + ".qmd\n" for name in chapters)
    atomic_write_text(
        work / "_quarto.yml",
        config
        + "format:\n  html:\n    html-math-method: mathml\n  epub: default\nexecute:\n  enabled: false\n",
    )
    return work


def compile_book(ctx):
    data = data_dir()
    s = Selection.model_validate(ctx.payload)
    directory = data / "editions" / ctx.job_id
    if (directory / "manifest.json").exists():
        return json.loads((directory / "manifest.json").read_text())
    directory.mkdir(parents=True, exist_ok=True)
    if (directory / "source").exists():
        (directory / "source").rename(
            directory
            / ("interrupted-" + str(ctx.attempt) + "-" + utc_now().replace(":", "-"))
        )
    work = draft(s, directory, data)
    return render_draft(work, s, ctx.job_id, ctx.heartbeat)


def render_draft(work, s, job_id, heartbeat):
    directory = work.parent
    outputs = {}
    for fmt in dict.fromkeys(s.formats):
        heartbeat()
        if fmt == "pdf":
            from ris.living.pdf import render

            render(work)
            output = work / "_build/pdf/book.pdf"
        else:
            command = [quarto_path(), "render", str(work), "--to", fmt]
            if fmt == "epub":
                command += ["--output-dir", "_build/epub"]
            result = subprocess.run(
                command, capture_output=True, text=True, timeout=300
            )
            if result.returncode:
                raise RuntimeError(result.stderr[-900:])
            output = (
                work / "_book/index.html"
                if fmt == "html"
                else next((work / "_build/epub").glob("*.epub"))
            )
        outputs[fmt] = dict(
            file=str(output.relative_to(directory)), sha256=sha256_file(output)
        )
    if {"epub", "html"} <= outputs.keys():
        verify(work, list((work / "figures").glob("fig-paper-*")))
    manifest = dict(
        title=TITLE,
        job=job_id,
        created=utc_now(),
        status="editorial review required",
        chapters={f.stem: sha256_file(f) for f in work.glob("*.qmd")},
        outputs=outputs,
    )
    atomic_write_json(directory / "manifest.json", manifest)
    return manifest


def controller():
    c = Controller(data_dir() / "workflow.sqlite")
    c.register("living_book", compile_book)
    from ris.living.updates import refresh

    from ris.living.reader import render

    c.register("library_book", render)
    c.register("living_patch", refresh)
    return c


if __name__ == "__main__":
    c = controller()
    import sys

    selection = Selection(
        coverage="extended" if "--extended" in sys.argv else "foundations",
        formats=["html", "epub", "pdf"],
    )
    jid = c.submit("living_book", selection.model_dump())
    print("Job", jid, flush=True)
    c.run_until_idle(["living_book"])
    print(c.job(jid))
    if c.job(jid)["state"] != "SUCCEEDED":
        raise SystemExit(1)
