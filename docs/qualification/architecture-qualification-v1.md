# Architecture qualification (N08)

Generated 2026-12-13T16:57:04.504170Z by `python -m ris.modelarch.qualify`.

A model counts only when an actual artifact was opened and inspected in the self-hosted Netron.

| Model | Plan | Counted | Graph inspected | Netron | Parity | Runtime shapes | Alignment | Reason for fallback |
|---|---|---|---|---|---|---|---|---|
| DETR (ResNet-50) | A+B | yes | yes | 5/5 | ✓ | 897/897 | proposed 4, unaligned 2 |  |
| Deformable DETR | A+B | yes | yes | 4/4 | ✓ | 1793/1793 | proposed 5, unaligned 3 |  |
| DINO (4-scale) | C | no | no | 0/0 | – | – | – | No library implementation in the installed transformers 4.57.1 and no Hugging Face artifact from the authors |
| RT-DETR (ResNet-50-vd) | A+B | yes | yes | 4/4 | ✓ | 1198/1198 | proposed 3, unaligned 6 |  |
| RF-DETR (base) | A | yes | no | 1/1 | – | – | – | LoadError: transformers 4.57.1 has no class 'RfDetrForObjectDetection' (model_type 'rf_detr') |

**Summary:** 4/5 models counted, 3 with an inspected computational graph, 0 failed checks.
