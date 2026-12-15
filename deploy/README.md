# RIS on the tailnet: private research and inference server

The Mac mini runs RIS as a private server for the devices on its Tailscale network (tailnet). Every authorized
device uses the same scientific library, blogs, figures, Netron graphs and books, and can call the local language
model through an OpenAI-compatible API. Nothing is published to the internet: Tailscale Serve is used, never
Funnel.

## What runs where

```
 other devices on the tailnet                       the Mac mini (everything listens on 127.0.0.1 only)
 ───────────────────────────                        ─────────────────────────────────────────────────────
 browser  https://<mac>.<tailnet>.ts.net/   ──Serve 443──▶  :8771  research gateway  ┐
 client   https://<mac>.<tailnet>.ts.net:8443 ─Serve 8443─▶ :8780  inference gateway ├ one process: com.ris.server
                                                           :8770  full app (this Mac)┘   (ris.online.serve)
 desktop app, browser on the Mac  ─────────────────────────▶ :8770
                                                           :8090  MLX-LM, Qwen3.5-4B   com.ris.llm
                                                           :54329 PostgreSQL + pgvector (started by the server)
```

| Listener | Who reaches it | What it offers |
|---|---|---|
| 8770 | This Mac only (desktop app, local browser) | Everything, including the Studio, admin pages and model loading for engineers |
| 8771 | Tailnet, through Serve on 443 | Search, All Papers, summaries, Blog V2/V3, permitted figures, maths, Netron and exported graphs, Architecture IR, Workspace, books the account may read, job progress |
| 8780 | Tailnet, through Serve on 8443 | `GET /health`, `GET /v1/models`, `POST /v1/chat/completions` (streaming or not) |

The three listeners share one process so that RIS's own Plan L analyses and API clients wait in **one queue** for
the model: one generation at a time, at most 8 waiting, clients served in turn, RIS's analyses always admitted.

## Security model

* **Two locks on every remote request.** Tailscale decides which devices may connect at all (use grants:
  [tailscale/policy-example.hujson](tailscale/policy-example.hujson)). RIS then requires its own sign-in (library)
  or API key (inference) and checks every paper, artifact, figure and book against the account's permissions.
* **The Studio stays on the Mac.** On the research gateway there is no Studio, no admin page and no model loading,
  and accounts have no engineer role. Plan A (Gemini) needs a separate explicit grant. Figures licensed for reading on this Mac only
  are never sent. This is decided by which listener a request arrives on, not by its address or headers.
* **Forged proxy headers lose privileges, never gain them.** Tailscale Serve connects from 127.0.0.1, so the local
  listener treats any request carrying `X-Forwarded-For`, `Forwarded`, `X-Real-IP` or `Tailscale-User-*` headers as
  remote, and no listener trusts proxy headers for the client address.
* **Readers get exported graphs only.** `/arch/models` serves ONNX graphs and Netron's SVG/PNG drawings; checkpoints
  (`.pth`, `.safetensors`, `.pt2`, TorchScript) are never served remotely.
* **The inference gateway cannot load anything.** Requests name a model by its short name from an allowlist
  (`RIS_GATEWAY_MODELS`, default `qwen3.5-4b`); the gateway sets the engine's model itself and forwards only
  validated fields (`messages`, `max_tokens`, `temperature`, `top_p`, `stop`, `seed`, `stream`). Text only, at
  most 64 messages and 120,000 characters, `max_tokens` at most 2048, prompt plus output within the context.
* **Keys are hashed; prompts are not kept.** Only a SHA-256 of each API key is stored. Per request, the gateway
  records the key, model, token counts and timings, never the prompt or the reply, so private prompts do not enter
  the shared scientific library, and a gateway reply is never treated as scientific evidence.
* **Not on the network at all:** PostgreSQL (54329), the model engine (8090) and the three RIS listeners. They bind
  127.0.0.1; only what Serve forwards is reachable from the tailnet.
* **Remote sessions:** the sign-in cookie on the research gateway is `Secure`, `HttpOnly`, `SameSite=Strict`; the
  gateway accepts only the Mac's tailnet name (and loopback) as Host.

## First-time setup

1. **Enable Serve and HTTPS certificates for the tailnet** (once, in the Tailscale admin console). The first
   `serve-on` prints a link of the form `https://login.tailscale.com/f/serve?node=…`; open it, approve, then run
   `serve-on` again.
2. Install and start the services (from the `research assistant` folder):
   ```
   deploy/ris-service.sh install      # copies the committed code to var/deploy, loads com.ris.server and com.ris.llm
   deploy/ris-service.sh health
   ```
3. Turn on Serve. This runs the access-control regression tests first and refuses if any fail:
   ```
   deploy/ris-service.sh serve-on
   ```
4. Restrict the tailnet with grants (see [tailscale/policy-example.hujson](tailscale/policy-example.hujson)). A new
   tailnet allows every device to reach every other one; replace that rule rather than adding to it.
5. Give each client its own inference key:
   ```
   ../.venv-grounding/bin/python -m ris.llm.gateway add-key laptop --owner avinash --save ~/laptop.ris-key
   ```
   Copy the file to the client (for example with Taildrop) and delete it from the Mac. Revoke with
   `python -m ris.llm.gateway revoke-key K-xxxxxxxx`; list with `list-keys`; daily use with `usage`.

## Using it from another device

**Library:** open `https://<mac>.<tailnet>.ts.net/` and sign in with your RIS account.

**Local model:** any OpenAI-compatible client, with base URL `https://<mac>.<tailnet>.ts.net:8443/v1`, the key as the
API key and model `qwen3.5-4b`:

```python
from openai import OpenAI
from pathlib import Path

client = OpenAI(base_url="https://<mac>.<tailnet>.ts.net:8443/v1",
                api_key=Path("~/laptop.ris-key").expanduser().read_text().strip())
reply = client.chat.completions.create(model="qwen3.5-4b", max_tokens=200,
                                       messages=[{"role": "user", "content": "Explain self-attention."}])
print(reply.choices[0].message.content)
```

`python deploy/llm_client_check.py https://<mac>.<tailnet>.ts.net:8443 ~/laptop.ris-key` measures models, one reply,
streaming and six concurrent requests from any device with Python and httpx.

## Operating

```
deploy/ris-service.sh status          # services, release, listeners (all 127.0.0.1), Serve
deploy/ris-service.sh health          # every listener, the model, PostgreSQL, and the tailnet URLs
deploy/ris-service.sh logs server     # or: logs llm   (var/logs/)
deploy/ris-service.sh restart server  # start | stop | restart  [server|llm|all]
```

Both services start at login and restart after a crash; a deliberate `stop` stays stopped. The desktop app uses the
running server on 8770 instead of starting its own.

**Updating:** commit, then `deploy/ris-service.sh release && deploy/ris-service.sh restart server`. The services
run a copy of the committed code (`var/deploy/releases/<commit>`), never the work tree.

## After a power cut

`deploy/power-recovery.sh status` shows each step that brings the server back by itself; `sudo
deploy/power-recovery.sh enable` turns on what is missing: start after a power failure (`pmset autorestart 1`), no
system sleep, and automatic login of this user (FileVault must be off), after which Tailscale, `com.ris.server` and
`com.ris.llm` start at login. Automatic login gives anyone with physical access this user's session; `sudo
deploy/power-recovery.sh disable` turns it off again.

## Rollback

| To undo | Run |
|---|---|
| The last code update | `deploy/ris-service.sh rollback` (previous release, server restarted) |
| Remote access | `deploy/ris-service.sh serve-off` (removes only the 443 and 8443 Serve entries) |
| The services | `deploy/ris-service.sh uninstall` (code, data and Tailscale stay; the desktop app starts its own backend again) |
| One API key | `python -m ris.llm.gateway revoke-key K-xxxxxxxx` |

The database change (migration 0007: `llm_api_keys`, `llm_usage`) is additive; older releases ignore those tables.

## Limits

* One generation at a time on the 4B model (about 55 tokens/s decode on the Mac mini M6). Larger models need more
  memory: see `python -m ris.llm.engine catalog`.
* Splash models are not served by the gateway until one has been downloaded (with approval) and qualified.
* Model management stays on the Mac. Remote Plan A requires both an engineer account on the host and membership in the JSON array in `var/online/remote-gemini.json`. Remove the entry to revoke it.
* Figures whose paper license allows reading on this Mac only appear on the Mac only.
* The research gateway needs HTTPS (its cookie is `Secure`): use the `https://…ts.net` address, not the plain port.

See [storage, recovery and local verification](OPERATIONS.md) for the Expansion layout and restore drill.
