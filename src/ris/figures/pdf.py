"""Plans B and C: figure regions from the published PDF (F02).

* Layout: Docling's default PDF pipeline (already qualified in P0.10) finds picture regions and caption items with
  page numbers and bounding boxes (PDF points, origin bottom-left).
* Grouping: a picture whose own caption starts ``Fig. N``/``Figure N`` belongs to figure N. Panels that carry only
  sub-captions such as ``(a) …`` belong to the nearest figure caption below them on the same page (above when there is
  none below), so multi-panel figures stay whole.
* Plan B: the union region is copied into a one-page PDF with that page box (vector content kept; what lies outside
  the box is clipped from view, not deleted). Plan C: the same region rendered with pypdfium2 at a recorded
  resolution (at least 1600 px wide, at least 200 dpi).
* Locator check: the caption's opening words must be found again on the same page by pypdfium2's own text layer,
  independently of Docling.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

CAPTION = re.compile(r"^\s*(Fig\.|Figure|FIG\.|FIGURE)\s*(\d+|[A-Z](?![a-z]))\s*[.:|]?", re.I)
PAD = 3.0  # points around the region, so strokes on the edge are not cut


@dataclass
class PdfFigure:
    number: str                     # as printed: "3", or "A" for appendix figures
    page: int                       # 1-based
    caption: str
    caption_bbox: list[float]
    caption_source: str = "docling"
    pictures: list[list[float]] = field(default_factory=list)   # [l, b, r, t] each
    subcaptions: list[str] = field(default_factory=list)

    @property
    def bbox(self) -> list[float] | None:
        if not self.pictures:
            return None
        ls, bs, rs, ts = zip(*self.pictures)
        return [min(ls), min(bs), max(rs), max(ts)]


def _box(prov) -> list[float]:
    b = prov.bbox
    if str(b.coord_origin).endswith("TOPLEFT"):  # Docling normally reports BOTTOMLEFT for PDFs
        raise ValueError("unexpected TOPLEFT bbox")
    return [float(b.l), float(b.b), float(b.r), float(b.t)]


def docling_layout(pdf_bytes: bytes) -> dict:
    """Pictures and caption items with page and box. Deterministic for a given Docling version and PDF."""
    import importlib.metadata as md
    import logging

    from docling.datamodel.base_models import DocumentStream
    from docling.document_converter import DocumentConverter

    logging.getLogger("docling").setLevel(logging.ERROR)
    doc = DocumentConverter().convert(DocumentStream(name="paper.pdf", stream=io.BytesIO(pdf_bytes))).document
    pictures = []
    for pic in doc.pictures:
        if not pic.prov:
            continue
        pictures.append({"page": pic.prov[0].page_no, "bbox": _box(pic.prov[0]), "caption": pic.caption_text(doc)})
    captions = []
    for item in doc.texts:
        if str(getattr(item, "label", "")).split(".")[-1].lower() == "caption" and item.prov:
            captions.append({"page": item.prov[0].page_no, "bbox": _box(item.prov[0]), "text": item.text})
    sizes = {int(k): [float(v.size.width), float(v.size.height)] for k, v in doc.pages.items()}
    return {"docling": md.version("docling"), "pictures": pictures, "captions": captions, "page_sizes": sizes}


def text_anchors(pdf_bytes: bytes) -> list[dict]:
    """Caption lines found in pypdfium2's text layer (``Figure 5. …`` at a line start), with their boxes.
    Used for captions Docling's layout model did not label as captions."""
    import pypdfium2 as pdfium

    out = []
    doc = pdfium.PdfDocument(pdf_bytes)
    for i in range(len(doc)):
        tp = doc[i].get_textpage()
        text = tp.get_text_range()
        for m in re.finditer(r"(?m)^[ \t]*(Fig\.|Figure)\s*(\d+|[A-Z])\s*[.:]\s+\S[^\n]*", text):
            boxes = [tp.get_charbox(k) for k in range(m.start(1), min(m.end(), tp.count_chars()))]
            boxes = [b for b in boxes if b[2] > b[0]]
            if not boxes:
                continue
            tail = text[m.start(1):m.start(1) + 600].replace("\r", "")
            caption = re.split(r"\n\s*\n", tail)[0].replace("\n", " ")
            out.append({"page": i + 1, "number": m.group(2), "text": re.sub(r"\s+", " ", caption).strip(),
                        "bbox": [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes),
                                 max(b[3] for b in boxes)]})
    return out


def _key(n: str) -> tuple:
    return (0, int(n), "") if n.isdigit() else (1, 0, n)


def _overlap(a: list[float], b: list[float]) -> float:
    return min(a[2], b[2]) - max(a[0], b[0])


def group(layout: dict, anchors_from_text: list[dict] | None = None) -> list[PdfFigure]:
    """Figures by printed number. Each picture joins the nearest figure caption directly below it in the same
    column (above when none is below); Docling's own picture-caption link is not trusted for this."""
    figs: dict[str, PdfFigure] = {}
    for c in layout["captions"]:
        m = CAPTION.match(c["text"])
        if m and m.group(2) not in figs:  # the first labelled caption for a number is the figure's caption
            figs[m.group(2)] = PdfFigure(number=m.group(2), page=c["page"], caption=c["text"].strip(),
                                         caption_bbox=c["bbox"])
    for a in anchors_from_text or []:
        if a["number"] not in figs:
            figs[a["number"]] = PdfFigure(number=a["number"], page=a["page"], caption=a["text"],
                                          caption_bbox=a["bbox"], caption_source="pdf text layer")
    for pic in layout["pictures"]:
        box = list(pic["bbox"])
        same = [f for f in figs.values() if f.page == pic["page"] and _overlap(f.caption_bbox, box) > 0]
        # a caption line may sit slightly inside the picture box's bottom edge (up to 12 pt)
        below = [f for f in same if f.caption_bbox[3] <= box[1] + 12 and f.caption_bbox[3] < box[3]]
        # captions placed above a figure sit right on top of it; anything further away is not that figure
        above = [f for f in same if box[3] - 4 <= f.caption_bbox[1] <= box[3] + 24]
        if below:
            target = min(below, key=lambda f: abs(box[1] - f.caption_bbox[3]))
            box[1] = max(box[1], target.caption_bbox[3] + 0.5)  # never crop into the caption
        elif above:
            target = min(above, key=lambda f: f.caption_bbox[1] - box[3])
        else:
            continue  # not near any figure caption: not part of a figure (logo, equation image, table art)
        target.pictures.append(box)
        if pic["caption"] and not CAPTION.match(pic["caption"]) and len(pic["caption"]) < 300:
            target.subcaptions.append(pic["caption"].strip())
    return sorted(figs.values(), key=lambda f: _key(f.number))


def _region(bbox: list[float], size: list[float]) -> list[float]:
    l, b, r, t = bbox
    return [max(0.0, l - PAD), max(0.0, b - PAD), min(size[0], r + PAD), min(size[1], t + PAD)]


def vector_crop(pdf_bytes: bytes, page: int, bbox: list[float], size: list[float]) -> bytes:
    """Plan B: one-page PDF whose media and crop boxes are the figure region (vector content kept)."""
    import pypdfium2 as pdfium

    src = pdfium.PdfDocument(pdf_bytes)
    dst = pdfium.PdfDocument.new()
    dst.import_pages(src, [page - 1])
    pg = dst[0]
    l, b, r, t = _region(bbox, size)
    pg.set_mediabox(l, b, r, t)
    pg.set_cropbox(l, b, r, t)
    buf = io.BytesIO()
    dst.save(buf)
    return deterministic_pdf(buf.getvalue())


def deterministic_pdf(data: bytes) -> bytes:
    """PDFium stamps a creation date and a random file ID on save, so the same region would get a new hash on
    every run. Both are blanked with same-length bytes, so cross-reference offsets stay valid."""
    data = re.sub(rb"/CreationDate\(D:[^)]*\)", lambda m: b"/CreationDate(D:" + b"0" * (len(m.group(0)) - 17) + b")", data)
    return re.sub(rb"/ID\s*\[\s*<[0-9A-Fa-f]*>\s*<[0-9A-Fa-f]*>\s*\]",
                  lambda m: re.sub(rb"[0-9A-Fa-f](?=[0-9A-Fa-f]*>)", b"0", m.group(0)), data)


def render_region(pdf_bytes: bytes, page: int, bbox: list[float] | None, size: list[float],
                  *, min_width_px: int = 1600, min_dpi: float = 200.0) -> tuple[bytes, dict]:
    """Plan C: PNG of the region (or of the whole page when bbox is None) and its render metadata."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(pdf_bytes)
    pg = doc[page - 1]
    w, h = pg.get_size()
    l, b, r, t = _region(bbox, [w, h]) if bbox else [0.0, 0.0, w, h]
    scale = max(min_dpi / 72.0, min_width_px / max(1.0, r - l))
    img = pg.render(scale=scale, crop=(l, b, w - r, h - t)).to_pil()
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), {"width_px": img.width, "height_px": img.height, "dpi": round(72.0 * scale, 1),
                            "region": [round(v, 2) for v in (l, b, r, t)]}


def render_pdf_asset(data: bytes, *, min_width_px: int = 1600) -> tuple[bytes, dict]:
    """Render page 1 of an author's PDF figure file (Plan A display), keeping the original file as the artifact."""
    import pypdfium2 as pdfium

    doc = pdfium.PdfDocument(data)
    pg = doc[0]
    w, _h = pg.get_size()
    scale = max(200.0 / 72.0, min_width_px / max(1.0, w))
    img = pg.render(scale=scale).to_pil()
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), {"width_px": img.width, "height_px": img.height, "dpi": round(72.0 * scale, 1)}


def caption_on_page_text(page_text: str, caption: str) -> bool:
    """Independent locator check: the caption's first words occur in pypdfium2's text layer of that page
    (Docling found the caption; this re-finds it in a different parser's text)."""
    def norm(t: str) -> str:  # pdfium marks soft hyphens as U+FFFE; hyphenated line breaks are joined
        t = re.sub(r"[\ufffe\u00ad]", "", t)
        return re.sub(r"[^A-Za-z]+", " ", re.sub(r"-\s*\n\s*", "", t))

    words = re.findall(r"[A-Za-z]{3,}", norm(caption))[:8]
    if len(words) < 3:
        return False
    flat = norm(page_text)
    return " ".join(words[1:6]) in flat or all(w in flat for w in words[:6])


def blank(png: bytes) -> bool:
    from PIL import Image, ImageStat

    img = Image.open(io.BytesIO(png)).convert("L")
    return ImageStat.Stat(img).stddev[0] < 4.0
