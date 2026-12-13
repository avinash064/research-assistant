"""F01-F03 Scientific figure intelligence engine (P2.13).

Run: python -m ris.figures.engine [arxiv_id ...]     (default: the development corpus)

For each paper version it joins three acquisition plans into one FigureRecord per printed figure:

* **The figure number and caption come from the PDF** (Docling caption items, re-found on the page by pypdfium2's own
  text layer). The PDF is the version readers see, so it is the authority for numbering.
* **Plan A** attaches the author's original files: the LaTeX figure environment whose caption best matches the
  printed caption (word overlap >= 0.5), split per caption when one environment holds several figures. Files are
  stored byte-for-byte in the content-addressed store; vector PDFs stay vector.
* **Plan B** copies the printed figure region (all its panels) into a one-page vector PDF; **Plan C** renders that
  region at >= 200 dpi and >= 1600 px wide. When nothing can be located, the record carries a link to the page.

Display: a single author file (PNG/JPEG as is, PDF rendered from the author's file) when the figure is one file;
otherwise the printed region, which keeps panel layout and LaTeX-set labels. No web or generated image is ever used.

Records go to ``$RIS_DATA_DIR/figures/<arxiv_id>.json`` and ``figures/index.json``; images live only in the store.
Licenses come from arXiv's OAI-PMH metadata; publication stays off unless the license grants reuse.
"""
from __future__ import annotations

import io
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from ris.artifacts.store import ArtifactStore
from ris.common.io import atomic_write_json, utc_now
from ris.common.paths import data_dir, repo_root
from ris.contracts.models import (FigureArtifact, FigureCategory, FigureExtraction, FigureLicense, FigureRecord,
                                  VerificationStatus)
from ris.figures import latex as lx
from ris.figures import pdf as px

MATCH_MIN = 0.5
CATEGORY_RULES: list[tuple[FigureCategory, str]] = [
    (FigureCategory.ABLATION_PLOT, r"\bablat\w*|\bsensitivity analysis\b"),
    (FigureCategory.ARCHITECTURE, r"\barchitecture\b|\boverview of\b|\bframework\b|\boverall (pipeline|structure)\b|"
                                  r"\billustration of the proposed [\w\s-]*(detector|model|network)\b|"
                                  r"\bmodel structure\b|\bpipeline of\b|\bdirectly predicts\b"),
    (FigureCategory.ATTENTION_VISUALIZATION, r"\battention\b.*\b(visuali|map|weights?|for every|reference points)\b|"
                                             r"\bvisuali[sz]\w* (of )?(the )?(multi-scale )?(deformable )?attention|"
                                             r"\bgradient norm\b|\bsampling (points|locations)\b"),
    (FigureCategory.MODULE, r"\bmodule\b|\bblock\b|\bhead\b|\bencoder structure\b|\bfusion\b"),
    (FigureCategory.BENCHMARK_PLOT, r"\bconvergence\b|\bpareto\b|\blatency\b|\b(AP|mAP)\b.*\b(compar|after each|"
                                    r"versus|vs\.?)\b|\bcurves?\b|\bspeed\b|\bnumber of (boxes|instances)\b|"
                                    r"\bstate-of-the-art performance\b|\bcompared (to previously|with other)\b"),
    (FigureCategory.QUALITATIVE_RESULTS, r"\bqualitative\b|\bpredictions?\b|\bdetection results?\b|\bfailure case\b|"
                                         r"\bvisuali[sz]\w* (of )?(all )?(box |model )?predictions?\b"),
    (FigureCategory.WORKFLOW, r"\b(training|inference) (pipeline|procedure|process|workflow)\b"),
    (FigureCategory.METHODOLOGY, r"\billustration of\b|\bcomparison of\b|\bdemonstration\b|\bstructure of\b|"
                                 r"\bquery (initiali[sz]ation|selection)\b|\bsearch space\b|\bbox update\b|"
                                 r"\bconstructing\b"),
    (FigureCategory.DATASET_ILLUSTRATION, r"\bdataset characteristics\b|\bsamples? from\b|\bannotations?\b"),
    (FigureCategory.MATH_ILLUSTRATION, r"\bgeometric\b|\bcoordinate system\b"),
]
PERMISSIVE = ("creativecommons.org/licenses/by/", "creativecommons.org/licenses/by-sa/",
              "creativecommons.org/publicdomain/zero/")


def words(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z]{3,}", text)}


def similarity(a: str, b: str) -> float:
    wa, wb = words(a), words(b)
    return len(wa & wb) / max(1, min(len(wa), len(wb)))


COMPONENTS = r"\b(backbone|encoder|decoder|transformer|FFN|feed forward|prediction heads?|object queries)\b"


HYPHEN_MARK = re.compile(r"([A-Za-z0-9]+)[\ufffe\u00ad]\s*([A-Za-z0-9]+)")


def resolve_hyphens(caption: str, latex_plain: str | None, paper_text: str) -> tuple[str, list[dict]]:
    """pdfium marks a hyphen at a line end with U+FFFE without saying whether the author wrote it. The author's
    LaTeX caption decides (``dataset-specific`` keeps it, ``architecture`` drops it); without LaTeX, the paper's
    own spelling elsewhere decides; with neither, the hyphen is kept and the word is reported."""
    decisions: list[dict] = []
    flat = re.sub(r"[\ufffe\u00ad]\s*", "", paper_text)

    def fix(m: re.Match) -> str:
        left, right = m.group(1), m.group(2)
        hyph, joined = f"{left}-{right}", f"{left}{right}"
        for basis, text in (("latex caption", latex_plain or ""), ("paper text", flat)):
            n_h = len(re.findall(rf"\b{re.escape(hyph)}\b", text, re.I))
            n_j = len(re.findall(rf"\b{re.escape(joined)}\b", text, re.I))
            if n_h or n_j:
                word = hyph if n_h >= n_j else joined
                decisions.append({"word": word, "basis": basis})
                return word
        decisions.append({"word": hyph, "basis": "unresolved: hyphen kept"})
        return hyph

    return HYPHEN_MARK.sub(fix, caption), decisions


def classify(caption: str) -> tuple[FigureCategory, str | None]:
    body = px.CAPTION.sub("", caption or "", count=1)
    parts = sorted({m.group(1).lower() for m in re.finditer(COMPONENTS, body, re.I)})
    if len(parts) >= 3:  # a caption that walks through three or more model components describes the architecture
        return FigureCategory.ARCHITECTURE, f"caption names {len(parts)} model components: {', '.join(parts)}"
    first = re.split(r"(?<=[.!?])\s", body.strip(), maxsplit=1)[0]  # the caption's topic sentence decides first
    for scope, text in (("first sentence", first), ("caption", body)):
        for cat, rx in CATEGORY_RULES:
            m = re.search(rx, text, re.I)
            if m:
                return cat, f"caption keywords ({scope}): '{m.group(0)}'"
    return FigureCategory.UNKNOWN, None


def license_for(arxiv_id: str, store: ArtifactStore) -> FigureLicense:
    from ris.sources.http import PoliteClient

    try:
        resp = PoliteClient().get("https://export.arxiv.org/oai2", params={
            "verb": "GetRecord", "identifier": f"oai:arXiv.org:{arxiv_id}", "metadataPrefix": "arXiv"})
        store.put(resp.content, media_type="application/xml", source_uri=resp.url)
        node = next((e for e in ET.fromstring(resp.content).iter() if e.tag.endswith("license")), None)
        url = node.text.strip() if node is not None and node.text else None
    except Exception:  # noqa: BLE001 - recorded as unknown, never guessed
        return FigureLicense(url=None, source="arXiv OAI-PMH (unreachable)", reuse="unknown",
                             publication_allowed=False)
    if url is None:  # no license element: arXiv's default perpetual non-exclusive distribution license
        url = "http://arxiv.org/licenses/nonexclusive-distrib/1.0/"
    permissive = any(p in url for p in PERMISSIVE)
    m = re.search(r"/licenses/([a-z-]+)/([\d.]+)", url)
    name = ("arXiv non-exclusive distribution license" if "nonexclusive" in url
            else "CC0 1.0" if "publicdomain/zero" in url
            else f"CC {m.group(1).upper()} {m.group(2)}" if m and "creativecommons" in url else url)
    return FigureLicense(url=url, name=name, source="arXiv OAI-PMH metadataPrefix=arXiv",
                         reuse="attribution_required" if permissive else "permission_required",
                         publication_allowed=permissive)


def _art(store: ArtifactStore, data: bytes, *, media: str, role: str, method: FigureExtraction, source_uri: str,
         **extra) -> FigureArtifact:
    ref = store.put(data, media_type=media, source_uri=source_uri)
    if media in ("image/png", "image/jpeg") and "width_px" not in extra:
        from PIL import Image

        im = Image.open(io.BytesIO(data))
        extra.update(width_px=im.width, height_px=im.height)
    return FigureArtifact(role=role, method=method, uri=ref.uri, sha256=ref.sha256, media_type=media,
                          size_bytes=ref.size_bytes, **extra)


def _layout(pdf: bytes, sha: str, data: Path) -> dict:
    cache = data / "figures" / "cache" / f"{sha}.docling.json"
    if cache.exists():
        return json.loads(cache.read_text())
    out = px.docling_layout(pdf)
    atomic_write_json(cache, out)
    return out


def _units(lfigs: list[lx.LatexFigure]) -> list[dict]:
    """Candidate LaTeX figures: one per caption segment, plus the whole environment for multi-caption ones."""
    units = []
    for f in lfigs:
        by_path = {a["path"]: a for a in f.assets}
        for seg in f.segments or [{"caption": f.captions[0] if f.captions else "", "graphics": f.graphics}]:
            assets = [a for a in f.assets if a["graphic"] in seg["graphics"]]
            if not assets and len(f.segments) > 1:  # the main caption of sub-figures: the whole environment
                assets = list(by_path.values())
            units.append({"fig": f, "caption_latex": seg["caption"], "caption": lx.plain(seg["caption"]),
                          "assets": assets})
    return units


def process(paper: dict, store: ArtifactStore, data: Path, eprint_sha: str | None) -> tuple[list[FigureRecord], dict]:
    from ris.extraction.pdf_native import page_texts

    arxiv_id, version = paper["arxiv_id"], paper["pdf"]["version"]
    key = paper["paper_key"]
    pdf = store.get(paper["pdf"]["sha256"])
    layout = _layout(pdf, paper["pdf"]["sha256"], data)
    texts = {p.page: p.text for p in page_texts(pdf)}
    pfigs = px.group(layout, px.text_anchors(pdf))
    units = []
    if eprint_sha:
        tex, assets = lx.read_eprint(store.get(eprint_sha))
        units = _units(lx.figures(tex, assets))
    lic = license_for(arxiv_id, store)
    first_author = (paper.get("first_author") or "").split()[-1] if paper.get("first_author") else "the authors"
    used: set[int] = set()
    records = []
    for pf in pfigs:
        fid = f"fig:{key}v{version}:{pf.number}"
        cap_body = px.CAPTION.sub("", pf.caption, count=1).strip()
        scored = sorted(((similarity(cap_body, u["caption"]), i) for i, u in enumerate(units) if i not in used),
                        reverse=True)
        unit = units[scored[0][1]] if scored and scored[0][0] >= MATCH_MIN else None
        if unit:
            used.add(scored[0][1])
            if pf.caption_source == "pdf text layer":  # the text layer has no caption boundary: end where LaTeX's does
                tail = re.findall(r"[A-Za-z0-9]+", unit["caption"])[-3:]
                m = re.search(r"\W+".join(map(re.escape, tail)) + r"\W?", pf.caption) if tail else None
                if m:
                    pf.caption = pf.caption[:m.end()].strip()
        originals = [_art(store, a["data"], media=a["media_type"], role="original", method=FigureExtraction.LATEX_ASSET,
                          source_uri=f"https://arxiv.org/e-print/{arxiv_id}v{version}#{a['path']}",
                          source_path=a["path"]) for a in (unit["assets"] if unit else [])]
        size = layout["page_sizes"].get(str(pf.page)) or layout["page_sizes"].get(pf.page)
        extracted, crop_meta = [], None
        if pf.bbox and size:
            vec = px.vector_crop(pdf, pf.page, pf.bbox, size)
            extracted.append(_art(store, vec, media="application/pdf", role="extracted",
                                  method=FigureExtraction.PDF_VECTOR_REGION, source_uri=f"ris-figure:{fid}/vector"))
            png, crop_meta = px.render_region(pdf, pf.page, pf.bbox, size)
            extracted.append(_art(store, png, media="image/png", role="extracted", method=FigureExtraction.PDF_PAGE_CROP,
                                  source_uri=f"ris-figure:{fid}/crop", width_px=crop_meta["width_px"],
                                  height_px=crop_meta["height_px"], dpi=crop_meta["dpi"]))
        display, display_reason = None, None
        single = originals[0] if len(originals) == 1 else None
        if single and single.media_type in ("image/png", "image/jpeg"):
            display = single.model_copy(update={"role": "display"})
            display_reason = "the author's single image file"
        elif single and single.media_type == "application/pdf":
            png, meta = px.render_pdf_asset(store.get(single.sha256))
            display = _art(store, png, media="image/png", role="display", method=FigureExtraction.LATEX_ASSET,
                           source_uri=f"ris-figure:{fid}/render-of-original", source_path=single.source_path, **meta)
            display_reason = "rendered from the author's single PDF figure file"
        elif extracted:
            display = extracted[-1].model_copy(update={"role": "display"})
            display_reason = ("the printed region keeps all panels and their labels" if len(originals) > 1 else
                              "the printed region (no usable author file)")
        page_link = FigureArtifact(role="extracted", method=FigureExtraction.PAGE_LINK,
                                   uri=f"https://arxiv.org/pdf/{arxiv_id}v{version}#page={pf.page}")
        if display is None:
            extracted.append(page_link)
        method = display.method if display else FigureExtraction.PAGE_LINK
        pf.caption, hyphens = resolve_hyphens(pf.caption, unit["caption"] if unit else None, " ".join(texts.values()))
        cat, basis = classify(pf.caption)
        # ---- verification
        disp_png = store.get(display.sha256) if display and display.media_type == "image/png" else None
        cap_box, region = pf.caption_bbox, pf.bbox
        gap = None
        if region:
            gap = (region[1] - cap_box[3]) if cap_box[3] <= region[1] + 2 else (cap_box[1] - region[3])
        checks = {
            "caption_on_page": px.caption_on_page_text(texts.get(pf.page, ""), pf.caption),
            "latex_caption_match": round(scored[0][0], 3) if unit else None,
            "region_found": bool(region),
            "crop_adjacent_to_caption": None if gap is None else bool(-6 <= gap <= 60),
            "caption_gap_pt": None if gap is None else round(gap, 1),
            "display_not_blank": None if disp_png is None else not px.blank(disp_png),
            "display_width_px": display.width_px if display else None,
            # >= 1000 px wide, or the author's own raster at its native size (it cannot be sharper than the source)
            "resolution_ok": bool(display and ((display.width_px or 0) >= 1000 or
                                               (display_reason == "the author's single image file"
                                                and (display.width_px or 0) >= 500))),
            "caption_source": pf.caption_source,
            "caption_hyphens_resolved": hyphens or None,
            "hashes_verified": all(store.has(a.sha256) for a in originals + extracted + ([display] if display else [])
                                   if a.sha256),
            "display_reason": display_reason, "region_dpi": (crop_meta or {}).get("dpi"),
            "originals_missing": unit["fig"].missing if unit else None,
            "panels_in_region": len(pf.pictures),
        }
        ok = (checks["caption_on_page"] and display is not None and checks["hashes_verified"]
              and checks["display_not_blank"] is not False and checks["resolution_ok"]
              and checks["crop_adjacent_to_caption"] is not False)
        fig = unit["fig"] if unit else None
        sections = ([fig.section] if fig and fig.section else []) + [s for s in (fig.cited_in if fig else [])
                                                                     if s != (fig.section if fig else None)]
        rec = FigureRecord(
            figure_id=fid, paper_key=key, paper_version=version, printed_number=pf.number,
            figure_number=int(pf.number) if pf.number.isdigit() else None,
            label=(fig.labels[0] if fig and fig.labels else None), category=cat, category_basis=basis,
            multi_panel=max(len(originals), len(pf.pictures)) > 1 or bool(pf.subcaptions),
            panels=max(len(originals), len(pf.pictures), 1), caption=pf.caption,
            caption_latex=unit["caption_latex"].strip() if unit else None, page=pf.page,
            bbox=[round(v, 2) for v in region] if region else None, original_artifacts=originals,
            extracted_artifacts=extracted + ([page_link] if display is not None else []), display=display,
            extraction_method=method, related_sections=sections or None, related_equations=None,
            architecture_ir_refs=None, netron_operator_ids=None, source_code_refs=None, license=lic,
            attribution=(f"Figure {pf.number} from {first_author} et al., “{paper['title']}”, "
                         f"arXiv:{arxiv_id}v{version}. {lic.name or 'License unknown'}."),
            verification=checks,
            verification_status=VerificationStatus.LOCATOR_VERIFIED if ok else VerificationStatus.UNVERIFIED,
            unresolved=[],
        )
        unresolved = [k for k in ("label", "caption_latex", "bbox", "display", "related_sections", "related_equations",
                                  "architecture_ir_refs", "netron_operator_ids", "source_code_refs")
                      if getattr(rec, k) in (None, [])]
        records.append(rec.model_copy(update={"unresolved": unresolved}))
    summary = {"arxiv_id": arxiv_id, "version": version, "figures": len(records),
               "latex_figures": len({id(u["fig"]) for u in units}), "latex_units_unmatched": len(units) - len(used),
               "docling": layout.get("docling"), "license": lic.model_dump()}
    return records, summary


def eprint_for(arxiv_id: str, version: int, store: ArtifactStore, data: Path) -> str | None:
    for ir in (data / "models" / "ir").glob("*.json"):
        if ir.name.endswith(".concepts.json"):
            continue
        ps = json.loads(ir.read_text()).get("paper_source") or {}
        if ps.get("arxiv_id") == arxiv_id and store.has(ps.get("eprint_sha256", "")):
            return ps["eprint_sha256"]
    from ris.sources.arxiv import ArxivClient

    try:
        return ArxivClient(store=store).source(arxiv_id, version).sha256
    except Exception:  # noqa: BLE001 - PDF-only submissions have no usable source
        return None


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    root, data = repo_root(), data_dir()
    store = ArtifactStore(data / "artifacts")
    corpus = json.loads((root / "docs/qualification/corpus-v1.json").read_text())["development"]
    wanted = [a for a in argv if not a.startswith("-")]
    index_path = data / "figures" / "index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {"papers": {}, "figures": {}}
    for paper in corpus:
        if wanted and paper["arxiv_id"] not in wanted:
            continue
        sha = eprint_for(paper["arxiv_id"], paper["pdf"]["version"], store, data)
        records, summary = process(paper, store, data, sha)
        atomic_write_json(data / "figures" / f"{paper['arxiv_id']}.json",
                          {"schema": "ris.figure-records/1", "generated_utc": utc_now(), "summary": summary,
                           "records": [r.model_dump(mode="json") for r in records]})
        index["papers"][paper["arxiv_id"]] = {"title": paper["title"], **summary,
                                              "records": f"figures/{paper['arxiv_id']}.json"}
        for r in records:
            index["figures"][r.figure_id] = {"arxiv_id": paper["arxiv_id"], "number": r.printed_number,
                                             "category": r.category.value,
                                             "display": r.display.sha256 if r.display else None,
                                             "display_media": r.display.media_type if r.display else None,
                                             "originals": [a.sha256 for a in r.original_artifacts],
                                             "extracted": [a.sha256 for a in r.extracted_artifacts if a.sha256]}
        ok = sum(r.verification_status == VerificationStatus.LOCATOR_VERIFIED for r in records)
        print(f"{paper['arxiv_id']:11} figures={len(records):2} verified={ok:2} plan_a="
              f"{sum(bool(r.original_artifacts) for r in records):2} unmatched_latex={summary['latex_units_unmatched']}"
              f" license={summary['license']['name']}")
    index["generated_utc"] = utc_now()
    atomic_write_json(index_path, index)
    # Records are rewritten above without graph links; add them back in the same run so a record on disk is never
    # missing its figure-to-graph alignment (F06).
    from ris.figures import align

    align.main([])


if __name__ == "__main__":
    main()
