# V2 scholarly API audit (P1.15, P1.16)

Read from each provider's official pages on 14 December 2026. Numbers are quoted from those pages; "unverified"
means the page could not be read or did not state it. Re-audit before changing limits or terms.

| Provider | Endpoint | Auth | Limits (as stated) | Terms that matter for RIS | V2 decision |
|---|---|---|---|---|---|
| arXiv | `export.arxiv.org/api/query` (`search_query` with `ti:`, `au:`, `abs:`, `cat:`; `submittedDate:[…]`; `start`, `max_results` ≤ 2000 per call; `sortBy`) | none | "no more than one request every three seconds", one connection at a time, across all machines | Descriptive metadata **including abstracts** is CC0. "The redistribution of e-prints requires permission from the copyright holder"; storing or serving e-prints from your servers needs that permission or a permissive submitted license. "Please cache your results." Do not imply arXiv endorsement. | **Integrate** (milestone 1). Throttle to one request per 3 s per host. Keep e-print bytes only when the paper's license permits; otherwise parse transiently and keep derived evidence plus the source hash. |
| OpenAlex | `api.openalex.org/works` (`search`, `title_and_abstract.search`, `filter=`, `per-page` ≤ 100, `cursor=*`) | optional free key (needed for cursor paging past page 1) | keyless: 10 requests/s and **$0.10/day** per IP; search costs $1 per 1,000 calls (about 100 searches a day keyless); key: 30/s, $1/day | Data is CC0, no non-commercial carve-out. One app, one key. Back off on 429. | **Integrate** keyless, with a daily call budget. A free key needs an email address: **owner decision**. |
| Semantic Scholar | `api.semanticscholar.org` (endpoint docs on a separate page, not read) | optional key (1 request/s with a key) | public: shared pool, throttled under load | API License Agreement (17 May 2023): attribute "Semantic Scholar"; do not repackage, sell or redistribute the API; data under per-dataset licences (CC BY-NC or ODC-BY); third-party content may carry its own terms. | **Integrate** keyless for search and identifiers, with attribution. Do not redistribute S2 records in bulk. |
| Crossref | `api.crossref.org/works` (`query.bibliographic`, `filter=from-pub-date:…,until-pub-date:…`, `rows` ≤ 1000, `cursor=*`) | none (Plus tier uses a paid key) | public: 1 request/s for queries, concurrency 1; polite (with `mailto`): 3/s | Metadata is almost all free to use; some abstracts may be publishers' copyright. Identify the client in the User-Agent. | **Integrate** in the public tier. The polite tier needs an email address: **owner decision**. Do not store Crossref abstracts in global memory. |
| Hugging Face Papers | `huggingface.co/api/papers/...` (documented only in the OpenAPI spec) | not stated | HF-wide rate limits (page not read) | not stated on the pages read | **Integrate** read-only (already used for discovery since P0.06); re-check the rate-limit page before raising volume. |
| OpenReview | API 2 (v1 being phased out) | **account required** (username and password) | not stated | not stated | **Defer**: needs the owner's account; owner decision. |
| PubMed (NCBI E-utilities) | — | unverified | unverified | unverified | **Defer**: the guideline page returned a CAPTCHA, so its terms are unverified. |
| GitHub | `api.github.com/search/repositories` (`q` ≤ 256 chars, `per_page` ≤ 100, at most 1,000 results) | optional for repository search; required for code search | unauthenticated: 10 search requests/min, 60 requests/h; token: 30/min (code search 10/min), 5,000/h | honour `retry-after` and `x-ratelimit-reset`; secondary limits change without notice | **Defer** to P1.16. Using the owner's personal token for a shared server is an owner decision. |
| Hugging Face Models | Hub API (OpenAPI spec) | optional token | HF-wide limits | model licences vary per repository | **Integrate later** with P1.16; licences are recorded per model as in N02. |

## Retention policy for e-prints in shared memory

1. **Metadata and abstracts** from arXiv and OpenAlex are CC0 and may go to global memory. Abstracts from
   Crossref or Semantic Scholar stay in the requesting scope, because their terms vary.
2. **PDF and LaTeX bytes** are kept in the content-addressed store only when the paper's license permits it:
   CC BY, CC BY-SA or CC0. Otherwise the paper is parsed transiently. RIS keeps its own derived representation
   (section map, locators, short quoted spans, equations as written) plus the source SHA-256, and fetches the source
   again when it is needed.
3. **Original figures** are shown to other users only under a permitting license. Otherwise the figure record keeps
   the caption, page and a link to the source page.
4. The frozen detector corpus, kept locally for single-user qualification since P0.09, is unchanged. It is never
   served to other users.

## Owner decisions needed

- An email address for OpenAlex's free key and Crossref's polite pool. RIS never sends one without approval.
- An OpenReview account, and use of a GitHub token by a shared server.
- Before any online (non-LAN) deployment: confirm the retention policy above.
