"""Local study editions. Keep the originals in the artifact store and cite printed numbering."""

import json
import re
from pathlib import Path
from zipfile import ZipFile

from ris.common.io import atomic_write_bytes, sha256_bytes
from ris.contracts.models import FigureRecord

NOTES = {
    "2005.12872": [
        "Parallel predictions form a set. The order of those predictions has no intrinsic spatial meaning.",
        "The backbone supplies spatial features. A decoder query can combine information from several locations.",
        "Follow each reference point across the image to see the spatial extent of encoder attention.",
        "Compare successive decoder layers at the same overlap threshold to isolate refinement.",
        "Rare combinations test whether matching extends beyond frequent training examples.",
        "Different predicted objects draw on different regions of the encoder memory.",
        "Aggregating predictions by slot exposes preferences for position and scale.",
        "The panoptic head adds pixel assignments to the object representation.",
        "Inspect object boundaries separately from the predicted class.",
        "Self-attention relates queries to each other. Cross-attention reads image features.",
        "Compare masks on the same scene to separate segmentation differences from scene difficulty.",
        "Instance counts expose errors that an image-level example can hide.",
    ],
    "2010.04159": [
        "A reference location anchors the search across feature levels.",
        "Offsets determine where to read. Weights determine how to combine those samples.",
        "Compare convergence at a fixed training epoch before comparing final scores.",
        "Several resolutions retain fine spatial information alongside larger receptive fields.",
        "Gradient magnitudes describe the learning signal for each coordinate.",
        "Track a sampling point across scales before interpreting its attention weight.",
    ],
    "2203.03605": [
        "Backbone and training schedule matter when comparing COCO results.",
        "Separate training queries from the path used to produce detections.",
        "Positive and negative perturbations give the decoder distinct reconstruction targets.",
        "Compare small objects separately because aggregate behavior can obscure scale effects.",
        "Query content and initial position can come from different sources.",
        "Trace which layer receives a gradient from the next refinement step.",
        "A convergence curve compares training budgets as well as precision.",
        "The paired outputs illustrate a case study. They cannot establish an average improvement.",
    ],
    "2304.08069": [
        "Latency comparisons depend on what the benchmark includes in each timed pass.",
        "The confidence threshold changes how many candidates reach postprocessing.",
        "Track where each encoder variant performs within-scale interaction and cross-scale fusion.",
        "The hybrid encoder supplies candidate features to the decoder through query selection.",
        "Fusion combines feature maps at compatible spatial resolutions.",
        "Classification confidence alone can disagree with localization quality.",
        "Changing a threshold can change duplicate suppression and missed detections.",
        "Inspect the same scene across thresholds to isolate the effect of filtering.",
        "Crowded scenes stress assignment between nearby instances.",
        "Difficult examples help identify failure modes for a controlled evaluation.",
    ],
    "2511.09554": [
        "Compare accuracy at matched latency before choosing a deployment point.",
        "Follow the pretrained visual features into the detector and its prediction heads.",
        "Changing a search dimension changes which architectures compete under a fixed budget.",
        "Decoder depth changes sequential work while query count changes the number of predictions.",
        "Varying one setting at a time exposes sensitivity hidden by an aggregate score.",
        "The best setting may depend on dataset characteristics.",
        "Read the ablation within its fixed architecture and training protocol.",
        "Compare small and overlapping objects in the same image across models.",
    ],
}


def literal(text):
    return re.sub(r"([\\`*_{}\[\]<>$@#|^~])", r"\\\1", " ".join(text.split()))


def originals(data: Path, store, paper, figs: Path):
    aid = paper["arxiv_id"]
    path = data / "figures" / f"{aid}.json"
    if not path.exists():
        raise ValueError(f"Missing figure record {aid}")
    records = json.loads(path.read_text())["records"]
    numbers = (
        "123456ABCD" if aid == "2304.08069" else map(str, range(1, len(NOTES[aid]) + 1))
    )
    notes = dict(zip(numbers, NOTES[aid], strict=True))
    if len(records) != len(notes) or {r["printed_number"] for r in records} != set(
        notes
    ):
        raise ValueError("printed figure set changed")
    out = ["## Reading the original figures\n"]
    for r in records:
        FigureRecord.model_validate(r)
        n, version = r["printed_number"], r["paper_version"]
        if version != paper["pdf"]["version"] or not r["page"] or not r["caption"]:
            raise ValueError(r["figure_id"])
        key = "fig-paper-" + aid.replace(".", "-") + "-" + n.lower()
        art = r["display"]
        img = store.get(art["sha256"])
        ext = {"image/png": ".png", "image/jpeg": ".jpg"}[art["media_type"]]
        if sha256_bytes(img) != art["sha256"] or not img.startswith(
            (b"\x89PNG", b"\xff\xd8")
        ):
            raise ValueError(key)
        atomic_write_bytes(figs / (key + ext), img)
        lic = r["license"]
        # The source travels inside the caption: in print, LaTeX floats the figure away from the surrounding text,
        # and an attribution left in a paragraph can end up pages from its image. "Source:" keeps it apart from
        # the authors' own caption, which comes first and unchanged.
        source = (
            f"{literal(r['attribution'])} [Page {r['page']}](https://arxiv.org/pdf/{aid}v{version}#page={r['page']}). "
            f"Reuse policy {literal(lic['reuse'])}. "
            + (
                "Attribution required."
                if lic["publication_allowed"]
                else "Local study only. Obtain clearance before redistribution."
            )
        )
        out.extend(
            [
                f"### Paper figure {n}\n",
                f"{notes[n]} See @{key}.\n",
                f"![{literal(r['caption'])} *Source:* {source}](figures/{key}{ext}){{#{key}}}\n",
            ]
        )
    return "\n".join(out)


def verify(book, expected):
    html = "\n".join(p.read_text() for p in (book / "_book").glob("*.html"))
    (epub,) = (book / "_build/epub").glob("*.epub")
    with ZipFile(epub) as z:
        assert z.testzip() is None
        content = "\n".join(
            z.read(n).decode() for n in z.namelist() if n.endswith(".xhtml")
        )
        assets = {
            sha256_bytes(z.read(n)) for n in z.namelist() if n.startswith("EPUB/media/")
        }
    for image in expected:
        key = image.stem
        assert (
            sha256_bytes(image.read_bytes()) in assets
            and (book / "_book/figures" / image.name).is_file()
        ), key
        for text in (html, content):
            assert (
                f'id="{key}"' in text and f'#{key}"' in text and f"@{key}" not in text
            ), key
    print(
        f"Verified {len(expected)} original images and cross-references in HTML and EPUB"
    )
