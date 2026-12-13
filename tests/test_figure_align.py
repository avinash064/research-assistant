import pytest

from ris.figures.align import link_figure

REC = {"figure_id": "f1", "category": "architecture", "caption": "Fig. 1. Backbone and positional encoding"}
ALN = {"id": "a", "concept": "backbone", "status": "proposed", "modules": [{"path": "encoder"}],
       "operators": ["conv"], "source": [{"file": "net.py", "line": 8}], "paper": {"equations": ["eq1"]}}
IR = {"ir_id": "ir", "alignments": [ALN, dict(ALN, id="b", concept="positional_encoding", modules=[])],
      "equations": [{"id": "eq1"}]}


def test_many_to_many():
    for fid in ["f1", "f2"]:
        out = link_figure(dict(REC, figure_id=fid), "detr-r50", IR, {})
        a, b = out["architecture_ir_refs"]
        assert a["modules"] == ["encoder"] and a["evidence"]["caption_phrase"] == "Backbone"
        assert b["operators"] == ["conv"] and b["alignment_id"] == "b"
        assert out["related_equations"] == ["eq1"] and out["netron_operator_ids"] == ["conv"]
        assert a["state"] == b["state"] == "proposed"


@pytest.mark.parametrize("aln", [None, dict(ALN, modules=[], operators=[]), dict(ALN, status="unaligned")])
def test_missing_graph_evidence(aln):
    ir = dict(IR, alignments=[aln]) if aln else None
    assert not any(link_figure(REC, "detr-r50", ir, {}).values())


@pytest.mark.parametrize("state,name,result", [("verified", " ", "proposed"), ("bad", "Ada", "proposed"),
                                               ("verified", "Ada", "verified"), ("rejected", "Ada", "rejected")])
def test_review(state, name, result):
    reviews = {"f1|backbone": {"state": state, "reviewer": name}}
    out = link_figure(REC, "detr-r50", dict(IR, alignments=[ALN]), reviews)
    assert out["architecture_ir_refs"][0]["state"] == result
    assert bool(out["source_code_refs"]) == (result != "rejected")
