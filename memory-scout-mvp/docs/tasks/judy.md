# Judy — Consolidation and coherent memory documents

[Start Here: setup, wireframes, testing and PR instructions](../../START_HERE_EN.md)

**Goal:** turn grounded facts into a useful personal memory document with
meaningful sections and connected paragraphs.

## Open these files

- [memory_pipeline.py](../../memory_pipeline.py): `consolidate`,
  `translate_facts`, `source_based_narrative`, `synthesize`, `group_document`,
  `render_document`.
- Read [sample_history.py](../../sample_history.py) and
  [tests/test_memory_pipeline.py](../../tests/test_memory_pipeline.py).
- Create focused tests in `tests/test_judy_document.py`.
- Personal branch: `phase3/judy-synthesis`.

## First work

1. Reproduce empty section headings with fictional data, including blank or
   whitespace-only translated headings. Preserve a meaningful heading when a
   model translation is unusable.
2. Inspect how narrative validation and fallback behavior affect readability.
   Improve connected prose rather than joining isolated source quotations.
3. Group information by the user's actual projects/themes. Consolidate repeated
   facts while preserving later updates, negations, quantities and identifiers.
4. Keep every factual claim traceable through `fact_ids`. Assistant advice and
   imported memories must remain visibly attributed, not confirmed achievements.

## Done when

The fictional multi-conversation result has nonempty, useful headings and a
coherent project/learning history. Repetition is reduced, newer information is
not overwritten by older reports, and technical details and citations survive.
Unverified/fallback material is handled honestly rather than silently dropped.

Run your focused tests, the full suite and real workspace acceptance. Include
a fictional before/after document and actual live-test results in the PR.

Ye owns fact extraction and claim validation in this same file. Coordinate
validator/helper changes; do not bypass validation to improve prose. Do not
change public result keys, persistence or Phase 2.
