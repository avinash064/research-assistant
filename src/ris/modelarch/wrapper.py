"""Export wrapper (imports torch; only imported when a model is built)."""
from __future__ import annotations

import torch


class RISExportWrapper(torch.nn.Module):
    """Calls a detector with pixel values only and returns (logits, pred_boxes) as a tuple."""

    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, pixel_values):
        out = self.model(pixel_values=pixel_values)
        return out.logits, out.pred_boxes
