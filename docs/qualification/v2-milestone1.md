# RIS V2 milestone 1 acceptance

Generated 2026-12-14T05:14:08.175896Z by `python -m ris.online.acceptance` against a live RIS Online server (three authenticated users over HTTP on loopback). Every number below was measured in this run.

| Check | Result |
|---|---|
| 1 unseen topic answered by real providers | pass |
| 2 paper parsed locally, blog generated and stored | pass |
| 3 B reused the artifact: cache hit, no new job, no generation | pass |
| 4 twenty concurrent identical requests -> one job | pass |
| 5a C retrieved passages of A's paper from shared memory | pass |
| 5b C discovered papers new to shared memory | pass |
| 6 a request without a token is refused | pass |

## Measurements

```json
{
 "unauthenticated_refused": {
  "status": 401
 },
 "search": {
  "query": "gradient compression for communication-efficient distributed data-parallel training",
  "providers": {
   "huggingface": "ok",
   "openalex": "ok",
   "semantic_scholar": "throttled",
   "arxiv": "throttled",
   "crossref": "ok"
  },
  "results": 15,
  "new_to_memory": 15
 },
 "analysis_by_a": {
  "paper_id": "arxiv:2305.12201",
  "title": "GraVAC: Adaptive Compression for Communication-Efficient Distributed DL Training",
  "first_request": "miss",
  "job_state": "SUCCEEDED",
  "job_seconds": 14.4,
  "sections": 6,
  "text_retained": true,
  "license": "CC BY 4.0",
  "original_figures": 11,
  "figures_with_images": 10,
  "generation_calls": 0,
  "input_tokens": 0,
  "output_tokens": 0
 },
 "reuse_by_b": {
  "cache": "hit",
  "same_artifact": true,
  "new_jobs": 0,
  "generation_calls": 0
 },
 "single_flight": {
  "paper_id": "arxiv:1905.13727",
  "requests": 20,
  "distinct_jobs": 1,
  "cache_hits": 0,
  "job_state": "SUCCEEDED",
  "requesters": 3
 },
 "retrieval_by_c": {
  "passages": 8,
  "passages_from_a_paper": 3,
  "papers_in_memory_matched": 8,
  "related_search": "GraVAC: Adaptive Compression for Communication-Efficient Distributed DL Training",
  "new_papers_discovered": 11,
  "providers": {
   "semantic_scholar": "ok",
   "arxiv": "ok",
   "crossref": "ok",
   "huggingface": "ok",
   "openalex": "ok"
  }
 },
 "measurements": {
  "cache_hits_during_run": 3,
  "generation_calls_total": 0,
  "tokens": {
   "input": 0,
   "output": 0
  },
  "papers_in_shared_memory": 159
 }
}
```
