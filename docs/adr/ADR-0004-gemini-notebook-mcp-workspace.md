# ADR-0004: Gemini Notebook (NotebookLM) remote MCP as the Plan A research workspace

- Status: Accepted (user-directed, 2026-12-13); connectivity verified 2026-12-13 (P0.14 PASSED, evidence EV-47396f629f29)
- Tasks: P0.14 (probe), P5.10 (adapter qualification), P8.02 (edition synchronisation, deferred)

## Context

The user asked to connect the remote Gemini Notebook MCP server (`https://notebook.googleapis.com/mcp`) and to use
it in Research Intelligence Studio. The master prompt lists "Official NotebookLM/Gemini Notebook integration" in
the vendor audit and places "Official NotebookLM synchronization where supported" in P8.

## Decision

1. **Two consumers, one endpoint.**
   - *Coding agent:* project-scoped `.mcp.json` registers `gemini-notebook-api` (HTTP transport) for Claude Code.
     It sets no static headers. A `headersHelper` runs `python -m ris.providers.gemini_notebook headers`, which
     mints a fresh ADC access token and adds `x-goog-user-project` on every connection. No token is written to
     disk or Git. ADC tokens expire after about an hour, so a pasted `--header "Authorization: Bearer …"` would
     go stale.
   - *RIS runtime:* `ris.providers.gemini_notebook.NotebookMCPClient` sits behind the MCP tool gateway and sends
     the exact request contract the user specified (JSON-RPC 2.0; headers `Authorization`, `x-goog-user-project`,
     `Content-Type: application/json`, `MCP-Protocol-Version: 2026-07-28`, `Mcp-Method`; `params._meta` with
     `io.modelcontextprotocol/protocolVersion`).
2. **The workspace is downstream of the evidence store and is never authoritative.** Notebooks hold copies of
   published or approved material. Notebook answers are untrusted, `INFERRED` content and never become evidence
   without RIS citation verification.
3. **Approval gate.** Any tool that can create, upload, modify, share or delete raises `ApprovalRequired`
   unless the call carries explicit human approval. The `readOnlyHint` annotation decides; tool-name verbs are
   the fallback. Read-only tools may be used freely.
4. **Profile:** Plan A only. Plan C does not depend on it.
5. **Phase placement:** the client and probe move forward to P0/P5 at the user's request. Synchronising book
   editions into notebooks stays in P8.02, behind the V1 gates, as the master prompt requires.

## Prerequisites (user actions)

1. Install the Google Cloud CLI (the user chose to do this).
2. `gcloud auth login`, then choose a PROJECT_ID (`gcloud projects list --limit=10`).
3. `gcloud services enable notebook.googleapis.com --project="$PROJECT_ID"`.
4. `gcloud auth application-default login --scopes="https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/notebook"`
   with a **personal** Google account (Workspace accounts are not yet supported) that has opened
   https://notebook.google.com at least once.
5. `echo RIS_NOTEBOOK_PROJECT=$PROJECT_ID > config/local/notebook.env` (gitignored).
6. Verify: `python -m ris.qualify.notebook_probe`. Then restart Claude Code in this folder and approve the
   project MCP server.

Progress (2026-12-13): steps 1–3 and 5 done (gcloud 595.0.0; project `primal-asset-452406-q7`; API enabled).
Step 4 failed: Google refused the default gcloud ADC client the notebook scope with "This app tried to access some
sensitive info in your Google Account. To keep your account safe, Google blocked this access." The Notebook docs
do not cover this. Google's ADC troubleshooting guide says the default client does not support scopes outside
Google Cloud and recommends an own OAuth client, which the Notebook auth page also documents:

4a. In the project's Google Auth Platform: Branding (app name, support email), Audience = External with publishing
    status Testing and the personal account added as a test user, Data Access = add
    `https://www.googleapis.com/auth/notebook`.
4b. Clients → Create client → Desktop app → download JSON to `config/local/notebook-oauth-client.json`
    (gitignored; `client_secret*.json` is also ignored).
4c. `gcloud auth application-default login --client-id-file=config/local/notebook-oauth-client.json
    --scopes="https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/notebook"`, then
    `gcloud auth application-default set-quota-project $PROJECT_ID` (with `--client-id-file` gcloud does not write
    a quota project; RIS also sends `x-goog-user-project`).

Caveat: Google issues refresh tokens that expire after 7 days to External apps in Testing status, so step 4c must
be repeated weekly unless the app is published (verification may then be required for the scope).

Result (2026-12-13): steps 4a–4c succeeded. Tokeninfo shows `cloud-platform` and `notebook`. `set-quota-project`
failed because `cloudresourcemanager.googleapis.com` is disabled. That is harmless, since every request carries
`x-goog-user-project`. `tools/list` returned 9 tools, one more than the docs list (`read_source_content`). Read:
get_notebook, get_source, list_notebooks, list_sources, read_source_content. Write (approval-gated):
create_notebook, create_source, update_notebook, upload_source. The weekly re-login is tracked as a known issue.

## Consequences

- Without the prerequisites the probe exits 3 (`gcloud_missing`, `no_project`, `adc_missing`, `scope_missing`,
  `api_not_enabled`), the task stays BLOCKED, and nothing else in Plan C is affected.
- The `headersHelper` command contains this machine's absolute venv path. On another machine, regenerate
  `.mcp.json`.

## Alternative considered: NotebookLM Enterprise API ("Gemini Notebook for business")

Read on 2026-12-13 (docs.cloud.google.com/gemini/enterprise/notebooklm-enterprise/docs/api-notebooks). It is a
separate Preview REST API (`https://ENDPOINT_LOCATION-discoveryengine.googleapis.com/v1alpha/projects/PROJECT_NUMBER/
locations/LOCATION/notebooks...`). It covers notebook CRUD, sharing, sources (`sources:batchCreate`,
`sources:uploadFile`) and audio overviews. It requires a paid or trial Gemini Notebook for business licence and a
Cloud Identity or Workspace identity, and it documents no query or chat method. Not adopted: the user's account is
personal and RIS needs no notebook management beyond the MCP tools. Revisit if the user obtains a business licence.
