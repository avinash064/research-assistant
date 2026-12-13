"""Local editorial queue. Proposed updates never replace an edition in place."""

import fcntl
import json
import re
import shutil
from contextlib import contextmanager

from ris.common.io import (
    atomic_write_json,
    atomic_write_text,
    canonical_json,
    sha256_bytes,
    sha256_file,
)
from ris.contracts.models import ArtifactRef, Evidence
from ris.extraction.pdf_native import extract_evidence
from ris.living.discovery import classify
from ris.living.knowledge import CONCEPTS


def digest(value):
    return sha256_bytes(canonical_json(value).encode())


def chapters(folder):
    return {f.stem: sha256_file(f) for f in sorted(folder.glob("*.qmd"))}


def propose(edition, pdf, aid, version, title):
    if not re.fullmatch(r"\d{4}\.\d{4,5}", aid) or version < 1:
        raise ValueError("Invalid arXiv version")
    source = edition / "source"
    base = chapters(source)
    if base != json.loads((edition / "manifest.json").read_text())["chapters"]:
        raise ValueError("Stale source")
    plan = json.loads((edition / "plan.json").read_text())
    art = ArtifactRef(
        sha256=sha256_bytes(pdf), size_bytes=len(pdf), media_type="application/pdf"
    )
    records = extract_evidence(
        pdf,
        artifact=art,
        paper_key="arxiv:" + aid,
        paper_version=version,
        source_uri=f"https://arxiv.org/pdf/{aid}v{version}",
    )
    if not records or not re.search(
        r"object detect|\bDETR\b", records[0].content, re.I
    ):
        raise ValueError("Detector relevance not established")
    concepts = {}
    for name, (pattern, _) in CONCEPTS.items():
        ev = next((e for e in records if re.search(pattern, e.content, re.I)), None)
        if ev:
            concepts[name] = ev.model_dump(mode="json")
    # A new heading is a candidate reading topic, never a claim of scientific novelty.
    for term in (
        "instance segmentation",
        "open-vocabulary detection",
        "video object detection",
        "rotated object detection",
        "few-shot detection",
        "panoptic segmentation",
    ):
        if term in records[0].content.lower():
            concepts[term] = records[0].model_dump(mode="json")
    if not concepts:
        raise ValueError("No supported concepts")
    shared = sorted(set(plan["concept_evidence"]) & concepts.keys())
    novel = sorted(concepts.keys() - set(shared))
    target = "foundations" if shared and "foundations" in base else "synthesis"
    changes = {target: shared or novel}
    if novel:
        changes["synthesis"] = sorted(set(changes.get("synthesis", []) + novel))
    patch = dict(
        schema_version=1,
        base=base,
        edition=edition.name,
        fields=classify(title),
        shared=shared,
        new_to_edition=novel,
        evidence=concepts,
        changes=changes,
        status="editorial review required",
        title=title,
    )
    key = digest(patch)
    atomic_write_json(edition.parent / "reviews" / (key + ".json"), patch)
    return key


def candidate(edition, key, store):
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Bad patch ID")
    patch = json.loads((edition.parent / "reviews" / (key + ".json")).read_text())
    source = edition / "source"
    if (
        digest(patch) != key
        or patch["edition"] != edition.name
        or chapters(source) != patch["base"]
    ):
        raise ValueError("Stale or altered patch")
    dest = edition.parent / ("candidate-" + key) / "source"
    if dest.exists():
        raise FileExistsError(dest)
    dest.mkdir(parents=True)
    shutil.copytree(source / "figures", dest / "figures")
    shutil.copyfile(source / "_quarto.yml", dest / "_quarto.yml")
    from ris.extraction.pdf_native import verify_locator

    for name in patch["base"]:
        path = source / (name + ".qmd")
        text = path.read_text()
        for fig in re.findall(r"\]\((figures/[^)]+)\)", text):
            if not (dest / fig).is_file():
                raise ValueError("Missing figure")
        if name in patch["changes"]:
            text += "\n\n## Literature update for review\n"
            for concept in patch["changes"][name]:
                e = Evidence.model_validate(patch["evidence"][concept])
                if not verify_locator(store.get(e.artifact.sha256), e):
                    raise ValueError("Citation could not be resolved")
                text += f"\n- {concept.capitalize()} appears in [{e.paper_key}v{e.paper_version}, p. {e.locator.page}]({e.source_uri}#page={e.locator.page}). `{e.evidence_id}`\n"
        atomic_write_text(dest / path.name, text)
    return dest


@contextmanager
def exclusive(root):
    with (root / ".edition-lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def promote(root, job, expected, approval, *, rollback=False):
    """Editorial CLI boundary. No web endpoint. Approval must bind named review to the built manifest."""
    if not re.fullmatch(r"(?:J-[0-9a-f]{16}|candidate-[a-f0-9]{64})", job):
        raise ValueError("Invalid edition")
    with exclusive(root):
        pointer = root / "published.json"
        before = (
            json.loads(pointer.read_text())
            if pointer.exists()
            else {"active": None, "history": []}
        )
        if expected != before["active"]:
            raise ValueError("Stale edition")
        if job.startswith("candidate-") and not rollback:
            patch = json.loads(
                (
                    root / "reviews" / (job.removeprefix("candidate-") + ".json")
                ).read_text()
            )
            if (
                digest(patch) != job.removeprefix("candidate-")
                or patch["edition"] != expected
                or chapters(root / expected / "source") != patch["base"]
            ):
                raise ValueError("Stale patch")
        if rollback and job not in before["history"]:
            raise ValueError("Unknown rollback target")
        folder = root / job
        m = json.loads((folder / "manifest.json").read_text())
        if (
            approval.get("manifest") != digest(m)
            or not approval.get("reviewer", "").strip()
            or approval.get("approved") is not True
            or approval.get("reuse_cleared") is not True
        ):
            raise PermissionError(
                "Signed-off editorial review and rights clearance required"
            )
        if not m["outputs"] or chapters(folder / "source") != m["chapters"]:
            raise ValueError("Changed chapters")
        for item in m["outputs"].values():
            if sha256_file(folder / item["file"]) != item["sha256"]:
                raise ValueError("Changed output")
        atomic_write_json(
            pointer,
            dict(active=job, history=before["history"] + [job], approval=approval),
        )


def refresh(ctx):
    """Process one public paper supplied by the discovery job. Never auto-promote."""
    from ris.artifacts.store import ArtifactStore
    from ris.common.paths import data_dir, repo_root
    from ris.living.compiler import Selection, render_draft
    from ris.sources.arxiv import ArxivClient

    root = data_dir() / "editions"
    job = ctx.payload["base"]
    aid = ctx.payload["arxiv_id"]
    if not re.fullmatch("J-[a-f0-9]{16}", job) or not re.fullmatch(
        r"\d{4}\.\d{4,5}", aid
    ):
        raise ValueError("Unsupported identifier")
    frozen = json.loads((repo_root() / "docs/qualification/corpus-v1.json").read_text())
    if aid in {p["arxiv_id"] for p in frozen["held_out"]}:
        raise ValueError("Held-out paper")
    edition = root / job
    original = json.loads((edition / "manifest.json").read_text())
    if digest(original) != ctx.payload["base_digest"]:
        raise ValueError("Base edition changed")
    plan = json.loads((edition / "plan.json").read_text())
    store = ArtifactStore(data_dir() / "artifacts")
    client = ArxivClient(store=store)
    records, _ = client.metadata([aid])
    record = next(r for r in records if r.arxiv.base == aid)
    ref = client.pdf(aid, record.latest_version)
    key = propose(
        edition, store.get(ref.sha256), aid, record.latest_version, record.title
    )
    ctx.save_checkpoint({"patch": key})
    dest = root / ("candidate-" + key)
    if (dest / "manifest.json").exists():
        return json.loads((dest / "manifest.json").read_text())
    if (dest / "source").exists():
        import uuid

        (dest / "source").rename(dest / ("interrupted-" + uuid.uuid4().hex))
    work = candidate(edition, key, store)
    atomic_write_json(dest / "plan.json", {**plan, "patch": key, "base": job})
    return render_draft(
        work, Selection.model_validate(plan["selection"]), dest.name, ctx.heartbeat
    )


if __name__ == "__main__":
    import argparse

    from ris.common.paths import data_dir
    from ris.living.compiler import controller

    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("arxiv_id")
    args = parser.parse_args()
    if not re.fullmatch(r"J-[0-9a-f]{16}", args.base):
        parser.error("Unknown edition")
    manifest = json.loads(
        (data_dir() / "editions" / args.base / "manifest.json").read_text()
    )
    c = controller()
    job = c.submit(
        "living_patch",
        dict(base=args.base, arxiv_id=args.arxiv_id, base_digest=digest(manifest)),
        max_attempts=2,
    )
    c.run_until_idle(["living_patch"])
    result = c.job(job)
    print(result["state"], (result["result"] or {}).get("job"), result["error"])
    if result["state"] != "SUCCEEDED":
        raise SystemExit(1)
