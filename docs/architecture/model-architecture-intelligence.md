# Model architecture intelligence (Netron extension, N01–N08)

- Status: implemented for the five development-set papers; three decisions are open (§5).
- Ledger: P3.10–P3.17 (optional extension track; the P3 gate is unchanged).
- Code: `src/ris/modelarch/`. Runtime data: `$RIS_DATA_DIR/models/` (never committed).

## 1. Pipeline

| Step | Command | Output |
|---|---|---|
| N01 Netron audit | `python -m ris.qualify.netron_probe` | 15 integration claims re-checked in the pinned clone ([audit](netron-audit.md)) |
| N02 Discovery | `python -m ris.modelarch.discovery` | `docs/qualification/model-artifacts-v1.json` |
| N03 Export | `python -m ris.modelarch.export [model]` | artifacts, manifests, registry |
| N05 IR | built by the export; `python -m ris.modelarch.ir <model>` rebuilds it | `models/ir/<model>.json` |
| N06 Alignment | `python -m ris.modelarch.align` | equations, alignments, Plan C concepts |
| N04 Rendering | `python -m ris.modelarch.netron_render` (studio running) | render report and screenshots |
| N07 Book | `python -m ris.modelarch.book --render` | `books/architectures/` (HTML, EPUB) |
| N08 Qualification | `python -m ris.modelarch.qualify` | [qualification report](../qualification/architecture-qualification-v1.md) |

In RIS Studio, **Architectures** shows each model in four tabs: the self-hosted Netron, the paper alignment, the IR
explorer (which is also the fallback viewer) and the artifact checks. The generated book is served at `/arch-book/`.

## 2. Plans

- **Plan A:** an official or author-published artifact opened in Netron. For every model here these are weights only:
  the official DETR checkpoint, and author-organisation safetensors for the others.
- **Plan B:** a graph exported by RIS from the installed transformers implementation with the pinned weights.
  The graph must pass the ONNX checker, match PyTorch outputs within 1e-3 (observed: at most 2.3e-5), and show every
  tensor shape verified at runtime.
- **Plan C:** the architecture as the paper states it, with page and LaTeX locators. Its provenance is `conceptual`.

## 3. Results (2026-12-13)

| Model | Plan | Notes |
|---|---|---|
| DETR | A + B | Official checkpoint verified by its torch.hub sha256 prefix. ONNX, pt2 and TorchScript exports. 896 operators; 41.6 M initialisers. |
| Deformable DETR | A + B | 1,755 operators; 48 GridSample, which is 12 deformable-attention modules × 4 levels. Two-stage and box refinement are disabled in this checkpoint. |
| RT-DETR | A + B | 1,184 operators; 8,400 encoder tokens (80² + 40² + 20²). |
| RF-DETR | A | Weights only. The config needs transformers 5.8; the shared venv has 4.57.1. |
| DINO | C | No library implementation and no downloadable official artifact. |

## 4. Safety

- The browser loads Netron with `connect-src 'self'`, so no telemetry, ipinfo, GitHub or Hugging Face requests leave
  the machine.
- Models are served by opaque id, and only from the registry.
- Checkpoints load with `weights_only=True`. The only extra class allowed is `argparse.Namespace`; a malicious pickle
  is refused, which is tested.
- No paper-repository code and no `trust_remote_code` run.
- Exported artifacts carry package-relative source paths, never local user paths.
- Paper-to-graph links are `proposed` until a named reviewer accepts them.

## 5. Decisions needed

1. **DINO graph:** either approve running the official IDEA-Research/DINO code in a qualified sandbox (it uses custom
   CUDA ops), or download an official checkpoint from the authors' Google Drive or Baidu folder by hand (Plan A).
2. **RF-DETR graph:** either allow transformers ≥ 5.8 in the shared venv (a risk to the Grounding DINO work), or
   approve running the official `rfdetr` package in a sandbox.
3. **Review:** confirm or reject the 12 proposed paper-to-graph links (Studio → Architectures → Paper alignment),
   with a named reviewer.
4. **PDF edition of the book:** install TinyTeX (`quarto install tinytex`).
