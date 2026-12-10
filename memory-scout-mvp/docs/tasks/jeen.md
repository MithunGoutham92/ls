# Jeen — Evidence inspection and result explanations

[Start Here: setup, wireframes, testing and PR instructions](../../START_HERE_EN.md)

**Goal:** help a reviewer understand what a draft claims, where it came from,
and what remains uncertain.

## Open these files

- [workspace_ui.py](../../workspace_ui.py): `inspector`.
- [extraction_view.py](../../extraction_view.py): `show_source` and the
  evidence/result explanations in `render_result`.
- Read [tests/test_workspace_ui.py](../../tests/test_workspace_ui.py) and
  [tests/test_dark_workspace_ui.py](../../tests/test_dark_workspace_ui.py).
- Create focused tests in `tests/test_jeen_evidence.py`.
- Personal branch: `phase3/jeen-evidence`.

## First work

1. Load fictional data, extract a draft and open the Inspector. Follow a
   conclusion back to the supporting fact and original record.
2. Make original speaker, source type, report date and provenance understandable.
   Clearly distinguish user reports, AI suggestions and imported memory summaries.
3. Explain full-corpus search versus evidence actually read by the model.
   Show limitations without suggesting that all relevant history was included.
4. Check saved/reopened documents and deleted sources: preserve document text
   and clearly identify unavailable original evidence. Mark user edits as not
   automatically reverified.

## Done when

A reviewer can find supporting original text for a factual claim, understand
its attribution and uncertainty, and recognize limited coverage or unavailable
evidence. Existing Markdown editing, saving and latest-edit exports still work.

Run your focused tests and the full suite. Check the actual app with fictional
data; include the exercised steps and screenshots containing fictional data
only. Run the shared real-model acceptance and report its actual result.

Keep the existing square black/green layout. Do not redesign the whole workspace,
change SQLite or alter extraction/save/export state without coordinating with
Kai. Do not modify retrieval, synthesis or Phase 2 modules.
