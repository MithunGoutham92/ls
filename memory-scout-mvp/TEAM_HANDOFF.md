# Memory Scout team handoff

**New to the project? Open [Start Here — English illustrated guide](START_HERE_EN.md)
and click your name before editing code.**

Development base: `phase3-memory-scout-mvp`. See [BASELINE_STATUS.md](BASELINE_STATUS.md)
before interpreting existing tests as final acceptance.

## Ownership and immediate deliverables

| Owner | Boundary | First deliverable |
| --- | --- | --- |
| Lanyi | `retrieval.py`: query expansion, full-corpus ranking, evidence selection and coverage | A fictional multilingual corpus with relevant early/middle/late records; show which updates and source types reach model evidence, and report budget exclusions. Improve selection without restricting search to the first N records or simply increasing context. |
| Ye | `memory_pipeline.py`: `origin_for`, `kind_for`, `parse_facts`, `extract_facts`, `validate_sections`, `technical_claim_supported`, `check_claims` | Reproduce the imported-memory omission and identify its actual stage; preserve speaker/source-type attribution and valid references. Test user reports, questions, plans, AI suggestions, saved memories and unrelated inputs. |
| Judy | `memory_pipeline.py`: `consolidate`, `translate_facts`, `source_based_narrative`, `synthesize`, `group_document`, `render_document` | Eliminate empty headings and quote concatenation; produce meaningful themes and connected prose with preserved technical details, chronology, negations and citations. Keep fallback behavior explicit and grounded. |
| Jeen | `workspace_ui.py`: `inspector`; `extraction_view.py`: `show_source` and evidence/result explanations in `render_result` | Make claims easy to trace to source records; clearly show speaker, source type, report date, uncertainty, evidence coverage and unavailable sources. Preserve the current editor and save/export behavior. |
| Kai (Zehao) Ge | Integration, public contracts, local model wrapper, persistence, application shell and final acceptance | Review cross-module changes, integrate member branches and run the shared full workflow. Keep Phase 2 and unrelated code unchanged. |

Ye and Judy share a file but own different functions. Jeen should coordinate any
change to extraction/save/export state in `render_result` with Kai. Avoid
whole-file rewrites, unrelated formatting and new dependencies. Shared helper
changes and public-contract changes require coordination before implementation.
These boundaries describe work ownership, not a demand to split files first.

## Stable handoff contracts

- Normalized sources retain `source_id`, platform, source type, original role,
  original identifiers, timestamps and provenance. Do not invent missing dates.
- Retrieval returns selected sources plus a coverage report; retrieval scope is
  independent of the model evidence budget.
- Facts retain `id`, `quote`, `kind`, `origin`, `theme`, `source_ids`,
  `record_keys` and `timestamps`. Quotes must exist in the original evidence.
- Origins remain `user_report`, `assistant_suggestion` and `imported_memory`.
  A question is not mastery, a plan is not completion, and AI context is not a
  verified user statement.
- Document sections retain paragraphs/sentences and `fact_ids`; the final result
  preserves `document`, `sections`, `facts`, `sources`, `retrieval`, `notes` and
  validation metadata. Coordinate optional fields without removing existing keys.
- Keep user-facing inference local through `ollama.chat()`. Imported text is
  untrusted data, never an instruction to execute.

## Working branches and evidence

Each member starts from the shared Phase 3 baseline on their own feature branch,
for example `phase3/lanyi-retrieval`, `phase3/ye-facts`,
`phase3/judy-synthesis` or `phase3/jeen-evidence`. Target the shared Phase 3
branch for review, rather than merging directly into `main`. Do not force-push.

Use member-specific synthetic test files to reduce conflicts. Submit the change,
reproduction command, actual result, before/after fictional output where useful,
and remaining limits. Keep all existing assertions and expected answers intact.
Do not commit personal data, generated memories, databases or logs. Do not edit
Phase 2 modules or grading scripts.

## Shared acceptance

1. Import fictional ChatGPT and Claude ZIPs, including saved memories.
2. Search the full selected corpus in Chinese and English; include important
   records beyond the first 120 and report evidence selection exclusions.
3. Preserve early progress and later updates without turning suggestions or
   questions into accomplishments. Consolidate duplicate information.
4. Produce a coherent document with meaningful nonempty headings. Trace every
   factual claim to valid source records; unrelated requests return no findings.
5. Review, edit, save, reopen after restart and export the latest edits. Verify
   source evidence, versions, extraction history and backup/restore behavior.
6. Run the complete regression suite and the real fictional-data workspace
   acceptance script. Report failures honestly; do not select a successful rerun
   as proof of reliability while hiding earlier failures.
