"""N06 paper-to-graph alignment on a synthetic IR and an in-memory LaTeX archive."""
import gzip
import io
import tarfile

from ris.modelarch import align as AL

TEX = r"""\section{Method}
% \begin{equation} commented out \end{equation}
We use multi-head attention:
\begin{equation}\label{eq:attn}
\text{Attention}(Q,K,V)=\text{softmax}(QK^T/\sqrt{d})V
\end{equation}
The matching is found with the Hungarian algorithm:
\begin{equation}\hat\sigma=\argmin_\sigma \sum_i L(y_i,\hat y_{\sigma(i)})\end{equation}
"""


def _tar(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_tex_files_reads_only_tex_in_memory_and_handles_single_gzip():
    blob = _tar({"main.tex": TEX.encode(), "fig.png": b"\x89PNG", "../evil.tex": b"x", "big.tex": b"a" * (AL.MAX_MEMBER + 1)})
    files = AL.tex_files(blob)
    assert set(files) == {"main.tex", "../evil.tex"}  # names are data here; nothing is written to disk
    assert AL.tex_files(gzip.compress(TEX.encode())) == {"main.tex": TEX}


def test_equations_have_locators_labels_and_sections():
    eqs = AL.equations({"main.tex": TEX}, "a" * 64)
    assert len(eqs) == 2  # the commented-out environment is ignored
    attn = eqs[0]
    assert attn["label"] == "eq:attn" and attn["section"] == "Method" and "softmax" in attn["latex"]
    assert attn["locator"] == {"eprint_sha256": "a" * 64, "file": "main.tex", "line_start": 4, "line_end": 6}
    assert "\\label" not in attn["latex"] and "multi-head attention" in attn["context_before"]


def _ir():
    nodes = [
        {"id": "n_mm", "op_type": "MatMul", "module_path": "enc.attn", "inputs": ["x"], "outputs": ["a"],
         "source": {"file": "m.py", "line": 10, "symbol": "forward", "package": "transformers"}},
        {"id": "n_sm", "op_type": "Softmax", "module_path": "enc.attn", "inputs": ["a"], "outputs": ["b"],
         "source": {"file": "m.py", "line": 11, "symbol": "forward", "package": "transformers"}},
        {"id": "n_box", "op_type": "MatMul", "module_path": "bbox_predictor", "inputs": ["b"], "outputs": ["c"],
         "source": None},
        {"id": "n_sig", "op_type": "Sigmoid", "module_path": "", "inputs": ["c"], "outputs": ["boxes"], "source": None},
    ]
    modules = [{"path": "", "class": "pkg.Detector"}, {"path": "enc", "class": "pkg.Encoder"},
               {"path": "enc.attn", "class": "pkg.DetrAttention"}, {"path": "bbox_predictor", "class": "pkg.DetrMLPPredictionHead"},
               {"path": "pos", "class": "pkg.DetrSinePositionEmbedding"}]
    return {"graph": {"nodes": nodes, "modules": modules}}


PAGES = [(3, "Each layer has a multi-head self-attention module. We add positional encodings to the input."),
         (4, "The FFN predicts the normalized center coordinates of the box. A two-stage variant is also proposed."),
         (5, "We use the Hungarian algorithm for bipartite matching.")]


def test_alignment_statuses_and_bidirectional_links():
    ir = _ir()
    eqs = AL.equations({"main.tex": TEX}, "a" * 64)
    recs = {r["concept"]: r for r in AL.align(ir, eqs, PAGES, model_id="deformable-detr",
                                              config={"two_stage": False})}
    mha = recs["multi_head_attention"]
    assert mha["status"] == "proposed" and mha["modules"] == [{"path": "enc.attn", "class": "pkg.DetrAttention"}]
    assert set(mha["operators"]) == {"n_mm", "n_sm"} and mha["paper"]["equations"] == [eqs[0]["id"]]
    assert mha["paper"]["passages"][0]["page"] == 3 and mha["source"][0]["line"] == 10
    box = recs["box_prediction"]  # the sigmoid lives in the parent but consumes the head's output
    assert box["status"] == "proposed" and set(box["operators"]) == {"n_box", "n_sig"}
    assert recs["hungarian_matching"]["reason"] == "training_only" and not recs["hungarian_matching"]["operators"]
    assert recs["positional_encoding"]["reason"] == "folded_at_export"  # module listed, no operators left
    assert recs["two_stage"]["reason"] == "disabled_in_checkpoint"
    assert "deformable_attention" not in recs  # the paper never mentions it: nothing claimed
    nodes = {n["id"]: n for n in ir["graph"]["nodes"]}
    assert mha["id"] in nodes["n_sm"]["alignments"] and box["id"] in nodes["n_sig"]["alignments"]
    assert mha["id"] in next(m for m in ir["graph"]["modules"] if m["path"] == "enc.attn")["alignments"]
    assert all(r["reviewer"] is None for r in recs.values())  # nothing is self-approved


def test_unnamed_components_are_not_mapped_and_concepts_are_conceptual():
    pages = [(2, "AIFI performs intra-scale feature interaction. Our hybrid encoder ...")]
    recs = {r["concept"]: r for r in AL.align(_ir(), [], pages, model_id="rt-detr-r50vd")}
    assert recs["aifi"]["status"] == "unaligned" and recs["aifi"]["reason"] == "no_naming_evidence"
    assert recs["hybrid_encoder"]["reason"] == "not_in_graph"
    c = AL.conceptual([], PAGES, model_id="dino-4scale")
    assert c["concepts"] and all(x["provenance"] == "conceptual" for x in c["concepts"])
    assert {x["concept"] for x in c["concepts"]} >= {"multi_head_attention", "hungarian_matching"}
