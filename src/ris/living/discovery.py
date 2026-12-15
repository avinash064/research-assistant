"""Local research profile and explainable title-level retrieval. No writes to source databases."""

import json
import math
import re
import sqlite3
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ris.common.io import atomic_write_json
from ris.sources.arxiv import ArxivClient
from ris.sources.http import PoliteClient

VERSION = "1.0"
FIELDS = {
    "Computer Vision": [
        "Object detection",
        "Segmentation",
        "Video",
        "Image generation",
        "3D vision",
    ],
    "Deep Learning": ["Transformer", "Diffusion", "Neural network", "Distillation"],
    "LLM and NLP": ["Language model", "Translation", "Retrieval", "Reasoning"],
    "Agentic AI": ["Agent", "Tool use", "Planning", "Multi-agent"],
    "Multimodal AI": [
        "Vision language",
        "Visual question answering",
        "Audio",
        "Multimodal",
    ],
    "Graph Learning": ["Graph neural network", "Graph transformer", "Knowledge graph"],
    "ML Systems": ["Inference", "Quantization", "Distributed training", "Hardware"],
    "Robotics": ["Robot", "Manipulation", "Embodied AI", "Navigation"],
    "Mathematics": ["Optimization", "Geometry", "Probability", "Theorem"],
    "Reinforcement Learning": [
        "Policy gradient",
        "Reward",
        "Reinforcement learning",
        "Offline RL",
    ],
}
ALIASES = {
    "Object detection": ["detr", "object detector", "yolo", "bounding box"],
    "Language model": ["llm", "nlp", "gpt"],
    "Agent": ["agentic", "agents"],
    "Vision language": ["vlm", "vision-language"],
    "Robot": ["robotic", "robotics"],
    "Graph neural network": ["gnn"],
    "Retrieval": ["rag", "reranker"],
    "Reinforcement learning": ["rl", "rlhf"],
    "Image generation": ["text-to-image", "image synthesis"],
}
METHODS = [
    "transformer",
    "diffusion",
    "distillation",
    "retrieval",
    "contrastive",
    "reinforcement learning",
]


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_max_length=300)
    schema_version: Literal["1.0"] = VERSION
    interests: list[str] = []
    topics: list[str] = []
    excluded: list[str] = []
    depth: Literal["overview", "technical", "advanced"] = "technical"
    content: list[str] = []
    followed: list[str] = []
    subscriptions: list[str] = []
    bookmarks: list[str] = []
    progress: dict[str, float] = {}
    policy: Literal["EXTRACTIVE", "LOCAL_ONLY", "HYBRID"] = "EXTRACTIVE"
    notes: dict[str, str] = Field(default_factory=dict)
    collections: dict[str, str] = Field(default_factory=dict)
    history: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check(self):
        if (
            set(self.interests)
            - set(FIELDS)
            - {v for vs in FIELDS.values() for v in vs}
        ):
            raise ValueError("Use custom topics for free text")
        if any(not 0 <= x <= 1 for x in self.progress.values()):
            raise ValueError("Progress must be a fraction")
        return self


class PreferenceChanges(Preferences):
    """Only submitted fields change. Library fields use per-paper edits across open sessions."""

    followed: dict[str, bool] = Field(default_factory=dict)
    bookmarks: dict[str, bool] = Field(default_factory=dict)

    def apply(self, current: Preferences) -> Preferences:
        values = current.model_dump()
        for field, change in self.model_dump(exclude_unset=True).items():
            if field in ("followed", "bookmarks"):
                members = dict.fromkeys(values[field])
                for key, enabled in change.items():
                    if enabled:
                        members[key] = None
                    else:
                        members.pop(key, None)
                values[field] = list(members)
            elif field in {"notes", "collections", "history"}:
                for key, value in change.items():
                    if value.strip():
                        values[field][key] = value.strip()
                    else:
                        values[field].pop(key, None)
            elif field == "progress":
                values[field].update(change)
            else:
                values[field] = change
        return Preferences.model_validate(values)


def preferences(data, update=None):
    path = data / "private/preferences.json"
    if update is not None:
        atomic_write_json(path, update.model_dump())
    return (
        Preferences.model_validate_json(path.read_text())
        if path.exists()
        else Preferences()
    )


def norm(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def match(title, phrase):
    return bool(phrase and re.search(r"\b" + re.escape(norm(phrase)) + r"s?\b", title))


def classify(title):
    text = norm(title)
    labels = []
    for field, children in FIELDS.items():
        hits = [
            c
            for c in children
            if any(match(text, word) for word in [c, *ALIASES.get(c, [])])
        ]
        if hits or match(text, field):
            labels.extend([field, *hits])
    return labels


def snapshot(data):
    records = {}
    for path in [
        *sorted((data / "qualification").glob("*/ingest.sqlite")),
        data / "ingest.sqlite",
    ]:
        if not path.is_file():
            continue
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            db.row_factory = sqlite3.Row
            for r in db.execute("SELECT * FROM discovery_records ORDER BY period,rank"):
                records[r["period"], r["paper_key"]] = dict(r)
        finally:
            db.close()
    return list(records.values())


def feed(rows, profile, cadence="weekly", today=None):
    today = today or date.today()
    interests = set(profile.interests + profile.topics)
    query = norm(" ".join(sorted(interests)))
    words = set(query.split())
    # A title and its expanded controlled terms form a local concept vector.
    expanded = interests | set(classify(query))
    results = []
    for r in rows:
        text = norm(r["title"])
        labels = classify(text)
        if any(
            match(text, x) or x.casefold() in [l.casefold() for l in labels]
            for x in profile.excluded
        ):
            continue
        observed = date.fromisoformat(r["observed_utc"][:10])
        tokens = set(text.split())
        lexical = len(tokens & words) / math.sqrt(max(1, len(tokens) * len(words)))
        concepts = set(labels) & expanded
        custom = [s for s in profile.topics if match(text, s)]
        methods = [s for s in METHODS if match(text, s)]
        semantic = len(concepts) / math.sqrt(max(1, len(labels) * len(expanded)))
        parts = dict(
            lexical=0.20 * lexical,
            semantic=0.15 * semantic,
            topic=0.38 * bool(concepts or custom),
            method=0.12 * any(match(query, s) for s in methods),
            implementation=(0.10 if "code" in profile.content else 0.04)
            * bool(r.get("github_repo")),
            recency=0.05
            / (1 + max(0, (today - observed).days) / (1 if cadence == "daily" else 7)),
        )
        results.append(
            {
                **r,
                "labels": labels,
                "methods": methods,
                "matched": sorted(concepts) + custom,
                "uncertainty": "title match" if labels else "unclassified",
                "score": round(sum(parts.values()), 6),
                "components": parts,
                "window": r.get("period")
                or (
                    observed.isoformat()
                    if cadence == "daily"
                    else observed.strftime("%G-W%V")
                ),
            }
        )
    return sorted(
        results, key=lambda r: (-r["score"], r.get("rank") or 10**6, r["paper_key"])
    )


def history(query, source, client=None):
    """Explicit public keyword search. Do not forward the stored profile."""
    client = client or PoliteClient(max_retries=1, timeout_s=15, max_bytes=2_000_000)
    if source == "openalex":
        result = client.get(
            "https://api.openalex.org/works", params={"search": query, "per_page": 10}
        )
        return [
            {"title": r["title"], "id": r["id"], "year": r["publication_year"]}
            for r in json.loads(result.content)["results"]
        ]
    if source != "arxiv":
        raise ValueError(source)
    return [
        {"title": r.title, "id": r.arxiv.base, "year": r.published.year}
        for r in ArxivClient(client).search('all:"' + query + '"')
    ]
