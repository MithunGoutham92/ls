# Lanyi — Retrieval and evidence selection

[Start Here: setup, wireframes, testing and PR instructions](../../START_HERE_EN.md)

**Goal:** retrieve relevant history across the entire selected corpus and make
the limited model evidence more representative of the user's request.

## Open these files

- [retrieval.py](../../retrieval.py): `tokens`, `expand_query`, `retrieve`,
  `time_key`, and batching/reporting helpers as necessary.
- Read [tests/test_memory_pipeline.py](../../tests/test_memory_pipeline.py),
  especially `RetrievalTests`, and [sample_history.py](../../sample_history.py).
- Create your own focused tests in `tests/test_lanyi_retrieval.py`.
- Personal branch: `phase3/lanyi-retrieval`.

## First work

1. Create fictional multilingual conversations with important records at the
   beginning, middle and end, including later updates and saved memories.
2. Inspect the difference between records searched, candidates and evidence
   actually selected. Diagnose why relevant records are excluded.
3. Improve selection without limiting retrieval to the first N records or
   merely increasing the model context. Preserve essential technical details,
   related short updates and source provenance.
4. Report selected/excluded evidence accurately. Do not promise that searching
   the whole corpus means every matching record was read by the model.

## Done when

The relevant early/middle/late records are found, Chinese/English retrieval is
tested, later updates are represented when the evidence budget permits, and
budget exclusions are clear. Unrelated records should not dominate selection.
Preserve the existing retrieval return type and coverage keys.

Run the existing retrieval tests first, then your own tests, the full suite and
the real workspace test as described in Start Here. Submit measured fictional
before/after coverage and limitations; do not submit private archive content.

Do not edit fact validation, document synthesis, SQLite, the UI or Phase 2.
Coordinate any shared batching/serialization changes with Kai.
