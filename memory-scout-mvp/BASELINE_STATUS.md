# Phase 3 development baseline — 2026-12-09

This is the current Memory Scout handoff for continued team development.
It is not a final submission or a claim that semantic-quality acceptance passed.
Phase 2 implementation files are unchanged by this baseline.

## Verified checks

- The local Chrome workspace opens at `http://127.0.0.1:8502` with the current
  square, black/green UI, Explorer and persistent extraction history.
- The regression command below passed **83 tests** on the current implementation.
  Tests use fictional fixtures, temporary workspaces and model mocks where
  appropriate; this is not 83 live inference tests.
- A separate real `llama3.2:latest` run using
  `tests/verify_workspace_local.py` imported fictional ChatGPT and Claude ZIPs
  and produced model facts. Local inference was reachable outside the test
  sandbox. The run then **FAILED** at the assertion requiring at least one
  `imported_memory` fact. It did not complete the subsequent Library/export/
  restart/backup checks in that run. No test assertions were weakened.
- Previously recorded synthetic runs completed those longer workflows, but
  historical successes do not override this most recent failure. The script
  is retained for team members to reproduce and diagnose it.

```bash
cd memory-scout-mvp
.venv/bin/python -B -m unittest discover -s tests -p 'test_*.py' -v
.venv/bin/python -B -u tests/verify_workspace_local.py
```

## Known quality issues

1. A completed draft inspected in the local UI contained nine empty Markdown
   section headings and prose that still resembled concatenated source reports.
   This is an observed output defect. The archive, draft and screenshots are
   excluded from this repository; reproduce with fictional data.
2. Full-corpus retrieval and selected model evidence have different scopes.
   Every eligible excerpt is searched, but only budget-selected evidence is
   read by the model. Comprehensive requests can therefore miss relevant
   details even when the UI reports that the whole corpus was searched.
3. The latest fictional live run omitted imported-memory facts. Determine
   whether evidence selection, model relevance decisions, response coverage or
   validation caused the omission; the failed assertion alone does not establish
   the root cause. Counts may vary between local model runs.
4. Existing automated evidence checks cannot guarantee factual entailment or
   coherent narrative quality. User edits are not automatically reverified.

## Remaining limits

- ChatGPT/Claude text exports only; attachments, account data, Project metadata,
  thinking blocks and tool results are excluded as documented in README.
- SQLite and backups are local, permission-restricted and unencrypted.
- Local inference can fail, omit relevant evidence or produce weak bilingual
  prose. Review source roles, dates, technical details and draft coverage.
- Native Streamlit regression tests exercise actual widget/download payloads;
  they do not automate operating-system download save dialogs.
- Live tests are opt-in, sequential and use only fictional data. Never reproduce
  a failure by copying a personal archive into fixtures or committing outputs.

## Publication scope

Only explicit Memory Scout implementation files, configuration, portable
instructions, synthetic sample data, tests and this handoff are included.
Virtual environments, caches, logs, imported archives, databases, generated
memories, intermediate UI screenshots and historical local reports are excluded.
Existing excluded files are retained locally. No Phase 2 merge is part of this
publication; `main` remains the existing Phase 2 line.
