# Tailnet research and inference server: acceptance (TS09)

Measured on 15–16 December 2026 on the Mac mini (Apple M6, 32 GB, macOS 27.0), RIS releases `ab618ca` to `4e67b58`,
Tailscale 1.106.6, Qwen3.5-4B (MLX 4-bit) on MLX-LM. Tailnet address: `https://avinashs-mac-mini.tail2aff7c.ts.net`
(research, port 443) and `:8443` (inference). "From the tailnet" means through Tailscale Serve's HTTPS address; these
runs were made from the Mac itself. **No independent device has run them yet** (item 15 and the second half of
items 1–8 below).

Re-run: `deploy/ris-service.sh check`, `deploy/ris-service.sh health`, `deploy/remote_reader_check.py`,
`deploy/tailnet_browser_check.py`, `deploy/llm_client_check.py` (each file states its arguments).

| # | Check | Result | Evidence |
|---|---|---|---|
| 1 | A signed-in remote user browses the catalog | 243 papers (35 analysed) in 13 ms; signed out: 401 | remote_reader_check over HTTPS |
| 2 | Existing summaries and blogs load without inference | newest Blog V3 of 4 papers in 7–14 ms each; **0 new jobs** | remote_reader_check |
| 3 | Figures and architecture diagrams render | browser: 9 of 9 figures loaded on the Pythia blog; 21 of 21 shareable figures served; trained-model SVGs 21.9 MB and 19.9 MB | tailnet_browser_check, remote_reader_check |
| 4 | Exported graphs open in Netron | DETR ONNX rendered in the browser over HTTPS: **896 nodes** (the IR's count) in 1.7 s; 169 MB ONNX in 0.9 s | tailnet_browser_check |
| 5 | Book downloads follow account permissions | **not exercised over the tailnet**; the remote listener serves the same edition route, whose per-user grants are tested on the local app | tests/test_workspace_online.py |
| 6 | A remote Python client lists and calls the model | `/v1/models` → `qwen3.5-4b`; 82-token reply in 1.68 s | llm_client_check over HTTPS |
| 7 | Streaming | first token 0.053 s, 55 tokens/s decode | llm_client_check |
| 8 | Concurrent requests obey the limit | 6 requests from 2 keys: served one at a time, 0.75 s apart, 4.7 s in all; the two keys alternate | llm_client_check; tests prove peak concurrency 1 (3 with 3 slots) |
| 9 | Unauthenticated requests are denied | catalog, papers, `/arch`, `/v1/models`, chat: 401 | tests/test_tailnet_server.py, checks |
| 10 | No Studio for remote users, forged headers included | `/studio/`, `/studio/api/*`, `/api/admin/*`: 404 over HTTPS, also with `X-Forwarded-For: 127.0.0.1` and `Tailscale-User-Login`; on the local listener the same headers remove local rights | tests (4 header forms), remote_reader_check |
| 11 | PostgreSQL unreachable over the network | 54329, 8770, 8771, 8780, 8090 refused on the tailnet address (100.114.115.3) and the LAN address; all listeners bind 127.0.0.1 | `nc -z` from the Mac, `ris-service.sh status` |
| 12 | Private artifacts stay private | a paper only in another user's scope: 404 remotely; this-Mac-only figures: never served remotely (their ids are not even sent) | tests/test_tailnet_server.py, tests/test_online_memory.py |
| 13 | Local RIS still works | full suite 269 passed, 14 skipped; live browser tests on the deployed server pass; the desktop app uses the service on 8770 | pytest, test_workspace_online in-browser tests |
| 14 | Services recover after restart | `kill -9` of both services: back in 2 s (model ready in 1.3 s), PostgreSQL untouched; deliberate stop exits 0 and stays stopped; start brings both back | launchctl, health |
| 15 | Devices outside the tailnet cannot connect | Serve only, no Funnel (`tailscale funnel status`: none); every port refused on the LAN address. **Not yet tried from a device outside the tailnet** | — |

## Resources

| Measure | Value |
|---|---|
| Model engine memory (physical footprint, during the concurrent run) | 3.29 GB peak; 3.48 GB idle footprint reported by the Plan L qualification |
| RIS server process (three listeners) | about 86 MB resident |
| Reuse | remote reading of existing blogs: 0 analysis jobs, 0 inference calls |
| Telemetry | one `llm_usage` row per gateway request (tokens, queue, first token, total); no prompt or reply text |

## Problems found and fixed during acceptance

* Under launchd the Tailscale command in the app bundle opened the GUI instead of answering (it needs `TERM`), so the
  remote listener refused the Mac's own tailnet name (HTTP 400). Fixed in `3281c16`.
* A hard kill of the model service could have left a model process behind; launchd ends the whole process group, and
  the service now leaves a model started elsewhere alone instead of restarting in a loop (`dde09af`).
* A remote-only visibility check (added in parallel work) selected no columns, so every paper answered 404 on the
  research gateway. Fixed with a regression test in `4e67b58`.
* The Studio browser test treated any "HTTP 429" text on the overview (a recorded Gemini blocker) as a failed request;
  it now reads only the Studio's own request errors.

## Still to do

* Run `deploy/tailnet_browser_check.py` and `deploy/llm_client_check.py` from another device on the tailnet (the
  laptop or phone), and try the address from a device that is not on the tailnet.
* Check the tailnet's access policy (not readable from the Mac without an API key). If it is still the default
  allow-all rule, replace it with grants (example: `deploy/tailscale/policy-example.hujson`).
* Download a book from another device with an account that has, and one that has not, been granted it.
