"""Qualification model specs (N08 order: DETR, Deformable DETR, DINO, RT-DETR, RF-DETR).

Each spec names which discovered artifact to use and how to build the graph. Revisions, hashes and licenses are
never written here: they come from the discovery record (docs/qualification/model-artifacts-v1.json), so a spec
cannot drift from what was verified.

``library_class`` is a class in the installed transformers package (a vetted dependency of the shared venv,
pinned by version). Paper repositories' own code and ``trust_remote_code`` are never executed without approval and
a qualified sandbox.
"""
from __future__ import annotations

SPECS: dict[str, dict] = {
    "detr-r50": {
        "arxiv_id": "2005.12872", "label": "DETR (ResNet-50)",
        "hf_repo": "facebook/detr-resnet-50", "library_class": "DetrForObjectDetection",
        "config_overrides": {"use_pretrained_backbone": False},
        "input_shape": [1, 3, 800, 800], "outputs": ["logits", "pred_boxes"],
        # Official checkpoint linked from the official README; torch.hub names carry the sha256 prefix.
        "official_checkpoint": {"url_endswith": "detr-r50-e632da11.pth", "sha256_prefix": "e632da11"},
    },
    "deformable-detr": {
        "arxiv_id": "2010.04159", "label": "Deformable DETR",
        "hf_repo": "SenseTime/deformable-detr", "library_class": "DeformableDetrForObjectDetection",
        "config_overrides": {"use_pretrained_backbone": False, "disable_custom_kernels": True},
        "input_shape": [1, 3, 800, 800], "outputs": ["logits", "pred_boxes"],
    },
    "dino-4scale": {
        "arxiv_id": "2203.03605", "label": "DINO (4-scale)",
        "hf_repo": None, "library_class": None,
        "blocked": ("No library implementation in the installed transformers 4.57.1 and no Hugging Face artifact from "
                    "the authors. A graph needs the official IDEA-Research/DINO code (custom CUDA ops), which may "
                    "only run after approval in a qualified sandbox."),
    },
    "rt-detr-r50vd": {
        "arxiv_id": "2304.08069", "label": "RT-DETR (ResNet-50-vd)",
        "hf_repo": "PekingU/rtdetr_r50vd", "library_class": "RTDetrForObjectDetection",
        "config_overrides": {"use_pretrained_backbone": False},
        "input_shape": [1, 3, 640, 640], "outputs": ["logits", "pred_boxes"],
    },
    "rf-detr-base": {
        "arxiv_id": "2511.09554", "label": "RF-DETR (base)",
        "hf_repo": "Roboflow/rf-detr-base", "library_class": "RfDetrForObjectDetection",
        "input_shape": [1, 3, 560, 560], "outputs": ["logits", "pred_boxes"],
    },
}
