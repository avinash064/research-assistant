# Netron source audit (P3.10, N01)

- Status: audit complete; integration mechanism selected (below). Probe: `python -m ris.qualify.netron_probe`.
- Date: 2026-12-13. Auditor: coding agent (no human sign-off needed for an audit; the mechanism is reversible).

## 1. Pin

| Item | Value |
|---|---|
| Repository | https://github.com/lutzroeder/netron (official) |
| Release | `v9.4.0`, commit `66395848d534d2488f1e1bc7ae27d46b37e38063`, committed 2026-12-11 |
| Clone | `$RIS_DATA_DIR/vendor/src/netron` (shallow, 37 MB, never committed to RIS) |
| License | MIT, Copyright (c) Lutz Roeder. RIS serves the files locally and does not redistribute them. |

The probe checks the commit, a clean working tree, the license and every claim in §3 at the line where it occurs.
An upgrade means changing the pin in `ris/qualify/netron_probe.py` and re-running the probe.

## 2. Structure

- **Browser application** in `source/`: `index.html` and the `index.js` module loader, `browser.js` (host: URL
  parameters, fetch, cookies, telemetry), `view.js` (UI, model factory registry, export), `grapher.js` with `dagre.js`
  (layout and SVG rendering) and `worker.js` (layout off the main thread). The tree runs as-is from static files with
  no build step.
- **Format parsers**: one module per format (`onnx.js`, `pytorch.js`, `safetensors.js`, `openvino.js`, `tf.js`, …),
  registered in `view.js` from line 7280. PyTorch pickles and TorchScript are read by a Python emulator written in
  JavaScript (`pytorch.Execution extends python.Execution`). Opening a `.pt` file therefore runs no native Python.
- **Graph representation**: each parser builds internal classes (`onnx.Model`, `onnx.Graph`, `onnx.Node`,
  `onnx.Value`, `onnx.TensorType`, `onnx.TensorShape`; `pytorch.Model`, `pytorch.Graph`, `pytorch.Node`). The view
  consumes `model.modules → graph.nodes → node.inputs/outputs/attributes`. **None of this is a public or stable
  API.** RIS does not call into it.
- **Python server** (`source/server.py`, the `netron` PyPI package): `http.server` with a path-traversal guard.
  It serves the UI and one model and injects `<meta name="file">`.
- **Electron desktop** (`app.js`, `desktop.mjs`): not used.

## 3. Verified behaviour that the integration relies on

| Claim | Where |
|---|---|
| Models open from a URL parameter (`?url=` or `#…`), with an optional `identifier` file-name hint. There is no postMessage, embedding or graph-manipulation API: the only `message` listener is the internal layout worker. | `browser.js:164`, `:166`; `worker.js:12` |
| Served from source the app is unpackaged (`version` 0.0.0), so Google Analytics never starts. | `index.html:8`, `browser.js:94` |
| Events (`model_open` with format and producer, `graph_view`, …) are dropped without a telemetry session. | `base.js:1461` |
| The build date is empty, so the 180-day "please update" lock never triggers. | `index.html:9`, `browser.js:27`, `:61` |
| Without a `consent` or `_ga` cookie, the page calls `https://ipinfo.io/json`, then shows a blocking cookie dialog. | `browser.js:73`, `:78`, `:89` |
| **The Python server rewrites `version` to the release number, which turns telemetry on.** | `server.py:93` |
| The page CSP allows only its own scripts and forbids frames inside it. | `index.html:7` |
| Formats: ONNX; TorchScript `.pt` and torch.export `.pt2`; safetensors; TensorFlow; OpenVINO; ExecuTorch `.pte`; and more. | `view.js:7280–7347` |
| Export to SVG or PNG exists only as a UI command (`view.export`), with no programmatic entry point. | `view.js:950` |

Other outbound URLs in the browser runtime are used only when the user opens a remote model or gist:
`raw.githubusercontent.com`, `media.githubusercontent.com`, `huggingface.co` and `api.github.com/gists`
(`browser.js:168–170`, `:446–450`, `:477`).

## 4. Integration mechanism (selected)

**Self-hosted static mount of the pinned `source/` tree inside RIS Studio**, on 127.0.0.1:

1. `/netron/` serves `$RIS_DATA_DIR/vendor/src/netron/source` read-only.
2. Every `/netron/` response carries `Content-Security-Policy: default-src 'self'; connect-src 'self';
   img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:; frame-ancestors 'self'`.
   The browser therefore blocks ipinfo, analytics, GitHub and Hugging Face fetches even if a future release changes
   the telemetry gating.
3. The `/netron/` page response sets a `consent` cookie, so neither the ipinfo lookup nor the blocking dialog runs.
4. Model artifacts are served same-origin from a whitelist, by opaque id:
   `/netron/index.html?url=/models/<artifact-id>/<file>&identifier=<file>`. Paths never come from clients.
5. RIS Studio embeds that page in an iframe and calls nothing inside Netron.

**Fallback viewer:** the RIS Architecture IR explorer (N05). It shows the module tree, operators, tensor shapes,
attributes and source references from RIS's own records, without Netron. For manual inspection, the Netron desktop
app can open the same files offline.

**Not selected:**
- `pip install netron` or `server.py`: it enables telemetry (§3) and runs a second server and port.
- netron.app: it would send models to an external site.
- Electron: there is no browser integration.
- Driving Netron internals for automated SVG export: there is no stable API. Book diagrams come from the IR (N07).

## 5. Risks

- Internal classes and the URL contract can change between releases. RIS depends only on `?url=`, `identifier` and
  static serving. The probe fails if any of these lines move or disappear.
- Model files are parsed by Netron's JavaScript in the browser. A malicious file can at worst affect that tab. The
  CSP stops data from leaving the machine.
