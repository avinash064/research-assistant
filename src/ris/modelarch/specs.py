"""Qualification model specs (N08 order: DETR, Deformable DETR, DINO, RT-DETR, RF-DETR).

Each spec names which discovered artifact to use and how to build the graph. Revisions, hashes and licenses are
never written here: they come from the discovery record (docs/qualification/model-artifacts-v1.json), so a spec
cannot drift from what was verified.

``library_class`` is a class in the installed transformers package (a vetted dependency of the shared venv,
pinned by version). ``sandboxed`` specs run a paper repository's own code at the discovery commit, only inside the
qualified sandbox (``ris.modelarch.sandbox``, P3.18) and only with the owner's approval
(docs/approvals/2026-12-14-sandboxed-model-code.md). ``trust_remote_code`` is never used.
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
        "arxiv_id": "2203.03605", "label": "DINO (4-scale, ResNet-50)",
        "hf_repo": None, "library_class": None,
        "input_shape": [1, 3, 800, 800], "outputs": ["logits", "pred_boxes"],
        # Official code, run only in the qualified sandbox (P3.18) with the owner's approval.
        "sandboxed": {
            "builder": "dino", "clone": "dino", "label": "dino", "config": "config/DINO/DINO_4scale.py",
            # The README links one Google Drive folder for all checkpoints; this is the file it names for the
            # 4-scale 12-epoch model (49.0 AP). The file id is read from the folder listing at fetch time.
            "weights": {"kind": "readme_drive_folder", "file": "checkpoint0011_4scale.pth"},
            # The official backbone constructor asks torchvision for ImageNet weights (pretrained=True); they are
            # fetched outside the sandbox and then fully overwritten by the checkpoint.
            "torch_hub": ["ResNet50_Weights.IMAGENET1K_V1"],
        },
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
        # The graph comes from the official package code in the sandbox; the HF safetensors stay the Plan A artifact.
        "sandboxed": {
            "builder": "rfdetr", "clone": "rf-detr", "label": "rfdetr", "variant": "RFDETRBase",
            # URL and MD5 are read from the package's own weight table at the pinned commit.
            "weights": {"kind": "package_table", "table": "src/rfdetr/assets/model_weights.py",
                        "member": "RF_DETR_BASE"},
        },
    },
}
