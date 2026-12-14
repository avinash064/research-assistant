# Paper summaries and Technical Blog V3: acceptance (PB15)

Generated 2026-12-14T16:34:29.753226Z by `python -m ris.online.blog_acceptance`. Every number was measured in this run.

| Check | Result |
|---|---|
| 1 three papers have S1, S2, S3 and Blog V3 (Plan C) | pass |
| 2 Plan A explanations added to every blog | FAIL |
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
   "seconds": 6.4,
   "jobs": [
    {
     "job_id": "J-34ecbc040c584cd2",
     "state": "SUCCEEDED",
     "revision": "v3",
     "sections": 9,
     "figures": 6,
     "license": "CC0 1.0",
     "plan_a": null,
     "history": {
      "previous": null
     },
     "error": ""
    },
    {
     "job_id": "J-db375d506a694148",
     "state": "SUCCEEDED",
     "revision": "v3",
     "sections": 9,
     "figures": 6,
     "license": "CC0 1.0",
     "plan_a": {
      "calls": 0,
      "failed": [
       "overview: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "method: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "math: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "figures: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "results: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "directions: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo"
      ],
      "generation": {
       "generation_calls": 0,
       "input_tokens": 0,
       "model": "gemini-3.7-flash",
       "output_tokens": 0,
       "provider": "gemini"
      },
      "input_tokens": 0,
      "output_tokens": 0,
      "reused": 0,
      "usd_estimate": 0.0
     },
     "history": {
      "previous": null
     },
     "error": ""
    }
   ],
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
   "seconds": 9.8,
   "jobs": [
    {
     "job_id": "J-c35c6c759b8246ec",
     "state": "SUCCEEDED",
     "revision": "v2",
     "sections": 15,
     "figures": 27,
     "license": "CC BY 4.0",
     "plan_a": null,
     "history": {
      "previous": "A-5aa1ed2a405a429f",
      "previous_revision": "v1",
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
      "review_required": true,
      "unchanged_blocks": [
       "formulation",
       "math_steps",
       "reconstructed",
       "netron"
      ]
     },
     "error": ""
    },
    {
     "job_id": "J-39d599352f194a82",
     "state": "SUCCEEDED",
     "revision": "v2",
     "sections": 15,
     "figures": 27,
     "license": "CC BY 4.0",
     "plan_a": {
      "calls": 0,
      "failed": [
       "overview: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "method: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "math: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "figures: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "results: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "directions: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo"
      ],
      "generation": {
       "generation_calls": 0,
       "input_tokens": 0,
       "model": "gemini-3.7-flash",
       "output_tokens": 0,
       "provider": "gemini"
      },
      "input_tokens": 0,
      "output_tokens": 0,
      "reused": 0,
      "usd_estimate": 0.0
     },
     "history": {
      "previous": "A-5aa1ed2a405a429f",
      "previous_revision": "v1",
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
      "review_required": true,
      "unchanged_blocks": [
       "formulation",
       "math_steps",
       "reconstructed",
       "netron"
      ]
     },
     "error": ""
    }
   ],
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
   "seconds": 6.4,
   "jobs": [
    {
     "job_id": "J-27401b7333924d46",
     "state": "SUCCEEDED",
     "revision": "v2",
     "sections": 10,
     "figures": 4,
     "license": "CC BY-NC-ND 4.0",
     "plan_a": null,
     "history": {
      "previous": null
     },
     "error": ""
    },
    {
     "job_id": "J-a165f8f15d5c4f07",
     "state": "SUCCEEDED",
     "revision": "v2",
     "sections": 10,
     "figures": 4,
     "license": "CC BY-NC-ND 4.0",
     "plan_a": {
      "calls": 0,
      "failed": [
       "overview: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "method: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "math: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "figures: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "results: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
       "directions: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo"
      ],
      "generation": {
       "generation_calls": 0,
       "input_tokens": 0,
       "model": "gemini-3.7-flash",
       "output_tokens": 0,
       "provider": "gemini"
      },
      "input_tokens": 0,
      "output_tokens": 0,
      "reused": 0,
      "usd_estimate": 0.0
     },
     "history": {
      "previous": null
     },
     "error": ""
    }
   ],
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
  "base_jobs": [
   {
    "job_id": "J-663414dc4256422a",
    "state": "SUCCEEDED",
    "error": null,
    "plan_a": null
   }
  ],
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
   "calls": 0,
   "reused": 0,
   "failed": [
    "overview: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
    "method: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
    "math: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
    "figures: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
    "results: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo",
    "directions: ProviderError: HTTP 429: {\n  \"error\": {\n    \"code\": 429,\n    \"message\": \"You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.goo"
   ],
   "input_tokens": 0,
   "output_tokens": 0,
   "usd_estimate": 0.0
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
