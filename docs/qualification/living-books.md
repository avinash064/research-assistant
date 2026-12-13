# Living books qualification · 14 December 2026

These are local review drafts. The project has no new release or scientific approvals.
The [baseline audit](living-baseline.md) records the initial 153 tests. The
[final run](../../.agent/evidence/tests/P7.15__test__20261213T201230648293Z.log)
passed 168 tests with both local services and the extended edition available.

## What was measured

| Check | Result and scope |
|---|---|
| Original reference book | The original tracked sources and built editions remain in place. `reference-04` adds 44 cited original images, ten static graph diagrams and five HTML Netron links. [HTML and EPUB checks](../../.agent/evidence/qualification/P3.16__build__20261213T200754144399Z.log), [68-page PDF](../../.agent/evidence/qualification/P6.11__build__20261213T200253099538Z.log) |
| Detector study | [73 pages](../../.agent/evidence/probes/P6.12__probe__20261213T201043293387Z.log), 14 shared concepts, five model chapters, 25 supplemental works grouped by question, 44 original figures. The reading set contains five development papers plus 25 supplemental papers. Eight held-out papers remain excluded. [Manifest](detector-reading-v2.json) |
| Graph projection | [103 source pages](../../.agent/evidence/probes/P4.12__probe__20261213T200924080527Z.log), 7,013 exported operators, 2,134 modules, 23 equations, 44 figures, 128 source symbols. Derived relationships cite evidence IDs, hashed IR locations or figure records. Exact version and page identity are distinct from semantic validation. |
| Review queue | Eight caption matches and 19 proposed paper alignments retain their review status. Caption spans, graph identities and referenced operators were checked. No matches were promoted to human evidence. In particular, a word such as “backbone” does not identify a specific implementation. |
| Edition update | [Mask DINO candidate](../../.agent/evidence/qualification/P6.13__build__20261213T201022784813Z.log) added source locators for nine shared concepts and two possible additions. Only foundations and synthesis changed. The other seven source chapter hashes matched. The candidate is a separate 75-page draft. Rollback, refusal of stale bases, missing approval and changed outputs were tested on fixtures. No draft was promoted. |
| Discovery | [Weekly classification](../../.agent/evidence/probes/P1.13__probe__20261213T200047002883Z.log) matched 248 of 398 titles to controlled vocabulary. The other 150 abstained. Nine of 12 author-selected title checks hit an expected field. This is a small diagnostic sample without an independent gold standard. [Daily ingestion](../../.agent/evidence/probes/P1.13__probe__20261213T200424844593Z.log) recorded 50 of 50 unique IDs for 11 December. [Historical retrieval](../../.agent/evidence/probes/P1.13__probe__20261213T200422073383Z.log) returned ten records per service for DETR. |

## Interpreting evidence

A graph proves which operations were exported. An observed shape applies to the tested input.
A statically inferred shape remains an inference. Linking a paper concept to code is a review proposal.
Reported benchmark results keep their original model and dataset context. The compiler does not average
incompatible settings, resolve conflicting claims automatically or treat a successful export as independent
replication. Published accuracy has not been reproduced. The mathematical checks cover worked examples and
source locations. They cannot certify the correctness of an entire derivation.

[Proposal matching](../../.agent/evidence/probes/P3.21__probe__20261213T195217256716Z.log)
used unchanged reference outputs and a diagnostic score band of 0.00001. DINO shared 899/900 selected IDs,
RF-DETR 300/300. The largest score gap at changed positions was about 0.00000334. Reindexing output rows by
shared IDs still left maximum absolute logit gaps of 2.075 and 1.668. The check assumes a correspondence
between proposal and output slots and cannot certify equivalence. Both exports have **conditional parity**
only when PyTorch top-k selection is fixed. DETR, Deformable DETR and RT-DETR passed direct comparisons.
The [recomputed model records](../../.agent/evidence/qualification/P3.17__qualification__20261213T201316007412Z.log)
matched the earlier qualification, including the RF-DETR viewer limitation.

## Providers and recovery

The free-only [Gemini probe](../../.agent/evidence/probes/P5.02L__probe__20261213T200406057270Z.log)
selected one public DINO sentence by evidence ID and index. Local code extracted the sentence.
Earlier timeouts, service errors and unverified quotes fell back to local text. The hosted test establishes
bounded extraction only. No NVIDIA generation was run without confirmed free-only access.
The workspace assistant retrieves local PDF passages and the compiler uses deterministic explanations.
Provider references include [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output)
and [NVIDIA NIM structured generation](https://docs.nvidia.com/nim/large-language-models/1.15.0/structured-generation.html).

## Reproducing the local run

Use the existing shared environment, populated local artifact store and frozen exports. Run from
`research assistant/`. The default edition directory is `var/editions/`. Choose a fresh label for an
illustrated reference build. The original architecture generator without `--illustrated` writes to the
original book directory.

```bash
PY=../.venv-grounding/bin/python
$PY -m ris.living.knowledge
$PY -m ris.living.audit
$PY -m ris.modelarch.book --illustrated reference-recheck --render
$PY -m ris.living.pdf var/editions/reference-recheck
$PY -m ris.living.compiler
$PY -m ris.living.compiler --extended
```

The extended edition uses cached versioned records in `var/knowledge/related`. The import command
`python -m ris.living.corpus` fetches public arXiv metadata and missing PDFs and refreshes the development
manifest. Preserve the checked-in manifest when comparing runs. Fresh retrieval can return newer versions.

PDF builds on this Mac use [TinyTeX for Darwin](https://github.com/rstudio/tinytex-releases/releases/tag/v2026.12.04)
under `var/tex/TinyTeX`. The archive `TinyTeX-darwin-v2026.12.04.tar.xz` passed SHA-256
`c6b2be2473875aca88d46377b02747ec894e74622179c47c5211841be5be6e73`.
The build uses Quarto, local headless Chrome, Times New Roman and Menlo. It disables shell escape and automatic
package installation. When the XeTeX driver cannot handle the workspace path, the builder runs three explicit
XeTeX passes and invokes xdvipdfmx directly. The first driver error remains in the intermediate log.
Source equations are printed as wrapped TeX for inspection, while the authored derivations are typeset.
HTML uses native MathML for the extended edition. EPUB media verification uses file hashes because Pandoc renames images.

With both services running, reproduce the acceptance checks against the saved job or substitute the new job ID.

```bash
export RIS_TEST_WORKSPACE=http://127.0.0.1:8790
export RIS_TEST_STUDIO=http://127.0.0.1:8786
export RIS_TEST_EDITION=J-56dae172ef344a83
../.venv-grounding/bin/python -m ris.living.qualify "$RIS_TEST_EDITION"
../.venv-grounding/bin/python -m pytest -q -m 'not network' -W ignore -p no:logging
```

For a local update rehearsal, `python -m ris.living.updates J-56dae172ef344a83 2206.02777`
submits the public Mask DINO paper to the same controller. Patches identify candidate topics, not proven
scientific novelty. The review queue lives under `var/editions/reviews/`. An editor must check claims,
reuse rights, layout and the exact manifest before any promotion. The local promotion helper checks recorded
approval fields and output hashes. It does not authenticate a reviewer’s real-world identity or publish externally.
