# RIS V2 milestone 1 acceptance

Generated 2026-12-13T22:04:53.486153Z by `python -m ris.online.acceptance` against a live RIS Online server (three authenticated users over HTTP on loopback). Every number below was measured in this run.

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
  "query": "graph neural networks for molecular property prediction",
  "providers": {
   "openalex": "ok",
   "crossref": "ok",
   "arxiv": "ok",
   "semantic_scholar": "throttled",
   "huggingface": "ok"
  },
  "results": 15,
  "new_to_memory": 10
 },
 "analysis_by_a": {
  "paper_id": "arxiv:2012.02089",
  "title": "Bayesian Graph Neural Networks for Molecular Property Prediction",
  "first_request": "miss",
  "job_state": "SUCCEEDED",
  "job_seconds": 1.6,
  "sections": 12,
  "text_retained": false,
  "license": "arXiv non-exclusive distribution license",
  "original_figures": 3,
  "figures_with_images": 0,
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
  "paper_id": "arxiv:2410.11323",
  "requests": 20,
  "distinct_jobs": 1,
  "cache_hits": 0,
  "job_state": "SUCCEEDED",
  "requesters": 3
 },
 "retrieval_by_c": {
  "passages": 8,
  "passages_from_a_paper": 1,
  "papers_in_memory_matched": 8,
  "related_search": "equivariant message passing for molecules",
  "new_papers_discovered": 15,
  "providers": {
   "crossref": "ok",
   "arxiv": "ok",
   "huggingface": "ok",
   "semantic_scholar": "throttled",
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
  "papers_in_shared_memory": 75
 }
}
```
