# Approval: run official DINO and RF-DETR code in a qualified sandbox

- **Date:** 2026-12-14
- **Approver:** avinash064 (project owner), in the Claude Code session that built N01–N08
- **Question asked:** "Do you approve running the official IDEA-Research/DINO and Roboflow `rfdetr` code in a sandbox to get their graphs?"
- **Answer:** "yes"

## Scope of the approval

| Item | Bound |
|---|---|
| Code | `IDEA-Research/DINO` at `d84a491d41898b3befd8294d1cf2614661fc0953`; `roboflow/rf-detr` at `32096a7e2bc5eee798fddb4043e8f8177c036403` (the commits recorded by N02 discovery) |
| Where it runs | Only inside the qualified macOS Seatbelt sandbox (`ris.modelarch.sandbox`, task P3.18): no network, no reads of the home folder or `.env`, writes only to the job's run folder, no process exec except the interpreter, no mach services |
| What it may do | Build the model, load the authors' published weights, export ONNX / torch.export / TorchScript graphs and check output parity |
| Packages | The 13 extra wheels the code needs go to `$RIS_DATA_DIR/sandbox/site` (not the shared venv); the shared venv is unchanged (verified by `uv pip freeze` diff) |
| Not covered | Training, evaluation on datasets, network access from inside the sandbox, installing anything into the shared venv, running other repositories |

Weights are downloaded by RIS's own code outside the sandbox from the links in each official README, and checked
(RF-DETR: the MD5 published in the package's weight table; DINO: strict state-dict load into the official model).
