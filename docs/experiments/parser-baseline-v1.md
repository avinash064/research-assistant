# Parser baseline v1 (P0.10)

- Run: 2026-12-13, `python -m ris.qualify.parser_baseline` executed by the Task Ledger (benchmark evidence
  `.agent/evidence/benchmarks/P0.10__benchmark__*.log`). Raw results: `parser-baseline-v1.json`.
- Corpus: frozen dev subset `transformer-detection-v1` (5 papers, PDFs content-addressed).
- Hardware: Apple M6, 32 GiB. Docling 2.158.0 default PDF pipeline. pypdfium2 5.15.2.

| Paper | Native locators verified | Native time | Docling | Docling time | Tables | Formula items | Pictures |
|---|---|---|---|---|---|---|---|
| DETR (2005.12872v3) | 26/26 | 0.06 s | SUCCESS | 72.0 s* | 5 | 11 | 13 |
| Deformable DETR (2010.04159v4) | 16/16 | 0.04 s | SUCCESS | 7.5 s | 4 | 5 | 6 |
| DINO (2203.03605v4) | 23/23 | 0.04 s | SUCCESS | 11.4 s | 8 | 3 | 9 |
| RT-DETR (2304.08069v3) | 14/14 | 0.20 s | SUCCESS | 14.2 s | 8 | 3 | 10 |
| RF-DETR (2511.09554v2) | 24/24 | 0.07 s | SUCCESS | 26.3 s | 20 | 0 | 8 |

\* First conversion includes the one-time download and warm-up of Docling's layout and table models.

## Interpretation (what this does and does not show)

- **Shown:** native page-level extraction works on all dev papers. 103/103 page locators re-verified against the
  original artifacts, and evidence IDs are deterministic across re-runs. Docling runs end to end on this
  machine without changing the shared venv's existing packages.
- **Not shown:** extraction *accuracy*. Docling's table, formula and picture counts have not been checked
  against ground truth. "Formula items" is Docling's layout label for display equations; inline math is not
  counted. RF-DETR's 0 formula items is a flag for manual inspection, not a finding. The ≥95% equation and ≥98%
  table targets can only be measured once the human-labelled evaluation set exists (P2.06 → P2.07/P2.08).
- **Plan C parser chain (proposed for P2.11):** LaTeX source (when available) → Docling → native pypdfium2 text,
  with failed regions queued. Docling formula enrichment (LaTeX output) has not been evaluated yet.
