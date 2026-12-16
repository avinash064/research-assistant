<!-- GENERATED from .agent/ledger/tasks.sqlite by `ris-mem project`. Do not edit by hand. -->

# Failures and failed approaches

Do not repeat an approach listed here without addressing its recorded root cause.

## F-c6f7c7a1 [resolved] ris-mem evidence run swallowed --kind into the command (argparse REMAINDER)

- Task: P0.01; categories: workflow_consistency
- Reproduce: ris-mem evidence run P0.01 --kind test -- python -m pytest
- Expected: --kind parsed as option; command after --
- Actual: argparse: --kind required (captured by REMAINDER positional)
- Root-cause hypothesis: REMAINDER positional after task consumes all following tokens
- Fallback: split argv on literal -- before argparse
- Regression test: tests/test_memory_cli.py::test_evidence_run_splits_command_after_double_dash

## F-cea101c6 [resolved] Gemini Notebook MCP probe cannot run: gcloud not installed

- Task: P0.14; categories: dependency, provider
- Reproduce: python -m ris.qualify.notebook_probe
- Expected: tools/list returns tool catalogue
- Actual: gcloud_missing (exit 3)
- Root-cause hypothesis: prerequisite not installed; user chose to install gcloud themselves
- Fallback: Plan C continues without Notebook; adapter + config ready
- Regression test: tests/test_gemini_notebook.py
- Attempted: brew install --cask gcloud-cli (595.0.0); gcloud auth login OK; project primal-asset-452406-q7 chosen; notebook.googleapis.com enabled

## F-8bb3e578 [resolved] RF-DETR id resolution ambiguous under prefix rule

- Task: P0.09; categories: data_quality
- Reproduce: python -m ris.qualify.corpus
- Expected: one RF-DETR method paper resolved
- Actual: 3 titles start with RF-DETR (2511.09554 method paper; 2509.02599 and 2504.13099 application papers); entry excluded
- Root-cause hypothesis: prefix 'RF-DETR' also matches application papers
- Fallback: match the full method-defining title; still verified live, still refuses ambiguity
- Regression test: corpus probe exit 0 with exactly one RF-DETR match

## F-cbf39cf7 [resolved] Idempotency re-run reported vacuous coverage 0/0 as success

- Task: P1.04; categories: data_quality, workflow_consistency
- Reproduce: ris discover hf --kind weekly --period 2026-W49 --rerun
- Expected: re-run observes 398 snapshot ids, coverage 398/398
- Actual: coverage 0/0, exit 0
- Root-cause hypothesis: listing_snapshots PK (source,period,page,sha256) + INSERT OR IGNORE kept first job's row; query filtered by new job_id
- Fallback: PK (job_id,page) per observation; empty snapshot fails coverage
- Regression test: tests/test_discovery_ingest.py::test_rerun_records_its_own_snapshot_observations

## F-e8b486cc [resolved] NVIDIA probe would false-pass: /v1/models is public and accepts bogus keys

- Task: P0.08; categories: provider, workflow_consistency
- Reproduce: curl -H 'Authorization: Bearer <REDACTED>' https://integrate.api.nvidia.com/v1/models
- Expected: 401/403 for an invalid key
- Actual: HTTP 200 with no key and with a bogus key
- Root-cause hypothesis: catalog listing is unauthenticated
- Fallback: listing-only result is INCONCLUSIVE (exit 4); validation requires opt-in 1-token completion (--allow-min-spend, needs approval)
- Regression test: provider_probe nvidia exits 4 without --allow-min-spend

## F-54dd89a9 [resolved] Google blocks notebook scope for gcloud default ADC client

- Task: P0.14; categories: provider
- Reproduce: gcloud auth application-default login --scopes=https://www.googleapis.com/auth/cloud-platform,https://www.googleapis.com/auth/notebook (personal account)
- Expected: consent screen granting cloud-platform + notebook scopes; ADC file written
- Actual: browser page: Google blocked access; ADC file not written; gcloud waited on localhost:8085 until stopped
- Root-cause hypothesis: Default gcloud ADC OAuth client is not permitted non-Cloud scopes (Google ADC troubleshooting: use own client via --client-id-file)
- Fallback: Own Desktop OAuth client in project (External/Testing, user as test user, notebook scope in Data Access) + --client-id-file; refresh tokens expire after 7 days in Testing
- Attempted: Own Desktop OAuth client (External/Testing, user as test user, notebook scope) + gcloud auth application-default login --client-id-file=config/local/notebook-oauth-client.json; tokeninfo shows cloud-platform+notebook; probe exit 0

```text
This app tried to access some sensitive info in your Google Account. To keep your account safe, Google blocked this access.
```

## F-5d4b188d [resolved] DETR figure 5 is JPEG

- Task: P6.11; categories: dependency
- Reproduce: python -m ris.modelarch.book --illustrated reference-01 --render
- Actual: ValueError fig-paper-2005-12872-5
- Root-cause hypothesis: PNG-only display assumption
- Fallback: Keep original JPEG bytes and extension

## F-78c2c695 [resolved] EPUB media renamed by Pandoc

- Task: P6.11; categories: dependency
- Reproduce: python -m ris.modelarch.book --illustrated reference-02 --render
- Actual: EPUB/media/file53.png, filename assertion failed
- Root-cause hypothesis: EPUB names generated by packager
- Fallback: Check content hashes and anchor targets

## F-711e2e60 [resolved] XeTeX driver breaks on spaces in checkout path

- Task: P6.11; categories: dependency
- Reproduce: python -m ris.living.pdf var/editions/reference-03
- Actual: sh: .../Research: No such file or directory
- Root-cause hypothesis: unquoted driver path
- Fallback: Explicit vector driver after three -no-pdf passes
- Attempted: Explicit xelatex -no-pdf and xdvipdfmx produced 68 pages. EV-2d4b5625200e

## F-342ce3c5 [resolved] Long source equations clipped in print

- Task: P6.12; categories: dependency
- Reproduce: Inspect _build/tex-source/index.log
- Actual: Overfull hbox 1067pt and missing U+2205
- Root-cause hypothesis: Unbroken verbatim LaTeX lines and missing glyphs
- Fallback: Wrap source and path cells and map mathematical glyphs to TeX
- Attempted: Version 1.4 wraps source lines, bounds vector diagrams, and handles escaped spaces. XeTeX log has no missing glyphs, oversize floats or overfull boxes.

## F-41f37fc2 [resolved] Gemini structured excerpt first call exceeded 35s

- Task: P5.02L; categories: provider
- Reproduce: RIS_CONFIRMED_FREE=gemini python -m ris.living.reasoning
- Actual: ProviderError, local passage returned
- Root-cause hypothesis: First-token latency or transport timeout
- Fallback: Bounded retry with previously used model and 100s timeout, preserve budget reservation
- Attempted: Constrained evidence ID and sentence index passed DINO public excerpt probe EV-ee5d876c3a92. Free-form reasoning remains unqualified.

## F-59c3f562 [resolved] Rejected mismatched related-paper identifiers

- Task: P0.16; categories: dependency
- Reproduce: python -m ris.living.corpus
- Actual: 2103.14734 unrelated, two expected phrases incorrect
- Root-cause hypothesis: Short title cues did not match verified metadata
- Fallback: Use verified YOLOS and ConvNeXt titles, check Efficient DETR separately. Refuse unmatched titles.
- Attempted: Title and PDF content hashes checked for all 25 supplemental papers. Five development and eight held-out entries preserved.

## F-79a9f5ae [resolved] Quarto rewrites absolute Netron links and defaults to remote math

- Task: P6.12; categories: dependency
- Reproduce: Open the generated model chapter through workspace server
- Actual: href ./netron resolves below edition, external MathJax blocked by local content policy
- Root-cause hypothesis: Quarto normalizes root URLs
- Fallback: Rewrite edition links to loopback console and use native MathML
- Attempted: Workspace rewrites links to 127.0.0.1:8786. Browser received 14 MathML elements on the foundations page.

## F-965cf338 [resolved] Author caption lost its hyphens in reference-04 (RF-DETR Fig. 7)

- Task: P6.11; categories: data_quality
- Reproduce: Render page 66 of var/editions/reference-04/_build/pdf/book.pdf
- Expected: Figure 7 caption verbatim: 'dataset-specific', 'COCO-optimized'
- Actual: Printed 'datasetspecific' and 'COCOoptimized'; record caption held U+FFFE markers from the PDF text layer
- Root-cause hypothesis: Docling missed this caption, so it came from pypdfium2's text layer, which marks line-end hyphens with U+FFFE without saying whether the author wrote them; XeTeX dropped the marker
- Fallback: Resolve each marker from the author's LaTeX caption, else the paper's own spelling, else keep the hyphen and report it (ris.figures.engine.resolve_hyphens); build a new edition reference-05; reference-04 preserved
- Regression test: tests/test_figures.py::test_line_break_hyphens_follow_the_authors_spelling
- Attempted: Editorial inspection of all 44 captions in the reference-04 PDF: 42 verbatim, this one altered

## F-edc95cfe [resolved] Plan B vector-region PDFs got a new hash on every run

- Task: P2.13; categories: workflow_consistency
- Reproduce: Run python -m ris.figures.engine twice; compare extracted_artifacts
- Expected: Same region, same bytes, same SHA-256
- Actual: All 44 pdf_vector_region hashes changed between runs
- Root-cause hypothesis: PDFium writes /CreationDate (local time) and a random trailer /ID on save
- Fallback: Blank both with same-length bytes (ris.figures.pdf.deterministic_pdf); two consecutive runs now give 0 differing records
- Regression test: tests/test_figures.py::test_vector_crop_and_render_keep_the_region

## F-b4d23cd9 [resolved] Registered report evidence overwritten by a later run of the same generator

- Task: P6.11; categories: workflow_consistency
- Reproduce: ris-mem evidence file ... book-figures-reference-07.md; then python -m ris.figures.bookcheck reference-07
- Expected: Registered evidence file unchanged
- Actual: ris-mem verify: EV-257e930af25e hash mismatch (timestamp line rewritten)
- Root-cause hypothesis: Generated reports carry a timestamp and are rewritten by every run
- Fallback: Register file evidence only after the last run; re-registered the current file (supersedes EV-257e930af25e)

## F-712702ff [resolved] Committed 4c13049 with 4 failing tests

- Task: P4.13; categories: workflow_consistency
- Reproduce: pytest -q at 4c13049: tests/test_scimem.py fixture asserted a single migration after 0002 was added
- Expected: Commit only when pytest exits 0
- Actual: The command chain tested the exit status of tail, not pytest
- Root-cause hypothesis: Pipe to tail masks pytest's exit code
- Fallback: Run pytest to a log and test its own exit code before git commit; fixed the test

## F-4354647d [resolved] P7.20 acceptance re-run fails 5b: fixed follow-up query already exhausted

- Task: P7.20; categories: workflow_consistency
- Reproduce: ris.online.acceptance 'graph neural networks for molecular property prediction' 'equivariant message passing for molecules' (EV-85dfe9005fe3)
- Expected: C discovers papers new to shared memory
- Actual: new_papers_discovered 0: the earlier PENDING run of the same command already stored every result of the fixed follow-up query
- Root-cause hypothesis: a fixed second query bypasses the 7632876 fix (follow up on the freshly analysed paper); novelty is spent after one run by construction
- Regression test: acceptance default follows up on the analysed paper's title; a fixed related query should only be passed for a topic never searched before
- Attempted: re-run on a topic absent from shared memory (perovskite solar cells: 0 papers, never searched) without a fixed follow-up query: EV-28f04430ae5c 7/7

## F-a9b1701f [resolved] Book figures blocked behind the shared login: sandboxed pages withhold the SameSite=Strict cookie

- Task: P7.24; categories: architecture, security
- Reproduce: live browser probe EV-e2e400f01c40: /workspace/edition/J-56dae172ef344a83/source/_book/detr-r50.html
- Expected: 14 figures load for a signed-in user
- Actual: images 404 in the browser; the same URLs return 200 with the cookie via curl
- Root-cause hypothesis: CSP sandbox without allow-same-origin gives the page an opaque origin, so figure requests are cross-site and the Strict cookie is not sent; the old key server served editions without authentication, so it never met this
- Regression test: tests/test_workspace_online.py checks the edition CSP; the live probe checks figure loading
- Attempted: sandbox allow-same-origin (no allow-scripts, no allow-forms, default-src 'none', frame-ancestors 'none'); live probe EV-7ac4328fdf18 passes with all 14 figures

## F-b6fbb9b5 [resolved] Acceptance harness crashes (StopIteration) when its default topic has no unanalysed papers left

- Task: P7.18; categories: workflow_consistency
- Reproduce: python -m ris.online.acceptance (EV for P7.18 at 74fb0b3, exit 1)
- Expected: seven checks run
- Actual: StopIteration at second = next(...): every arXiv result of the default topic was analysed by earlier runs
- Root-cause hypothesis: each run consumes unanalysed papers; a fixed default topic is exhausted after a few runs (same class as F-4354647d)
- Regression test: the harness now refuses an exhausted topic instead of crashing
- Attempted: harness exits with 'topic exhausted' guidance instead of crashing; re-run on an unseen topic EV-e0536261be4d 7/7

## F-9e90d2a4 [resolved] Book PDFs print the papers' equations as LaTeX source; HTML leaves DETR's equations as TeX

- Task: P6.15; categories: architecture, publication
- Reproduce: python -m ris.living.mathcheck J-56dae172ef344a83
- Expected: the papers' equations typeset as mathematics
- Actual: all 13 PDF editions: 189-230 LaTeX fragments in the printed text; HTML: DETR's equations with {\rm ...} left as TeX by pandoc's MathML; macro equations printed as code
- Root-cause hypothesis: living/pdf.py turned every third-party $$ equation into a code block on purpose (unvetted TeX); book.py left macros with arguments unexpanded, stripped the comma of '\,' (dangling backslash) and kept comment-emptied lines; \cal has no effect under unicode-math; split cannot be measured in a box
- Regression test: tests/test_modelarch_book.py (vetting, expansion, trim, font switches); ris.living.mathcheck on a built edition
- Attempted: vetted commands + trial XeLaTeX run in the book's class; macro expansion with arguments; old font switches to maths commands; trim keeps control symbols; split as aligned. J-f05238c279324e47: PDF 16/16 typeset, 0 stray LaTeX; HTML 16 MathML, 0 source

## F-21137519 [open] A terminally failed analysis job blocks its paper forever (same idempotency key returns the failed job)

- Task: P7.17; categories: workflow_consistency
- Reproduce: re-analyse arxiv:2310.02743v2 with a new pipeline: sections UniqueViolation (old parser's rows), job FAILED; every later request returns that job
- Expected: a later request retries the analysis
- Actual: submit() returns the existing FAILED job for the key
- Root-cause hypothesis: the job key omits attempts; terminal jobs keep their key; sections.store deleted only the current parser's rows
- Regression test: tests for retry after failure and for re-parsing a stored revision
- Attempted: numbered retry key after a terminal failure (still single-flight); sections.store replaces a revision's sections whatever parser wrote them

## F-fbd85595 [open] Plan A units truncated: thinking tokens used the whole output allowance; model under high demand

- Task: P5.21; categories: provider
- Reproduce: Plan A on arxiv:2207.07039: overview 1785/1800 and method 2185/2200 output tokens, finish MAX_TOKENS, 110 s and 316 s; then HTTP 503 'high demand'
- Expected: complete JSON explanations within the budget
- Actual: empty, truncated units cached; slow calls from retries
- Root-cause hypothesis: Gemini counts thinking tokens as output; no thinking budget was set; provider overload
- Regression test: unit test: a truncated unit is not kept
- Attempted: thinkingConfig budget 1024 plus the answer allowance; non-STOP units raise UnitFailed and are never cached; truncated units invalidated; job cancelled

## F-1eafd4d1 [open] Gemini free tier: 20 generation requests per day per model exhausted (HTTP 429)

- Task: P5.21; categories: provider
- Reproduce: blog acceptance 16:05-16:32 UTC: 4 Plan A units succeeded on gemini-3.8-flash, then every call 429; quotaId GenerateRequestsPerDayPerProjectPerModel-FreeTier, value 20, retry after 55617 s
- Expected: Plan A for three papers and the E01-E06 evaluation
- Actual: 18 of 24 Plan A units and the evaluation could not run today on this model
- Root-cause hypothesis: the key is on the free tier (owner decision D2: Vertex/billing or the free key); earlier probes and the truncated attempt used today's requests
- Fallback: Plan C (no model) is complete for all three papers
- Attempted: units cached individually so only failed ones are retried; Plan A moved to gemini-3.7-flash (its own free quota) for the three current revisions; the v1 Plan A pass dropped

## F-6c169c99 [open] Incomplete Plan A artifacts published; revision rule counted source-less sections as regenerated

- Task: P5.19; categories: workflow_consistency
- Reproduce: blog acceptance 16:32 UTC: Plan A blogs stored with 0 explained sections (all units 429) and labelled Plan A; revision v1->v2 reported 19/19 blocks regenerated
- Expected: no Plan A artifact without its explanation; sections without section sources unchanged when identical
- Actual: 16 misleading Plan A artifacts; 0 unchanged blocks
- Regression test: tests in tests/test_blog_v3.py
- Attempted: Plan A artifacts only when every unit succeeded (pipeline @2); content equality for source-less blocks; 16 artifacts invalidated

## F-7ef99e94 [resolved] Free Gemini chapter probe returned HTTP 429

- Task: P7.35; categories: provider
- Reproduce: Public DETR v3 excerpts via GeminiText, retries=0, configured RIS_PLAN_A_MODEL
- Actual: HTTP 429, no generation verified
- Root-cause hypothesis: Free quota or rate limit reached
- Fallback: Stop provider calls for this build, show cached or extractive coverage and explicit retry. No paid provider.
- Regression test: test_deep_book_quota_and_cache
- Attempted: After day rollover one public DETR excerpt probe returned 5 grounded points, 1202 input tokens and 579 output tokens. No paid fallback.

## F-56ee9ea2 [resolved] Plan L: one invalid-JSON unit left a paper without its explanation, and its finished job blocked retries

- Task: P5.24; categories: workflow_consistency
- Reproduce: plan-l qualify 19:41 UTC: arxiv:2207.07039 overview INVALID_JSON after 269 tokens; job SUCCEEDED without Plan L artifacts; re-request returned that job
- Expected: a retry, then a complete explanation
- Actual: explanation missing for the vision paper; JSON validity 17/18
- Attempted: free local providers retry invalid JSON once (json_retry recorded); a finished job whose artifact is missing starts a numbered fresh attempt; units already done are reused; rerun 5/5 checks

## F-5953faa6 [resolved] Tailnet Serve requires administrator activation

- Task: P7.41; categories: network
- Reproduce: deploy/ris-service.sh serve-on
- Actual: Serve is disabled on the personal tailnet. No HTTPS listener is available.
- Root-cause hypothesis: Account administrator must enable Serve before HTTPS can be configured.
- Fallback: Use authenticated loopback, keep Funnel off, repeat remote browser and inference probes once enabled.
- Regression test: deploy/ris-service.sh health and docs/qualification/tailnet-server-acceptance.md
- Attempted: 16 December: existing Tailscale Serve configuration maps HTTPS 443 and 8443 to loopback 8771 and 8780. Both passed health from the host Mac. Independent client acceptance remains separate.

