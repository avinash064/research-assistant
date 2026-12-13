"""N02 discovery: evidence rules and classification, with fake GitHub and Hugging Face sources (no network)."""
import base64
import json

from ris.artifacts.store import ArtifactStore
from ris.modelarch import discovery as D

DETR_P1 = ("End-to-End Object Detection with Transformers\nNicolas Carion, Francisco Massa\nFacebook AI\n"
           "Abstract. ... Training code and pretrained models are available at https://github.com/facebookresearch/detr.")
REFS = "References\n50. Wu, Y.: Detectron2. https:// github.com/facebookresearch/detectron2 (2019)"


def test_code_links_need_a_cue_and_survive_line_breaks():
    links = D.paper_code_links([(1, DETR_P1), (19, REFS),
                                (2, "Our code will be available at https: //github.com/IDEACVR/DINO.")])
    cued = [(lk["page"], lk["url"]) for lk in links if lk["code_cue"]]
    assert cued == [(1, "https://github.com/facebookresearch/detr"), (2, "https://github.com/IDEACVR/DINO")]
    assert any(lk["url"].endswith("detectron2") and not lk["code_cue"] for lk in links)


def test_affiliation_matching_rules():
    assert D.affiliation_match("facebook", DETR_P1)
    assert D.affiliation_match("PekingU", "Yian Zhao1 Peking University 2Baidu Inc.")
    assert D.affiliation_match("Roboflow", "Isaac Robinson1\n1Roboflow, 2Carnegie Mellon University")
    assert D.affiliation_match("SenseTime", "Xizhou Zhu SenseTime Research")
    assert not D.affiliation_match("Intel", "advances in artificial intelligence")
    assert not D.affiliation_match("Xenova", DETR_P1)
    assert not D.affiliation_match("ai", "Facebook AI")  # too short to mean anything


def test_classification_reasons():
    kw = dict(readme_hf=["IDEA-Research/dino-4scale"], official_owner="IDEA-Research", first_page=DETR_P1)
    assert D.classify_hf("IDEA-Research/dino-4scale", **kw)[0] == "official"
    assert D.classify_hf("IDEA-Research/other", **kw) == ("official", "owned by the official repository owner 'IDEA-Research'")
    assert D.classify_hf("facebook/detr-resnet-50", **kw)[0] == "author_affiliated"
    assert D.classify_hf("Xenova/detr-resnet-50", **kw)[0] == "third_party"


def test_readme_links_and_license_flags():
    md = ("| R50 | [model](https://dl.fbaipublicfiles.com/detr/detr-r50-e632da11.pth) |\n"
          "See https://huggingface.co/facebook/detr-resnet-50/tree/main and https://huggingface.co/docs/transformers\n"
          "export: https://github.com/x/y/releases/download/v1/model.onnx")
    r = D.readme_links(md)
    assert "https://dl.fbaipublicfiles.com/detr/detr-r50-e632da11.pth" in r["weights"]
    assert any(u.endswith("model.onnx") for u in r["weights"])
    assert r["huggingface_models"] == ["facebook/detr-resnet-50"]
    assert D.redistribution("apache-2.0") == "permitted with license notice"
    assert D.redistribution(None).startswith("unknown")
    assert D.redistribution("cc-by-nc-4.0").startswith("restricted")


class FakeHTTP:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, params=None):
        from ris.sources.http import FetchError, Response
        key = url + ("?" + "&".join(f"{k}={v}" for k, v in sorted(params.items())) if params else "")
        self.calls.append(key)
        for prefix, body in self.routes.items():
            if key.startswith(prefix):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                return Response(url, 200, data, "application/json", 0.0)
        raise FetchError(f"HTTP 404 for {url}", status=404)


def test_discover_paper_end_to_end_with_fakes(tmp_path):
    readme = base64.b64encode(b"Weights: https://dl.fbaipublicfiles.com/detr/detr-r50-e632da11.pth").decode()
    gh = {"repos/facebookresearch/detr": {"full_name": "facebookresearch/detr", "default_branch": "main",
                                          "html_url": "https://github.com/facebookresearch/detr",
                                          "license": {"spdx_id": "Apache-2.0"}, "stargazers_count": 1},
          "repos/facebookresearch/detr/commits/main": {"sha": "abc123", "commit": {"committer": {"date": "2024"}}},
          "repos/facebookresearch/detr/releases?per_page=30": [],
          "repos/facebookresearch/detr/readme": {"content": readme}}
    http = FakeHTTP({
        "https://huggingface.co/api/papers/2005.12872": {"githubRepo": None},
        "https://huggingface.co/api/models?filter=arxiv:2005.12872": [
            {"id": "facebook/detr-resnet-50", "tags": ["transformers"]},
            {"id": "Xenova/detr-resnet-50", "tags": ["onnx"]}],
        "https://huggingface.co/api/models?filter=onnx": [],
        "https://huggingface.co/api/models/facebook/detr-resnet-50": {
            "sha": "rev1", "siblings": [{"rfilename": "config.json"}, {"rfilename": "README.md"},
                                         {"rfilename": "model.safetensors", "size": 10, "lfs": {"sha256": "f" * 64}}],
            "cardData": {"license": "apache-2.0"}, "library_name": "transformers"},
        "https://huggingface.co/facebook/detr-resnet-50/resolve/rev1/config.json": {
            "model_type": "detr", "num_queries": 100, "secret_field": "ignored"},
        "https://huggingface.co/facebook/detr-resnet-50/resolve/rev1/README.md":
            b"Disclaimer: The team releasing DETR did not write a model card for this model",
        "https://huggingface.co/api/models/Xenova/detr-resnet-50": {
            "sha": "rev2", "siblings": [{"rfilename": "onnx/model.onnx", "size": 5, "lfs": {"sha256": "e" * 64}}],
            "cardData": {}},
    })
    src = D.Sources(ArtifactStore(tmp_path / "a"), gh=lambda path: (200, gh[path]) if path in gh else (404, None),
                    http=http)
    paper = {"arxiv_id": "2005.12872", "paper_key": "arxiv:2005.12872", "title": "DETR"}
    rec = D.discover_paper(paper, [(1, DETR_P1)], src)
    repo = rec["official_repository"]
    assert repo["canonical"] == "facebookresearch/detr" and repo["evidence"][0]["source"] == "paper_text"
    assert repo["evidence"][0]["page"] == 1 and repo["commit"] == "abc123" and repo["license_spdx"] == "Apache-2.0"
    assert repo["readme"]["weights"] == ["https://dl.fbaipublicfiles.com/detr/detr-r50-e632da11.pth"]
    hf = {m["id"]: m for m in rec["huggingface"]}
    assert hf["facebook/detr-resnet-50"]["classification"] == "author_affiliated"
    assert hf["facebook/detr-resnet-50"]["config"] == {"model_type": "detr", "num_queries": 100}
    assert hf["facebook/detr-resnet-50"]["ported_by"].startswith("Hugging Face team")
    assert hf["Xenova/detr-resnet-50"]["classification"] == "third_party"
    assert rec["onnx_artifacts"][0]["repo"] == "Xenova/detr-resnet-50" and not rec["official_onnx_available"]
    assert rec["architecture_family"] == ["detr"]
    assert hf["Xenova/detr-resnet-50"]["relation"] == "unknown_architecture"  # no config.json in the fake
    assert len(src.snapshots) >= 8  # every response is kept in the artifact store
    assert not any("resolve" in c and c.endswith((".safetensors", ".onnx")) for c in http.calls)  # no weights
