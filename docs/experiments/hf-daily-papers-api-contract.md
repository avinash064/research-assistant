# Hugging Face papers listing API: observed contract

- Probed: 2026-12-13 (task P0.06). Evidence: ledger `probe` record for P0.06 (live run, 14/14 checks).
- Probe: `python -m ris.qualify.hf_probe`. Raw responses snapshotted by SHA-256 in `$RIS_DATA_DIR/probes/hf/`.
- Status: observed behaviour of an undocumented public endpoint. Re-probe before relying on it; the adapter
  asserts these properties at runtime.

## Endpoint

`GET https://huggingface.co/api/daily_papers` with exactly one period selector:

| Selector | Format | Example | Observed size |
|---|---|---|---|
| `date` | `YYYY-MM-DD` | `2026-12-10` | 68 papers (1 page) |
| `week` | ISO week `YYYY-Www` | `2026-W49` | 398 papers (4 pages) |
| `month` | `YYYY-MM` | `2026-11` | 910 papers (10 pages) |

## Pagination and limits

- `limit`: default 50, maximum 100. `limit=200` returns HTTP 400.
- `p`: 0-based page index. Pages are disjoint. The listing ends at the first short or empty page.
- Items are ordered by `paper.upvotes`, descending, on every page.
- Daily counts on 2026-12-07..11 ranged from 50 to 76. Weekend dates return `[]` with HTTP 200.
- Future dates and invalid weeks (`2026-W60`) return HTTP 400.

## Item fields RIS relies on

Top level: `paper`, `publishedAt`, `title`. `paper`: `id` (arXiv identifier without a version), `title`,
`upvotes`, `authors[].name`, `summary`, `publishedAt`, `submittedOnDailyAt`, `githubRepo` (optional).

Treat `paper.ai_summary` and `paper.ai_keywords` as untrusted, model-generated metadata. They are never
evidence.

## Implications for P1.04

- Coverage is measured against the union of all pages of a captured snapshot: 100% means every `paper.id` in the
  snapshot becomes a DiscoveryRecord.
- The snapshot is the set of raw page bodies (content-addressed). DiscoveryRecord identity is
  `(source, period, paper_key)`, so re-ingesting the same period is idempotent.
- Rank is the position in the upvote-ordered listing at snapshot time. It is time-varying and only meaningful
  together with the snapshot hash.
