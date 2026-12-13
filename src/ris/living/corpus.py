"""Expand development sources without opening the held-out evaluation material."""

import json

from ris.artifacts.store import ArtifactStore
from ris.common.io import atomic_write_json
from ris.common.paths import data_dir, repo_root
from ris.extraction.pdf_native import extract_evidence
from ris.sources.arxiv import ArxivClient

# Distinctive title fragments guard against ID mistakes.
READING = {
    "1311.2524": "rich feature",
    "1504.08083": "fast r-cnn",
    "1506.01497": "faster r-cnn",
    "1506.02640": "you only look once",
    "1512.02325": "single shot",
    "1512.03385": "deep residual",
    "1612.03144": "feature pyramid",
    "1703.06870": "mask r-cnn",
    "1708.02002": "focal loss",
    "1804.02767": "yolov3",
    "1904.01355": "fcos",
    "1904.07850": "objects as points",
    "1902.09630": "generalized intersection",
    "1703.06211": "deformable convolutional",
    "1811.11168": "deformable convnets",
    "2010.11929": "image is worth",
    "2012.12877": "training data-efficient",
    "2103.14030": "swin transformer",
    "2104.14294": "self-supervised vision",
    "2304.07193": "dinov2",
    "2111.06377": "masked autoencoders",
    "2106.00666": "you only look at one sequence",
    "2104.01318": "efficient detr",
    "2201.03545": "convnet",
    "2303.05499": "grounding dino",
}


def main():
    out = repo_root() / "docs/qualification"
    base = json.loads((out / "corpus-v1.json").read_text())
    assert not set(READING) & {
        p["arxiv_id"] for p in base["development"] + base["held_out"]
    }
    store = ArtifactStore(data_dir() / "artifacts")
    client = ArxivClient(store=store)
    entries, snap = client.metadata(list(READING))
    recs = []
    for e in entries:
        aid = e.arxiv.base
        print(aid, e.title[:83], flush=True)
        if READING[aid] not in e.title.casefold():
            print("Review ID", aid, flush=True)
            continue
        recs.append(
            dict(
                arxiv_id=aid,
                title=e.title,
                version=e.latest_version,
                source=snap.sha256,
            )
        )
    cache = data_dir() / "knowledge/related"
    cache.mkdir(parents=True, exist_ok=True)
    for r in recs:
        aid = r["arxiv_id"]
        path = cache / (aid + ".json")
        try:
            if (
                not path.exists()
                or json.loads(path.read_text())["version"] != r["version"]
            ):
                ref = client.pdf(aid, r["version"])
                pages = extract_evidence(
                    store.get(ref.sha256),
                    artifact=ref,
                    paper_key="arxiv:" + aid,
                    paper_version=r["version"],
                    source_uri=ref.source_uri,
                )
                if not pages:
                    raise ValueError("empty text")
                atomic_write_json(
                    path,
                    dict(
                        version=r["version"],
                        pdf=ref.sha256,
                        pages=[e.model_dump(mode="json") for e in pages],
                    ),
                )
            doc = json.loads(path.read_text())
            r.update(pdf=doc["pdf"], pages=len(doc["pages"]))
            print(aid, r["pages"], "pages", flush=True)
        except Exception as exc:
            print(aid, "deferred", type(exc).__name__, flush=True)
    registry = json.loads((data_dir() / "models/registry.json").read_text())["models"]
    # Bind license metadata to its original immutable API response or pinned local checkout.
    for mid, model in registry.items():
        repo = model["official_repository"]
        url = "https://api.github.com/repos/" + repo["canonical"]
        row = store.db.execute(
            "SELECT sha256 FROM artifact_sources WHERE lower(source_uri)=lower(?) ORDER BY retrieved_utc DESC",
            (url,),
        ).fetchone()
        if row:
            if (
                json.loads(store.get(row[0]))["license"]["spdx_id"]
                != repo["license_spdx"]
            ):
                raise ValueError("Repository license metadata differs")
            repo["license_metadata_sha256"] = row[0]
        elif mid == "dino-4scale":
            path = data_dir() / "vendor/src/dino/LICENSE"
            repo["license_file_sha256"] = store.put(
                path.read_bytes(),
                media_type="text/plain",
                source_uri=repo["url"] + "/blob/" + repo["commit"] + "/LICENSE",
            ).sha256
        else:
            raise ValueError("Missing repository license record")
    base.update(
        corpus_id="detector-reading-v2",
        related=recs,
        repositories={k: v["official_repository"] for k, v in registry.items()},
        policy="Keep original development and held-out partitions unchanged. Related papers are separate development reading. Never tune on held-out papers.",
    )
    atomic_write_json(out / "detector-reading-v2.json", base)
    if len(recs) != 25 or not all("pdf" in r for r in recs):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
