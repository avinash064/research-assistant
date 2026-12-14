# Paper blog and summary audit (PB01)

Generated 2026-12-14T15:35:04.461043Z by `python -m ris.online.audit_blogs`. Baseline: 5 V1 Gemini posts (five detector papers) and 21 V2 Plan C blogs in shared memory, unchanged. All measures are automatic; none judges scientific correctness.

| Mean per artifact | V1 Gemini post | V2 Plan C blog |
|---|---|---|
| Words | 1074.2 | 311.81 |
| Sections (V2: of which empty) | 5 | 11 (2.81) |
| Equations shown / explained | 0 / – | 5.14 / 0 |
| Original figures (V2: with images) | 0 | 6.95 (3.33) |
| Statements with a source locator / all statements | 5.4 / 44 | 12.76 / 12.76 |
| Copied from the paper | 0.0 of 8-word sequences | all (quotations by design) |
| Repeated sentences (V2: also in the extended summary) | 0 | 0.33 (12.33) |
| Results stated / without a named dataset or setting | 13.2 / 7.4 | 3.86 / 1.9 |
| Explanatory analogies (unsourced interpretation) | 1.4 | 0 |
| Flesch reading ease (higher is easier) | 20.08 | 13.16 |
| Tokens | 24899.4 | 0 |

## Findings

- **V1 explains but rarely attributes.** 5.4 of 44 statements carry a page; the rest, including 1.4 analogies per post on average, are unsourced interpretation. It copies almost nothing, shows no equations and costs about 24,899 tokens per post.
- **V2 attributes everything but explains nothing.** Every statement is a located quotation, so it is all copied text; 5.14 equations per blog are shown and none is explained; 2.81 of 11 sections are empty on average.
- **Repetition across artifacts.** On average 12.33 of a V2 blog's quotations also appear in the extended summary: the levels select from the same lists instead of serving different depths.
- **Results lose their setting in both.** 7.4 of 13.2 (V1) and 1.9 of 3.86 (V2) result statements name no dataset, benchmark or setting; neither reads the papers' result tables.
- **Both are hard to read** (Flesch 20.08 and 13.16); V2 is shorter (311.81 words against 1074.2) and reads as a list of excerpts.

These are the gaps Blog V3 targets: explanation kept apart from attribution, equations with their variables, results with their conditions from the tables, and levels that differ in depth.

