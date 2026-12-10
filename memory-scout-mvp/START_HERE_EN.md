# Memory Scout — Start Here

**Jeen, Ye, Lanyi and Judy: this is your shared starting page.**
You can read this page directly in GitHub. You do not need to download an
individual `.py` file to read your task. GitHub shows the project; the application
runs on your own computer after setup.

## 1. Click your name

| Team member | Open your task | Personal branch |
| --- | --- | --- |
| Jeen | [Evidence review and result explanations](docs/tasks/jeen.md) | `phase3/jeen-evidence` |
| Ye | [Fact extraction and source verification](docs/tasks/ye.md) | `phase3/ye-facts` |
| Lanyi | [Full-corpus retrieval and evidence selection](docs/tasks/lanyi.md) | `phase3/lanyi-retrieval` |
| Judy | [Memory consolidation and document writing](docs/tasks/judy.md) | `phase3/judy-synthesis` |

Your task page lists exactly which files/functions to open, what to improve,
which tests to start with, and what to submit. Kai handles integration.

![English wireframe: GitHub guide, VS Code project, local app, then a pull request targeting Phase 3](docs/team/start-here-wireframe.png)

## 2. Get a fresh local copy

You need Git, Python, VS Code and the local Ollama application installed.
If a command is not found, send Kai the command and error message; never send
passwords or private chat archives. The baseline was tested with Python 3.14.

1. Open **VS Code**.
2. Choose **Terminal → New Terminal**. This is the command area, not the editor.
3. Run these commands one line at a time:

```bash
git clone --branch phase3-memory-scout-mvp --single-branch https://github.com/zehao-ge/litscout-phase2.git memory-scout-phase3
cd memory-scout-phase3
```

This creates a new folder named `memory-scout-phase3`; it does not replace an
older Phase 2 checkout. If that folder already exists, do not delete it or reset
it. Ask Kai to check its branch and local changes before reusing it.

4. In VS Code, choose **File → Open Folder…** and select the newly created
   **memory-scout-phase3** folder. If asked whether to trust it, verify it is this
   team's repository before accepting.
5. The **Explorer** is the file tree on the left. Expand **memory-scout-mvp**.
   Click **START_HERE_EN.md** to read these instructions locally. Open Markdown
   Preview from the editor toolbar if you prefer a formatted view.
6. Open **Terminal → New Terminal** in this folder. Create **only your own branch**:

| You are | Run this command from `memory-scout-phase3/` |
| --- | --- |
| Jeen | `git switch -c phase3/jeen-evidence` |
| Ye | `git switch -c phase3/ye-facts` |
| Lanyi | `git switch -c phase3/lanyi-retrieval` |
| Judy | `git switch -c phase3/judy-synthesis` |

Verify with `git branch --show-current`. It should print your personal branch.
If the branch already exists, stop and check its state rather than recreating it.

## 3. Install and launch

First enter the application directory:

```bash
cd memory-scout-mvp
```

**macOS / Linux terminal:**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

**Windows PowerShell:**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Open the **Ollama application** on your computer. In the terminal, run:

```bash
ollama list
```

If `llama3.2` / `llama3.2:latest` is missing, download it explicitly:

```bash
ollama pull llama3.2
```

Then start Memory Scout using your operating system's command:

| System | Run from `memory-scout-mvp/` |
| --- | --- |
| macOS / Linux | `.venv/bin/python run.py` |
| Windows PowerShell | `.\.venv\Scripts\python.exe run.py` |

Open **http://127.0.0.1:8502** in your browser. This address opens **your own local
app**, not Kai's computer. Keep the server terminal open. Use a second terminal
for Git/tests; press **Ctrl+C** in the server terminal when you want to stop it.

## 4. Try the existing workflow before changing code

1. Go to **Overview** and click **Load sample data**. This explicitly imports
   fictional learning/project history into your local workspace.
2. Click **New extraction**. Open **01 Extraction request** if it is collapsed.
3. Enter: **“Reconstruct my Python learning progress, the expense-tracker
   project, unresolved problems and next goals. Distinguish AI suggestions from
   work I actually completed.”**
4. Check **02 Sources** and **03 Local model**, then open **04 Run extraction**
   and click **Extract information**. Local model processing can take several
   minutes. If it fails, record the reported stage/error; do not claim success.
5. Read the draft. Toggle **Inspector** to review evidence on a wide window.
6. Edit the document, apply the edits, save it to **Memory Library**, and try
   Markdown/JSON export. Confirm the downloaded text includes your edits.

Use only fictional sample/fixture data for development. Keep the workspace
outside the repository; the default is `~/.memory_scout/`.

## 5. Open the file assigned to you

In the VS Code Explorer, expand **memory-scout-mvp** and click the file named on
your task page. To jump directly to a function, use **Edit → Find** and search
for `def function_name(`. You are editing the local file; reading it on GitHub
does not change your local copy.

![English ownership diagram: Lanyi retrieves, Ye verifies facts, Judy writes the memory document, Jeen exposes evidence, and Kai integrates](docs/team/team-ownership.png)

Ye and Judy share `memory_pipeline.py`, but own different functions. Avoid
whole-file rewrites and coordinate shared helper changes before editing them.
See [TEAM_HANDOFF.md](TEAM_HANDOFF.md) for the full interface contract.

## 6. Test your change

Run from `memory-scout-mvp/` in a second terminal. The server can stay open.

**macOS / Linux:**

```bash
.venv/bin/python -B -m unittest discover -s tests -p 'test_*.py' -v
.venv/bin/python -B -u tests/verify_workspace_local.py
```

**Windows PowerShell:**

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p 'test_*.py' -v
.\.venv\Scripts\python.exe -B -u tests/verify_workspace_local.py
```

The first command is the regression suite. The second uses **real local Ollama**
and a disposable fictional workspace, and may take several minutes. Run live
scripts sequentially. At baseline, the 83 regressions passed but the most recent
live workspace test failed because the output omitted imported-memory facts.
See [BASELINE_STATUS.md](BASELINE_STATUS.md); a failure is not automatically a
setup mistake. Preserve the assertions and report the actual result.

## 7. Send your work for review

1. In the terminal, inspect `git status` and `git diff`.
2. Stage **only your changed implementation and test files**. For example,
   Lanyi could run `git add retrieval.py tests/test_lanyi_retrieval.py` from
   `memory-scout-mvp/` if both files were intentionally changed/created.
   Do not copy this example for a file you have not created. Do not use `git add .`.
3. Check `git diff --cached --stat`, then commit with a clear message:

```bash
git commit -m "Describe your specific Memory Scout improvement"
```

4. Push your personal branch, using the exact command for your name:

| You are | Push command |
| --- | --- |
| Jeen | `git push -u origin phase3/jeen-evidence` |
| Ye | `git push -u origin phase3/ye-facts` |
| Lanyi | `git push -u origin phase3/lanyi-retrieval` |
| Judy | `git push -u origin phase3/judy-synthesis` |

5. In GitHub, choose **Pull requests → New pull request**. Set:
   **base = `phase3-memory-scout-mvp`**, **compare = your personal branch**.
   A pull request asks Kai to review your changes; it does not merge them by itself.
6. Include the problem, changed files/functions, exact test commands/results,
   a fictional before/after example, and remaining limitations. Tell Kai the PR
   link. If GitHub reports missing write access or conflicts, send Kai the error
   rather than force-pushing or merging into a different branch.

`main` remains the Phase 2 version. Do not modify Phase 2 modules, upload personal
archives/databases/generated memories, weaken tests, or merge the PR yourself.
