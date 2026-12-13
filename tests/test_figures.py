"""P2.13 figure engine: LaTeX parsing (Plan A), PDF grouping and crops (Plans B/C), records."""
from __future__ import annotations

import io
import tarfile

import pytest

from ris.contracts.models import FigureCategory, FigureLicense, FigureRecord, VerificationStatus
from ris.figures import latex as lx
from ris.figures import pdf as px
from ris.figures.engine import classify, resolve_hyphens, similarity

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00"
       b"\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


def _tar(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


MAIN = rb"""\documentclass{article}
\graphicspath{{figs/}}
\begin{document}
\section{Introduction}
See Figure~\ref{fig:arch}. % \begin{figure}\includegraphics{commented}\caption{ignored}\end{figure}
\input{sec/method}
\section{Experiments}
\begin{figure}
\begin{minipage}{.5\linewidth}\includegraphics[width=\linewidth]{plot_a}\caption{Left plot of AP.}\end{minipage}
\begin{minipage}{.5\linewidth}\includegraphics{./figs/plot_b.png}\caption{Right plot {\bf with} braces.}\end{minipage}
\end{figure}
\end{document}
"""
METHOD = rb"""\section{Method}
\begin{figure*}
\includegraphics{arch}
\caption{Overview of the \textbf{model}: backbone, encoder and decoder.}\label{fig:arch}
\end{figure*}
"""
REBUTTAL = rb"""\documentclass{article}\begin{document}\begin{figure}\includegraphics{x}\caption{R}\end{figure}\end{document}"""


def test_latex_main_file_order_assets_segments_and_citations():
    blob = _tar({"main.tex": MAIN, "sec/method.tex": METHOD, "rebuttal.tex": REBUTTAL,
                 "figs/arch.pdf": b"%PDF-1.4 fake", "figs/plot_a.png": PNG, "figs/plot_b.png": PNG,
                 "../evil.tex": b"\\documentclass{x}" + b"A" * 50_000, "/abs.png": PNG})
    tex, assets = lx.read_eprint(blob)
    assert "../evil.tex" not in tex and "evil.tex" not in tex and "abs.png" not in assets
    assert lx.main_file(tex) == "main.tex"  # the rebuttal also has \documentclass but expands to less text
    figs = lx.figures(tex, assets)
    assert [f.env for f in figs] == ["figure*", "figure"]  # \input expanded in place; commented figure ignored
    arch, plots = figs
    assert [a["path"] for a in arch.assets] == ["figs/arch.pdf"] and arch.labels == ["fig:arch"]
    assert arch.section == "Method" and "Introduction" in arch.cited_in
    assert lx.plain(arch.captions[0]).startswith("Overview of the model")
    assert [s["graphics"] for s in plots.segments] == [["plot_a"], ["./figs/plot_b.png"]]
    assert lx.plain(plots.segments[1]["caption"]) == "Right plot with braces."
    assert {a["graphic"] for a in plots.assets} == {"plot_a", "./figs/plot_b.png"}


def test_grouping_is_column_aware_and_keeps_multi_panel_figures_whole():
    layout = {"page_sizes": {"1": [600, 800]}, "pictures": [
        {"page": 1, "bbox": [50, 600, 280, 750], "caption": "Figure 2: right caption wrongly linked by layout"},
        {"page": 1, "bbox": [320, 600, 550, 750], "caption": ""},
        {"page": 1, "bbox": [50, 300, 280, 420], "caption": "(a) panel"},
        {"page": 1, "bbox": [320, 300, 550, 420], "caption": "(b) panel"},
        {"page": 1, "bbox": [50, 80, 550, 140], "caption": "logo"}],
        "captions": [{"page": 1, "bbox": [50, 570, 280, 590], "text": "Figure 1: Left figure."},
                     {"page": 1, "bbox": [320, 570, 550, 590], "text": "Figure 2: Right figure."},
                     {"page": 1, "bbox": [50, 260, 550, 280], "text": "Figure 3: Two panels."}]}
    figs = {f.number: f for f in px.group(layout, [])}
    assert figs["1"].pictures == [[50, 600, 280, 750]]      # nearest caption below in the same column
    assert figs["2"].pictures == [[320, 600, 550, 750]]
    assert len(figs["3"].pictures) == 2 and figs["3"].bbox == [50, 300, 550, 420]
    assert figs["3"].subcaptions == ["(a) panel", "(b) panel"]
    assert all([50, 80, 550, 140] not in f.pictures for f in figs.values())  # no caption near it: not a figure


def test_text_layer_caption_fills_a_gap_and_letters_are_figure_numbers():
    layout = {"page_sizes": {"5": [600, 800]}, "captions": [],
              "pictures": [{"page": 5, "bbox": [60, 377, 280, 490], "caption": "body text"}]}
    anchors = [{"page": 5, "number": "5", "text": "Figure 5. The fusion block.", "bbox": [100, 377, 230, 385]},
               {"page": 5, "number": "A", "text": "Figure A. Appendix.", "bbox": [60, 100, 300, 110]}]
    figs = {f.number: f for f in px.group(layout, anchors)}
    assert figs["5"].caption_source == "pdf text layer"
    assert figs["5"].pictures == [[60, 385.5, 280, 490]]  # caption line inside the box: trimmed, not cropped into
    assert list(figs) == ["5", "A"]


def test_caption_check_survives_soft_hyphens_and_line_breaks():
    page = "Fig. 5: Out of distribution gen￾eralization for rare classes.\nEven though no im-\nage in the"
    assert px.caption_on_page_text(page, "Fig. 5: Out of distribution generalization for rare classes. Even")
    assert not px.caption_on_page_text(page, "Fig. 9: A completely different caption about latency")


def test_vector_crop_and_render_keep_the_region():
    from PIL import Image

    img = Image.new("RGB", (600, 800), "white")
    for x in range(100, 300):
        for y in range(100, 200):
            img.putpixel((x, y), (0, 0, 0))
    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=72)
    pdf = buf.getvalue()
    vec = px.vector_crop(pdf, 1, [100, 600, 300, 700], [600, 800])
    import pypdfium2 as pdfium

    assert vec == px.vector_crop(pdf, 1, [100, 600, 300, 700], [600, 800])  # same region, same bytes
    w, h = pdfium.PdfDocument(vec)[0].get_size()
    assert round(w) == 206 and round(h) == 106  # region plus 3 pt padding on each side
    png, meta = px.render_region(pdf, 1, [100, 600, 300, 700], [600, 800])
    assert meta["width_px"] >= 1600 and meta["dpi"] >= 200 and not px.blank(png)


def test_categories_and_matching():
    assert classify("Fig. 2: DETR uses a conventional CNN backbone ... transformer encoder ... decoder")[0] \
        == FigureCategory.ARCHITECTURE
    assert classify("Figure 3: Convergence curves of Deformable DETR")[0] == FigureCategory.BENCHMARK_PLOT
    assert classify("Figure 7: Ablating Fixed Architecture RF100-VL")[0] == FigureCategory.ABLATION_PLOT
    assert classify("Fig. 9: A photograph")[0] == FigureCategory.UNKNOWN  # no rule fits: unknown, not a guess
    assert similarity("Overview of RT-DETR. We feed the features", "Overview of . We feed the features") >= 0.8


def test_figure_record_contract_requires_explicit_unknowns():
    lic = FigureLicense(url=None, source="test", reuse="unknown", publication_allowed=False)
    rec = FigureRecord(figure_id="fig:arxiv:2005.12872v3:A", paper_key="arxiv:2005.12872", paper_version=3,
                       printed_number="A", figure_number=None, category=FigureCategory.UNKNOWN, extraction_method="page_link",
                       license=lic, attribution="x", verification_status=VerificationStatus.UNVERIFIED,
                       unresolved=["display", "bbox"])
    assert rec.display is None and rec.bbox is None and "display" in rec.unresolved
    with pytest.raises(ValueError):
        FigureRecord(**{**rec.model_dump(), "figure_id": "not-a-figure-id"})


def test_line_break_hyphens_follow_the_authors_spelling():
    cap = "benefit of dataset\ufffespecific NAS on the COCO\ufffe optimized architec\ufffeture for well\ufffeknown cases"
    latex = "benefit of dataset-specific NAS by transferring the COCO-optimized architecture"
    fixed, how = resolve_hyphens(cap, latex, "well-known results")
    assert fixed == "benefit of dataset-specific NAS on the COCO-optimized architecture for well-known cases"
    assert [d["basis"] for d in how] == ["latex caption", "latex caption", "latex caption", "paper text"]
    fixed, how = resolve_hyphens("a gen\ufffeeralization", None, "no evidence here")
    assert fixed == "a gen-eralization" and how == [{"word": "gen-eralization", "basis": "unresolved: hyphen kept"}]


def test_bookcheck_compares_letters_and_keeps_authors_hyphens():
    from ris.figures.bookcheck import hyphen_printed, letters

    printed = "benefit of dataset-\nspecific NAS by trans￾\nferring the COCO￾\noptimized model"
    assert letters("dataset-specific NAS by transferring the COCO-optimized") in letters(printed)
    assert hyphen_printed("dataset-specific", printed)          # LaTeX broke the line at the author's hyphen
    assert hyphen_printed("COCO-optimized", printed)            # broken there and marked by pdfium
    assert not hyphen_printed("dataset-specific", "benefit of datasetspecific NAS")  # the reference-04 defect
