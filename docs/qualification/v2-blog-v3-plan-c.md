# Paper summaries and Technical Blog V3: acceptance (PB15), Plan C only

Generated 2026-12-14T16:37:38.542682Z by `python -m ris.online.blog_acceptance`. Every number was measured in this run.

| Check | Result |
|---|---|
| 1 three papers have S1, S2, S3 and Blog V3 (Plan C) | pass |
| 3 second user: all cache hits, no new job, no model call | pass |
| 4 revision update keeps unchanged sections and regenerates the rest (Plan C) | pass |
| 5 earlier version preserved and readable | pass |
| 6 rendered pages written | pass |

Plan A usage in this run: {'calls': 0, 'input_tokens': 0, 'output_tokens': 0, 'usd_estimate': 0.0}

## Measurements

```json
{
 "papers": {
  "vision": {
   "paper_id": "arxiv:2207.07039",
   "seconds": 0.1,
   "jobs": [],
   "coverage_plan_c": {
    "available": 15,
    "needs_plan_a": 1,
    "not_applicable": 3
   },
   "coverage_plan_a": null,
   "plan_a_sections_explained": null,
   "levels": {
    "summary.s1": true,
    "summary.s2": true,
    "summary.s3": true,
    "blog.v3": true
   },
   "pages": {
    "s1": "blogs-v3/arxiv_2207.07039/s1.html",
    "s2": "blogs-v3/arxiv_2207.07039/s2.html",
    "s3": "blogs-v3/arxiv_2207.07039/s3.html",
    "blog": "blogs-v3/arxiv_2207.07039/blog.html"
   }
  },
  "llm": {
   "paper_id": "arxiv:2310.02743",
   "seconds": 0.0,
   "jobs": [],
   "coverage_plan_c": {
    "available": 15,
    "needs_plan_a": 1,
    "not_applicable": 3
   },
   "coverage_plan_a": null,
   "plan_a_sections_explained": null,
   "levels": {
    "summary.s1": true,
    "summary.s2": true,
    "summary.s3": true,
    "blog.v3": true
   },
   "pages": {
    "s1": "blogs-v3/arxiv_2310.02743/s1.html",
    "s2": "blogs-v3/arxiv_2310.02743/s2.html",
    "s3": "blogs-v3/arxiv_2310.02743/s3.html",
    "blog": "blogs-v3/arxiv_2310.02743/blog.html"
   }
  },
  "non_ai": {
   "paper_id": "arxiv:2502.05465",
   "seconds": 0.0,
   "jobs": [],
   "coverage_plan_c": {
    "available": 13,
    "needs_plan_a": 1,
    "not_applicable": 5
   },
   "coverage_plan_a": null,
   "plan_a_sections_explained": null,
   "levels": {
    "summary.s1": true,
    "summary.s2": true,
    "summary.s3": true,
    "blog.v3": true
   },
   "pages": {
    "s1": "blogs-v3/arxiv_2502.05465/s1.html",
    "s2": "blogs-v3/arxiv_2502.05465/s2.html",
    "s3": "blogs-v3/arxiv_2502.05465/s3.html",
    "blog": "blogs-v3/arxiv_2502.05465/blog.html"
   }
  }
 },
 "revision": {
  "base_jobs": [],
  "paper_id": "arxiv:2310.02743",
  "from": "v1",
  "to": "v2",
  "plan_c": {
   "previous_revision": "v1",
   "unchanged_blocks": [
    "formulation",
    "math_steps",
    "reconstructed",
    "netron"
   ],
   "regenerated_blocks": [
    "motivation",
    "contributions",
    "method",
    "math",
    "arch_figures",
    "figure_reading",
    "dimensions",
    "code",
    "training",
    "results",
    "ablations",
    "limitations",
    "related",
    "directions",
    "references"
   ],
   "review_required": true
  },
  "plan_a": {
   "previous_revision": null,
   "unchanged_blocks": null,
   "regenerated_blocks": null,
   "review_required": null
  },
  "plan_a_units": {
   "calls": null,
   "reused": null,
   "failed": null,
   "input_tokens": null,
   "output_tokens": null,
   "usd_estimate": null
  },
  "old_version_readable": true,
  "old_artifact": "A-4d27e61d34fe4dcf"
 },
 "reuse": {
  "requests": 12,
  "cache_hits": 12,
  "misses": 0,
  "new_jobs": 0,
  "new_model_calls": 0
 }
}
```
