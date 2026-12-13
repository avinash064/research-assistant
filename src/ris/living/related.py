"""Concept-led reading paths over supplemental sources. Held-out material is excluded."""

import json

from ris.common.paths import repo_root
from ris.contracts.models import Evidence
from ris.living.illustrate import literal

PATHS = [
    (
        "From region proposals to sets",
        "Compare where the candidate boxes come from. A region proposal, a dense anchor and a learned slot "
        "all restrict the search in different ways. Track the point at which a candidate receives its first label.",
        ["1311.2524", "1504.08083", "1506.01497", "1703.06870", "2104.01318"],
    ),
    (
        "Dense prediction and assignment",
        "Dense predictions create many background examples. A loss that changes their relative weight and "
        "a matching rule that chooses one slot per target address different parts of the learning problem. "
        "Hold the assignment rule fixed when comparing localization losses.",
        [
            "1506.02640",
            "1512.02325",
            "1804.02767",
            "1904.01355",
            "1904.07850",
            "1708.02002",
            "1902.09630",
        ],
    ),
    (
        "Resolution and adaptive sampling",
        "Feature pyramids offer multiple strides. Learned offsets change where a kernel reads on a map. "
        "A detector can use both, so changing either one calls for a separate ablation.",
        ["1612.03144", "1703.06211", "1811.11168"],
    ),
    (
        "Representation and pretraining",
        "Separate the architecture from the training objective. Compare convolution, patch tokens and shifted "
        "windows as ways of sharing spatial information. Then ask which data and supervision produced the weights.",
        [
            "1512.03385",
            "2010.11929",
            "2012.12877",
            "2103.14030",
            "2201.03545",
            "2104.14294",
            "2111.06377",
            "2304.07193",
        ],
    ),
    (
        "Changing the input contract",
        "Image tokens can support object prediction directly. Introducing language also changes what a prediction "
        "is conditioned on. Check whether the evaluation expects a fixed label set or a text query.",
        ["2106.00666", "2303.05499"],
    ),
]


def reading(data):
    corpus = json.loads(
        (repo_root() / "docs/qualification/detector-reading-v2.json").read_text()
    )
    rows = {p["arxiv_id"]: p for p in corpus["related"]}
    held = {p["arxiv_id"] for p in corpus["held_out"]}
    keys = [aid for _, _, ids in PATHS for aid in ids]
    if set(keys) != set(rows) or len(set(keys)) != 25 or set(keys) & held:
        raise ValueError("Reading set mismatch")
    lines = [
        "# Related work by scientific question",
        "These reading paths connect the five detector chapters to foundational papers. "
        "The groupings are proposed by the editors. Source links open the cited versions. "
        "Only the five main detectors have inspected graphs in this edition.",
    ]
    refs = {}
    for label, text, ids in PATHS:
        lines.extend(["## " + label, text])
        for aid in ids:
            r = rows[aid]
            doc = json.loads((data / "knowledge/related" / (aid + ".json")).read_text())
            ev = Evidence.model_validate(doc["pages"][0])
            if (
                ev.artifact.sha256 != r["pdf"]
                or ev.paper_version != r["version"]
                or ev.paper_key != "arxiv:" + aid
            ):
                raise ValueError("Mismatched citation")
            refs[aid] = ev.evidence_id
            lines.append(
                f"- [{literal(r['title'])}]({ev.source_uri}#page={ev.locator.page}) · arXiv {aid}v{r['version']}"
            )
    return "\n\n".join(lines), refs
