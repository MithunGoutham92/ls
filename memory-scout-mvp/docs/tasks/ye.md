# Ye — Fact extraction and source verification

[Start Here: setup, wireframes, testing and PR instructions](../../START_HERE_EN.md)

**Goal:** retain relevant, correctly attributed facts with valid original
evidence, including imported memories when relevant.

## Open these files

- [memory_pipeline.py](../../memory_pipeline.py): `origin_for`, `kind_for`,
  `parse_facts`, `extract_facts`, `validate_sections`,
  `technical_claim_supported`, `check_claims`.
- Read [tests/fixtures.py](../../tests/fixtures.py),
  [tests/test_memory_pipeline.py](../../tests/test_memory_pipeline.py) and
  [tests/verify_workspace_local.py](../../tests/verify_workspace_local.py).
- Create focused tests in `tests/test_ye_facts.py`.
- Personal branch: `phase3/ye-facts`.

## First work

1. Reproduce the live assertion requiring at least one `imported_memory` fact.
   Trace whether relevant saved memories were retrieved, assessed, returned and
   accepted. The assertion failure alone does not prove which stage is wrong.
2. Check that each input source receives a usable assessment; identify missing
   or duplicate model IDs explicitly rather than silently losing evidence.
3. Preserve the distinction between user reports, AI suggestions and imported
   memory summaries. Asking a question does not prove mastery; a plan is not
   completed work.
4. Keep source-ID, literal-evidence, technical-detail and authorship checks.
   Use only safe counts/statuses in diagnostics, never private prompts/text.

## Done when

Synthetic tests cover all source origins, invalid references, unrelated inputs,
questions/plans versus achievements and relevant saved-memory retention. Real
Ollama testing reports actual outcomes and any remaining variability.
Do not weaken the existing imported-memory assertion or accept all inputs.

Run your focused tests, the full suite and real workspace acceptance. Include
the diagnosed failure stage and evidence in your PR.

Judy owns the consolidation, translation, source-based narration, synthesis,
grouping and rendering functions in this same file. Coordinate shared helpers
and do not reformat or replace the whole file. Do not edit Phase 2.
