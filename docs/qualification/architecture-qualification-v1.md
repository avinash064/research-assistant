# Architecture qualification (N08)

Generated 2026-12-14T15:08:00.465972Z by `python -m ris.modelarch.qualify`.

A model counts only when an actual artifact was opened and inspected in the self-hosted Netron.

| Model | Plan | Counted | Graph inspected | Netron | Parity | Runtime shapes | Alignment | Reason for fallback |
|---|---|---|---|---|---|---|---|---|
| DETR (ResNet-50) | A+B | yes | yes | 5/5 | ✓ | 897/897 | proposed 4, unaligned 2 |  |
| Deformable DETR | A+B | yes | yes | 4/4 | ✓ | 1793/1793 | proposed 5, unaligned 3 |  |
| DINO (4-scale, ResNet-50) | A+B | yes | yes | 3/3 | ✓ (ONNX: same top-k selection) | 2360/2360 | proposed 4, unaligned 5 |  |
| RT-DETR (ResNet-50-vd) | A+B | yes | yes | 4/4 | ✓ | 1198/1198 | proposed 3, unaligned 6 |  |
| RF-DETR (base) | A+B | yes | yes | 4/5 (1 viewer gap) | ✓ (ONNX: same top-k selection) | 895/895 | proposed 3, unaligned 3 |  |

**Summary:** 5/5 models counted, 5 with an inspected computational graph, 0 failed checks.

## Notes

- **DINO (4-scale, ResNet-50), onnx:** plain parity fails (max difference 1.88) because the model keeps the top 900 proposals and the two runtimes order near-equal scores differently (899/900 same proposals, 891 in the same position, largest score gap where they differ 3.3e-06). Proposal scores before the selection match to 1.2e-05; with PyTorch's selection fed into the graph the outputs match to 7.0e-05 (tolerance 0.001). See `ris.modelarch.parity`.
- **RF-DETR (base), onnx:** plain parity fails (max difference 1.83) because the model keeps the top 300 proposals and the two runtimes order near-equal scores differently (300/300 same proposals, 298 in the same position, largest score gap where they differ 3.3e-06). Proposal scores before the selection match to 2.5e-05; with PyTorch's selection fed into the graph the outputs match to 4.9e-04 (tolerance 0.001). See `ris.modelarch.parity`.
- **RF-DETR (base), rf-detr-base.pt2:** the pinned Netron cannot parse it (Unknown operator type 'aten::promote_types'.); the file passed its own parity check, and the model's other graph files open.
