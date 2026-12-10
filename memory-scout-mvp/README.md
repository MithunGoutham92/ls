# Memory Scout — Personal AI Memory Workspace

Standalone Phase 3 application, built with Python, Streamlit, local Ollama and
standard-library SQLite. Phase 2 LitScout and its launch command are unchanged.
No cloud inference, accounts, vector database, automatic platform transfer or
external upload is used.

**Team members: [Start Here — English wireframes and step-by-step setup](START_HERE_EN.md).**
Choose your name there to open your individual task.

## Start

From the repository root, switch to the shared Phase 3 branch:

```bash
git switch phase3-memory-scout-mvp
cd memory-scout-mvp
```

For an existing environment, run `.venv/bin/python run.py` from this directory.

Open **http://127.0.0.1:8502**. The launcher listens only on `127.0.0.1`.
Start the Ollama app first and install `llama3.2` if it is not already available
(`ollama pull llama3.2`). The existing installed `llama3.2:latest` is preferred;
use the local model selector or `MEMORY_SCOUT_MODEL` to select another installed
local text model. No models are automatically downloaded.

For a new Python environment, from this directory:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
```

## First use

1. Click the fixed **New extraction** button in the left Explorer or top bar to open the request field.
   **Describe what you want to extract** is at the top; enter your own English
   or Chinese request. In **Overview**, click **Load sample data** to explicitly import fictional
   multilingual Python/project history. Alternatively, select ZIP/JSON files and
   click **Import files**. This action retains original uploads and parsed records
   in the local workspace; merely selecting files does not persist them.
2. For multiple imports, expand **Select saved workspace sources**, select the
   imports to combine and click **Use selected sources**. Choose conversations,
   saved memories, or both (only available choices appear).
3. Enter a natural-language extraction request and click **Extract information**.
   The existing engine searches every eligible record in the selected imports,
   then processes evidence in sequential context-bounded local calls.
4. Review the coherent draft in the center and its original evidence in the
   right Inspector. Edit Markdown and click **Apply document edits & prepare
   downloads**. Extraction alone never publishes a Library document.
5. Expand **Save draft to Memory Library**, give it a title and folder, then save
   as a new document or explicitly update an existing document.
6. The narrow Activity Bar switches workspace sections. The left Explorer contains your own folder hierarchy. Create folders/documents,
   expand/collapse folders, and search document titles and contents. **Manage
   folders** renames/moves folders and deletes empty folders. Right-click a tree
   node or use its **⋯** button for object actions; folders, documents, imported
   sources and extraction operations have separate context menus.
7. Open Library documents in tabs. Edit/rename/move, **Save changes**, **Save as
   new document**, compare versions or restore a previous version as a new one.
   Markdown/JSON downloads contain the editor's latest text, including unsaved
   edits; save to preserve that text after restart. Unsaved body buffers persist
   across tab switches in this browser session, not application restarts.
8. **Sources** inspects paginated original records and removes imports.
   **Extraction History** reopens completed drafts without model calls, compares
   drafts, shows coverage, and restores a request/available sources for a repeat.
   Review scope and budget before repeating; new imports can be selected.
9. **Workspace backup, restore & clear** in Overview creates/downloads backups,
   restores a selected backup, or explicitly clears workspace data. Destructive
   operations require a confirmation checkbox. Close other sessions before restore.

The Inspector toggle reclaims editor width; its contents are hidden below
1150 px. Desktop use is recommended. Text is English with a Matrix-inspired black/green terminal
layout; evidence and source identifiers use expandable sections/monospace text.

## Three independent data layers

```mermaid
flowchart LR
  I[Explicit ZIP / JSON import] --> S[Sources: original evidence]
  S --> R[Full-corpus bilingual retrieval]
  Q[Natural-language request] --> R
  R --> F[Grounded facts and consolidation]
  F --> D[Coherent reviewable draft]
  D --> H[Persistent Extraction History]
  D --> E[User review and editing]
  E --> L[Memory Library: folders and documents]
  L --> V[Immutable document versions]
  S --> P[Inspector: original roles, dates and records]
  H --> P
  L --> P
  L --> X[Markdown / JSON export]
```

- **Sources** are evidence, not Library documents. ChatGPT/Claude messages and
  AI-generated saved memories retain separate source types/roles.
- **Memory Library** holds user-saved knowledge assets. Each save appends a
  version, with source locators and the original fact/claim graph. User edits
  are marked as not automatically reverified.
- **Extraction History** preserves request, selected import IDs, scope, model,
  context budget, timestamps, processing stage/status, generated draft, coverage
  and evidence. Failed calls retain a safe error; interrupted operations can
  remain `running` and are visibly identified as interrupted-or-running. No
  incomplete document is published.

## Local persistence and privacy

Default location **outside Git**:

```text
~/.memory_scout/
  workspace.db       SQLite workspace
  sources/           Retained original uploads, opaque local names
  backups/           Explicit snapshots and pre-restore backup
  exports/           Reserved local export location; browser downloads use your browser's destination
  logs/              Operational model-call metadata only
```

Set `MEMORY_SCOUT_HOME=/absolute/path/outside/repository` before launch to use a
separate workspace. Paths inside this Git checkout are rejected. No existing
personal workspace or archive is used by development/tests.

Tables: `folders` (parent relation), `documents`, `versions`, `imports`,
`source_records`, `extractions`. Relationships use foreign keys; ordinary writes
are transactions. Document saves check the loaded version to reject stale
concurrent edits. Folder moves reject cycles; nonempty folders cannot be deleted.
Search is a parameterized, case-insensitive literal substring match, including
Chinese, over titles and current document text. It is separate from extraction
retrieval, which remains full-corpus bilingual BM25/query expansion.

Original source IDs are preserved in provenance. Workspace-internal IDs are
namespaced by import ID to avoid collisions across repeated imports. Reimported
packages remain distinct imports, rather than overwriting older evidence.
Document versions/history store original source **locators and metadata**, not
extra copies of complete original messages. Inspector/export resolves originals
from source records. Removing a source removes its parsed records and upload
files; derived documents, factual quotations and history remain, with original
evidence visibly marked unavailable. Existing backup files may still contain
the removed source. Clear workspace also removes local backups/exports. External
browser downloads are unaffected. Deletion is not a forensic disk-wipe guarantee.

Workspace directories use owner-only permissions and DB/upload/backup files use
owner read/write permissions. SQLite/backups are **not encrypted**: rely on the
local OS account and disk protection. Explicit backups contain private data.
Backups use SQLite's online snapshot API plus original files, stored in a
validated ZIP. Restore validates archive paths/limits, DB schema/integrity/foreign
keys and source-file hashes, saves a pre-restore backup, then replaces workspace
state. Current restore limits are 100 MB total, 20 MB per member and 1,000 entries;
large workspaces can exceed them. Restore and clear are intended for a single
local user with other workspace sessions closed, not concurrent collaboration.

All model inference uses `ollama.chat()` on `127.0.0.1:11434`; proxy/remote host
configuration is ignored. Prompts treat imported messages as untrusted data.
No original text, full prompts or responses are logged. Model-call logs contain
allowlisted stage/batch/error/size/timing metadata only and rotate at 2 MB.
Preview neutralizes HTML and remote images. No cloud fallback or external upload.
No new third-party dependency is required for persistence.

## Import compatibility and security

ZIP, single JSON and multiple JSON inputs are detected by actual structure.
ChatGPT mappings follow the active branch rather than combining alternatives.
Claude conversations prefer visible text blocks, normalize human/assistant, and
exclude thinking/tool blocks. Claude saved memories remain unverified AI context.
Account information, Project metadata, attachments and unsupported formats are
excluded with reasons. Missing timestamps/IDs are not invented.

Existing parser limits are unchanged: 100 MB selection/uncompressed total,
20 MB per JSON/member, 1,000 ZIP entries, 200:1 compression ratio, 100,000 excerpts
and 100,000 characters per individual visible record. Traversal, unsafe paths,
links, encryption, unsupported compression, split/ZIP64 archives, duplicate
member paths, corrupt archives and oversized records are rejected/reported.
Archives are inspected in memory, never blindly extracted.

## Extraction limits and diagnostics

Retrieval searches the entire selected corpus, independently of the context
budget. The default model evidence budget is 24,000 serialized UTF-8 bytes,
adjustable from 8,000 to 120,000. Selected evidence is processed in sequential
small batches; omissions due to context budget are reported. Context remains
16,384 tokens; timeout is 120 seconds. Operational failures identify stage/batch,
exception class, HTTP status and diagnostic ID. Logs are stored in the local
workspace `logs/` directory. Full-corpus search does not mean the model reads
every matching record; inspect the coverage report before relying on a draft.

The original grounded extraction/retrieval/consolidation engine is retained.
Automated evidence checks do not prove semantic accuracy. AI suggestions remain
suggestions, saved-memory summaries remain unverified, and questions do not
become mastery. Later updates/negations/technical identifiers remain distinct.
Some paraphrased duplication, weak bilingual prose and untranslated headings can
remain with a small local model. Human review is required before exporting a
personal profile to another AI; this version only downloads files.

## Verification

From `memory-scout-mvp/`:

```bash
.venv/bin/python -B -m unittest discover -s tests -p 'test_*.py' -v
.venv/bin/python -B tests/verify_local.py
.venv/bin/python -B tests/verify_imports_local.py
.venv/bin/python -B tests/verify_multilingual_local.py
.venv/bin/python -B tests/verify_workspace_local.py
```

All UI tests use isolated temporary workspaces and fictional exports. Unit tests
inject bad model responses only to test error handling; live scripts use real
Ollama and native Streamlit widgets with no inference mocks. Download tests
observe actual Streamlit download payloads; OS save dialogs are not automated.
See [BASELINE_STATUS.md](BASELINE_STATUS.md) for current measured results,
known failures and verification limitations. This is a development handoff,
not a final semantic-quality acceptance. See [TEAM_HANDOFF.md](TEAM_HANDOFF.md)
for ownership boundaries and the next acceptance checks.

## Dark workspace UI verification

The current UI was inspected in actual Chrome. Presentation checks do not prove
model-output quality; see [BASELINE_STATUS.md](BASELINE_STATUS.md). Historical
UI screenshots and intermediate acceptance reports are excluded from this
development baseline.

The extraction request now has a large central editor (440 px control height).
The Inspector collapses when starting an extraction; source/import configuration
is collapsed beneath the editor. Sources display the retained archive's directory
tree, including names of ignored files, without opening JSON bodies. Turn on
**Inspect original records** only when you want to inspect parsed evidence.

Extraction setup is grouped as **01 Extraction request → 02 Sources → 03 Local
model → 04 Run extraction**. Sources and model settings retain their selected
configuration summaries even when collapsed. **Extract information** is the last
action below all configuration and workspace options.

The four extraction sections now use one shared native disclosure pattern. Click
the triangle or title row to open/close **01 Extraction request**, **02 Sources**,
**03 Local model**, or **04 Run extraction**. Request and Run start open; Sources
and Model start closed. Configuration summaries stay visible when closed, and
there is no duplicated Sources/import header. All four use identical compact
34 px headers and restrained cool-toned accent lines.

Current theme: near-black `#050A06`, dark-green panels `#0A160E`, neon-green
interactions `#00E640` and `#00FF41`, pale-green text and monospace controls.
The four-section structure, workspace panels and all extraction/storage features
are unchanged. Error/removal states retain red for recognizability.

All UI controls now use square corners (`baseRadius`/`buttonRadius`: `none`),
including inputs, buttons, upload areas, chips, switches, menus and dialogs.
The Matrix black/green palette and layout are retained.

Selected items and focused controls now use a thin neon-green outline on a dark
surface, rather than solid-green fills. This applies to navigation, New extraction,
document tabs, tree nodes and form controls. Disclosure arrows remain `#00FF41`.
Ordinary information messages use the same dark-green palette (not Streamlit's
default blue); error messages retain their error color.
