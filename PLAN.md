# LitScout build plan

What we need to build so that `python3 main.py data/request.json` reads one research question (plus optional recommended papers) and prints the five best arXiv papers, with a check of each recommended paper.

File names for code not yet written are suggestions. The full specification, with examples and an arXiv API guide, is in `LitScout_Software_Specification.docx`.

## Progress

Checked against the code on 4 December 2026 (commit `5c4a229`, "Integrate LitScout pipeline"), and run end to end on the README's example. See "Code review" and "Execution time" near the end.

| Part | State |
|---|---|
| arXiv lookup and search (`llm/arxiv_api.py`) | Done and tested against arXiv |
| Screening for any topic (`llm/screener.py`) | Done |
| Ranking (`llm/rank.py`) | Done in commit `5c4a229`: the four fixes are made |
| Summary and plain-English explanation | Done earlier; use as is |
| Search queries for any topic (`llm/search.py`) | Done in commit `5c4a229`: works for any topic, with `fallback_query` if the LLM fails |
| Details (`llm/details.py`) | Done |
| Clean up the question (`llm/clarifier.py`) | Done in commit `5c4a229`. Has no test block yet |
| Check recommended papers (`llm/verifier.py`) | Done. `main.py` screens each real paper and sets `real_fits` or `real_not_fit` |
| Run everything and print the report (`main.py`) | Written in commit `5c4a229` and works. **Does not read the JSON request file yet**: it asks for the question and DOIs by typing |
| Second copy of the pipeline (`main_adjust.py`) | Added in commit `5c4a229`. Differs from `main.py` in its search settings. Keep one of the two |
| Package list (`requirements.txt`) | **To fix first.** Installing from it breaks the program (see "Code review", row 1) |

## Flow

What `run(question, user_entries)` in `main.py` does today:

1. *(Missing)* `load_request` reads the input file. Today `main()` asks for the question and the DOIs instead.
2. `clarify_question` cleans the question and writes the screening criteria. `build_queries` makes 3 to 5 search queries from the cleaned question; if it fails, `fallback_query` makes one query from the question's words without the LLM.
3. `check_citation` checks each recommended paper with arXiv. Each real paper is screened, and becomes `real_fits` or `real_not_fit`.
4. `find_papers` searches arXiv and `screen` checks each paper found, **stopping as soon as 5 papers fit** (recommended papers that fit count too). Round 1 takes up to 3 papers per query and 12 in all. If fewer than 5 fit, up to 2 more rounds with wider queries (`broaden_queries`) add up to 3 papers each, and at most 18 papers from the search are screened in all.
5. `grade_papers` gives each paper that fits a grade from 0 to 100, from its abstract. The papers are sorted by grade.
6. `extract` and `summarize` run on the top 5 only.
7. `explain` runs on the top 5.
8. `format_report` builds the text that `main()` prints.

## Files

| File | State | Functions |
|---|---|---|
| `main.py` | Written; needs `load_request` | `run`, `format_report`, `main`, `broaden_queries`, and helpers whose names start with `_` |
| `main_adjust.py` | Second copy of `main.py`; keep one | Same functions as `main.py` |
| `llm/clarifier.py` | Done | `clarify_question` |
| `llm/arxiv_api.py` | Done | `parse_arxiv_id`, `fetch_paper`, `search_arxiv`, `search_by_title`, `find_papers`, `title_match` |
| `llm/verifier.py` | Done | `check_citation` |
| `llm/rank.py` | Done | `grade_papers`, `rank_papers`, `grade_multiple_aspects` (not used) |
| `llm/search.py` | Done | `build_queries`, `fallback_query` |
| `llm/screener.py` | Done | `screen` |
| `llm/details.py` | Done | `extract` |
| `llm/summarizer.py` | Use as is | `summarize` |
| `llm/explainer.py` | Use as is | `explain` |
| `llm/utils.py` | Do not change | `split_sentences`, `read_json` |

Commit `5c4a229` also deleted the empty file `llm/__init__.py`. Imports such as `from llm.screener import screen` still work without it, as the end-to-end run showed.

## Shared data

All are plain dicts.

- **Paper**: `arxiv_id`, `title`, `abstract`, `link`, `paper_text`, `source` (`"user"` or `"search"`). Later steps add `screening`, `details`, `summary`, `grade`, `reason`, `rank`, `explanation`, `quote`.
- **`paper_text`**: the abstract with one numbered sentence per line: `"[S1] ...\n[S2] ..."`. Every LLM function takes this.
- **CitationCheck**: `doi`, `status`, `message`, `mismatches`, `paper`, `rank`. `status` is `real_fits`, `real_not_fit`, `broken`, or `unchecked` (arXiv could not be reached).
- **Report**: `original_question`, `clarified_question`, `is_clear`, `note`, `queries`, `citation_checks`, `ranking`, `warnings`.

## Functions

### `main.py` (written; one function to add)

| Function | Input | Output |
|---|---|---|
| `run(question, user_entries=None)` | The question as spoken; a list of recommended papers (DOI strings or dicts) | Report. One failing step adds a line to `warnings` instead of stopping the run. |
| `format_report(report)` | Report | The text to print: question, one block per recommended paper, top 5 papers with "Why read it", key details, summary, quote and plain-English explanation |
| `main()` | Nothing; asks for a question, then one DOI per line until `finish` | Prints the report, then asks for the next question |
| `load_request(path)` *(to write)* | Path to the JSON input file | List of `{"question": str, "papers": [...]}`. `papers` may be missing, and each item may be a DOI string or a dict with `doi`, `title`, `abstract`. |

`main()` should take the file path from the command line: `python3 main.py request.json` runs `run(request["question"], request.get("papers", []))` for each request in the file and prints each report. With no path, it can keep asking by typing as it does now.

### `llm/clarifier.py` (done)

| Function | Input | Output |
|---|---|---|
| `clarify_question(question)` | The spoken question, filler words included | `{"is_clear": bool, "clarified_question": str, "note": str, "criteria": str}`. `criteria` says which papers to include and exclude; `screen` uses it. Raises `ValueError` after 3 failed tries; `run` then uses the question as given. |

### `llm/arxiv_api.py` (done)

No LLM. Uses only `urllib` and `xml.etree.ElementTree`. Wait 3 seconds between requests to arXiv.

| Function | Input | Output |
|---|---|---|
| `parse_arxiv_id(reference)` | A DOI such as `"10.48550/arXiv.1706.03762"` | `"1706.03762"`, or `None` if it holds no arXiv ID |
| `fetch_paper(arxiv_id)` | `"1706.03762"` | Paper, or `None` if arXiv has no such paper |
| `search_arxiv(query, max_results=10)` | `"snow vehicle detection"`, or `"snow vehicle OR rain lidar"` (see OR search below) | List of Paper, best match first |
| `search_by_title(title, max_results=5)` | A paper's title, or most of it | List of Paper, closest title first |
| `title_match(title_a, title_b)` | Two titles | A number from 0 (nothing in common) to 1 (the same) |
| `find_papers(queries, exclude_ids, max_per_query=5, max_total=5)` | List of queries; set of arXiv IDs we already have | List of Paper with no repeats, `source` = `"search"` |

Commit `e8ec399` lowered the defaults of `find_papers` from 10 and 30 to 5 and 5. `main.py` passes its own numbers, so this does not change the pipeline.

`fetch_paper`, `search_arxiv` and `search_by_title` raise `ConnectionError` if arXiv cannot be reached after 3 tries. `search_arxiv` and `search_by_title` raise `ValueError` if arXiv refuses the search itself; the message gives arXiv's reason. `fetch_paper` returns `None` for an ID arXiv refuses. `find_papers` skips a query that fails either way.

**Keyword search and OR.** In a keyword query, words separated by spaces must all appear in a paper (in its title, abstract or author list). Very common words (`the`, `of`, `in`, a small-letter `or`, ...; the list is `COMMON_WORDS`) are left out, because they make arXiv find far fewer papers: `object detection in the snow` is sent as `all:object AND all:detection AND all:snow`. The word `OR`, in capitals, splits the query into separate sets of keywords, and a paper only needs to match one set:

| Query | Sent to arXiv | Finds papers that have |
|---|---|---|
| `snow vehicle` | `all:snow AND all:vehicle` | both words |
| `snow vehicle OR rain lidar` | `(all:snow AND all:vehicle) OR (all:rain AND all:lidar)` | both of the first two words, or both of the last two |
| `fog OR haze OR smoke` | `(all:fog) OR (all:haze) OR (all:smoke)` | any one of the three words |

- Only `OR` in capitals splits the query. The "or" inside a word such as "ORCA" does not count.
- An `OR` with no keywords on one side, as in `OR snow`, is ignored.
- There is no way to combine one shared word with alternatives. For "snow" with either "vehicle" or "car", repeat the shared word: `snow vehicle OR snow car`.
- The whole query is still one request to arXiv. `find_papers` uses `search_arxiv`, so the queries passed to it can use `OR` too.

The file follows arXiv's rules: at most one request every 3 seconds, at most 2000 papers per request, and the same request is never sent twice while the program runs (the first answer is saved and reused). A failed request is tried up to 3 times. When arXiv says it is busy (error 429 or 503), the next try waits as long as arXiv asks, or 20 seconds if it does not say; if arXiv asks for more than 60 seconds, the program gives up at once.

### `llm/verifier.py` (done)

No LLM. Test it with `python3 llm/verifier.py`, which checks the papers in `data/verifier_test.json`.

| Function | Input | Output |
|---|---|---|
| `check_citation(entry)` | One item from `papers`: a DOI string, or a dict with some of `doi`, `title`, `abstract` | CitationCheck with `status` = `real`, `broken` or `unchecked`. `paper` is arXiv's paper with `source` = `"user"` when the status is `real`. Never raises. |

How it decides, in the file's own words: "If a DOI is given, the DOI decides. A wrong title on a real DOI is only a mismatch." With no DOI, the title must match an arXiv title exactly once capital letters, accents, punctuation and spaces are ignored.

The function does not take the question, so it does not screen. `_verify_and_screen` in `main.py` does that step: for each check with status `real`, it screens the paper and sets the status to `real_fits` (decision `include`) or `real_not_fit` (decision `exclude`, with the screener's `reason` added to `message`).

### `llm/rank.py` (done)

| Function | Input | Output |
|---|---|---|
| `grade_papers(question, paper_list, Grading_Aspect)` | The clarified question; a list of Paper dicts; the name of the key to grade on, normally `"paper_text"` | A dict keyed by the paper's position in the list, starting at 1: `{1: {"grade": 84, "reason": "..."}, 2: {...}}`. `grade` is a whole number from 0 to 100. A paper the LLM could not grade is left out. |
| `rank_papers(grades_dict)` | The output of `grade_papers` | The same dict, highest grade first |

`_rank_papers` in `main.py` copies each `grade` and `reason` back onto its Paper, gives a paper that could not be graded the grade 0, and sorts by grade (a recommended paper comes first when grades are equal). The `reason` is what the report shows as "Why read it"; the quote from `explain` backs it up with a sentence from the abstract.

## The five original tools

| Function | Input | Output | State |
|---|---|---|---|
| `build_queries(research_question)` | The clarified question | List of 3 to 5 queries of 2 to 5 lowercase words | Done in commit `5c4a229`: one prompt for any topic. It asks for 4 queries and accepts 3 to 5. |
| `screen(paper_text, research_question, criteria)` | Numbered abstract; question; criteria | `{"decision": "include" or "exclude", "reason": str}` | Done |
| `extract(paper_text)` | Numbered abstract | `{"task": {"value": str, "quote": str}, "data": {...}, "method": {...}, "results": {...}}` | Done in commit `0ec47e6`: the LLM gives a sentence label such as `S3`, the code looks the sentence up, and every failure becomes `ValueError`. |
| `summarize(paper_text)` | Numbered abstract | `"- point [S1]\n- point [S2]\n- point [S3]"` | Done |
| `explain(paper_text, audience)` | Numbered abstract; `"a new student in a research lab"` | `{"explanation": str, "quote": str}` | Done; see "Code review", row 8 |

## How to test each part

Before any test:

- Run every command from the project folder (the one that holds `main.py`).
- Ollama must be running with the model installed: `ollama pull llama3.2` (once).
- The Python package `ollama` must be version 0.4 or newer: check with `python3 -m pip show ollama`. Do not run `pip install -r requirements.txt` until it is fixed (see "Code review", row 1). To repair a computer where it was run: `python3 -m pip install "ollama>=0.4"`.
- Tests that use arXiv API need the internet. On a Mac, do the one-time setup below first.
- The LLM does not give the same words every time. Check the shape of the answer and whether it makes sense, not the exact wording. Run a test twice before deciding it works.

### Mac setup for arXiv (once per computer)

Python installed from python.org on a Mac cannot make secure connections until its certificates are installed. Without this, every request to arXiv fails with "certificate verify failed". Python installed with Homebrew or Anaconda does not need this step. arXiv itself needs no account, key or password.

1. Find your Python version: `python3 --version` (for example `Python 3.15.0`).
2. Install the certificates. In Terminal, with your own version number in place of `3.15`:

   ```bash
   "/Applications/Python 3.15/Install Certificates.command"
   ```

   Or double-click `Install Certificates.command` in Finder under Applications, in the Python 3.x folder.
3. Check it worked. From the project folder run `python3 llm/arxiv_api.py`, type `1`, then `1706.03762`. You should see "Attention Is All You Need".

If step 3 fails:

| The error says | Cause | Fix |
|---|---|---|
| `certificate verify failed` | Step 2 was not done for the Python that is running | Do step 2. If it still fails, the version in step 1 is different from the folder you used. |
| `nodename nor servname provided` or `Network is unreachable` | No internet connection | Reconnect, or switch network |
| `timed out`, `HTTP Error 503` | arXiv is slow or busy | Wait a minute and try again |
| `too many requests` or `HTTP Error 429` | arXiv counts requests per network address and is turning this one away | Wait a few minutes before running the file again; each run while blocked keeps the block going. If it happens every time, the network may be shared with many people (university Wi-Fi, a VPN, iCloud Private Relay): turn off the VPN or Private Relay, or try another network such as a phone hotspot. |

### Parts that exist

| Part | Command | What to type | What you should see |
|---|---|---|---|
| Look up a paper | `python3 llm/arxiv_api.py` | `1`, then `10.48550/arXiv.1706.03762` | A dict with the title "Attention Is All You Need" |
| Broken DOI | `python3 llm/arxiv_api.py` | `1`, then `10.48550/arXiv.2101.99999` | "No paper exists with the ID 2101.99999." |
| Not an arXiv DOI | `python3 llm/arxiv_api.py` | `1`, then `10.1000/xyz123` | "This is not an arXiv DOI." |
| arXiv unreachable | `python3 llm/arxiv_api.py` with Wi-Fi off | `1`, then `1706.03762` | After a few seconds, an error that says "arXiv could not be reached". It must not say the paper does not exist. |
| Search by title | `python3 llm/arxiv_api.py` | `2`, then `attention is all you need` | `1706.03762` on the first line with a match of `1.0` |
| Search by keywords | `python3 llm/arxiv_api.py` | `3`, then `snow vehicle detection` | Up to five lines, each an arXiv ID and a title about the topic |
| Search by keywords with OR | `python3 llm/arxiv_api.py` | `3`, then `snow vehicle OR rain lidar` | Up to five lines. Each title is about snow and vehicles, or about rain and lidar (the words can also be in the abstract). |
| Common words in keywords | `python3 llm/arxiv_api.py` | `3`, then `object detection in the snow` | Up to five lines about detecting objects in snow or bad weather. (Before common words were left out, this found almost nothing.) |
| Wrong menu choice | `python3 llm/arxiv_api.py` | `4`, or just Enter | "Please type 1, 2 or 3." and no request to arXiv |
| Clean up the question | `python3 -c "from llm.clarifier import clarify_question as c; print(c('umm so like, how do self-driving cars, you know, see the road when it snows?'))"` (the file has no test block) | Nothing | `clarified_question` without filler words and with no new topic, and a non-empty `criteria`. Try a vague question too ("uh, what about AI and, like, health stuff?"): `is_clear` should be `False` and `note` should say what was unclear. |
| Screening | `python3 llm/screener.py` | A short abstract, a question, and criteria (or press Enter) | `{'decision': 'include' or 'exclude', 'reason': '...'}`. Try one abstract that fits the question and one that clearly does not. |
| Screening, scored | `python3 score.py screener` | Nothing | A pass or fail for each of the 40 test papers and a total. The total should not drop after a change to the prompt. |
| Search queries | `python3 llm/search.py` | A question about driving in snow, then questions on two other topics, such as "How is machine learning used to find new antibiotics?" | 3 to 5 queries of 2 to 5 words about the question asked, with no weather words unless the question had them |
| Details | `python3 llm/details.py` | Nothing | A dict with `task`, `data`, `method`, `results`; every `quote` is a sentence of the sample paper |
| Summary | `python3 llm/summarizer.py` | Nothing | Three lines, each ending in `[S1]`, `[S2]` or `[S3]` |
| Explanation | `python3 llm/explainer.py` | Nothing | A dict with a plain `explanation` and a `quote` copied from the sample abstract |
| Ranking | `python3 llm/rank.py` | Nothing | A grade and a reason for one sample paper about predicting antimicrobial peptides; the grade should be high (70 or more) |
| Check recommended papers | `python3 llm/verifier.py` | Nothing | One CitationCheck per paper in `data/verifier_test.json`. `10.48550/arXiv.2008.05402` and `10.48550/arXiv.1706.03762` are `real`; `10.48550/arXiv.2101.99999` and `10.1109/5.771073` (not arXiv) are `broken`; the paper with the abstract "We study whales." is `real` with an abstract mismatch. (Run on 4 December 2026: all 17 entries gave these statuses.) With Wi-Fi off, every DOI is `unchecked`, never `broken`. |

`python3 score.py details`, `summarizer`, `search` and `explainer` work the same way as `python3 score.py screener`. Their test papers are all about driving in bad weather, so they show that a change did not break the original topic. They do not show that a tool works for other topics.

### Parts still to write

| Part | Try this | It works when |
|---|---|---|
| `load_request` | The README example file; a file with no `papers` key; a file with no `question`; a file that is not JSON | The first two return a request with `papers` as a list. The last two stop with a clear `ValueError`. |

### The whole program

Until `load_request` is written: run `python3 main.py`, type the question, then each DOI on its own line, then `finish`. A recommended paper given as a dict (with `title` or `abstract`) cannot be typed this way.

Once it is written: make one input file of each kind the README says will be graded, in the README's format, and run `python3 main.py <file>` on each. Use topics other than driving for at least half of them.

| Kind of input | Example `papers` for the snow question | It passes when |
|---|---|---|
| No recommended papers (5 of the 10 graded questions) | `[]` | At least five papers are shown in order, and each is about the question |
| Recommended papers that are real and fit (3 of 10) | `["10.48550/arXiv.2008.05402"]` | As above. The paper is reported as real, with arXiv's title. It is in the top five, or the report says other papers ranked higher. |
| Recommended papers that do not fit, or broken DOIs (2 of 10) | `["10.48550/arXiv.1706.03762", {"doi": "10.48550/arXiv.2101.99999", "title": "A paper my advisor told me about"}]` | The first is reported as ignored, with the reason. The second is reported as broken, and its title is not shown anywhere. Five papers from the search are still ranked. |

Check these on every run:

- Open every arXiv link in the report. Each must lead to a real paper with the same title.
- Every sentence shown in quotation marks can be found, word for word, in that paper's abstract on arXiv.
- Read every "Why read it". None should say that the paper does not address the question (see "Code review", row 3).
- The run finishes. Note how long it takes (about 100 seconds on an M1 Pro; see "Execution time").

## Rules for all code

- Every LLM call uses `llama3.2` through `ollama`, asks for JSON, checks the answer, and retries up to 3 times before raising `ValueError`.
- Titles, abstracts and links come only from arXiv's reply, never from the LLM or the user's input.
- A failure on one paper must not stop the run: drop the paper or leave that part out.
- If arXiv cannot be reached, report the paper as "could not be checked", never as broken.

## Note: maths and special characters in titles and abstracts

arXiv stores maths as LaTeX, so the API returns text such as `modular $A_4$ symmetry` where the website shows "modular A₄ symmetry". Abstracts can also hold non-English letters such as `χ` and `ö`. Checked with paper `2612.02500` on 3 December 2026.

- **Storing:** no problem. JSON and Python strings hold any character. Always open files with `encoding="utf-8"` (`load_data` and `save_data` already do).
- **Do not clean it up.** Keep titles and abstracts exactly as arXiv sends them. Quotes we show must match the abstract word for word.
- **Searching:** not affected. `search_arxiv` drops punctuation from the query.
- **Comparing titles in `check_citation`:** a researcher will type "A4", not `$A_4$`. Simplify both titles before comparing, and only for the comparison: small letters, accents removed, everything except letters and digits replaced by a space. Then "A4", "A₄" and `$A_{4}$` all score 0.99 or more against arXiv's title, and an unrelated title scores about 0.2.

  This is already written: use `title_match(title_a, title_b)` from `llm/arxiv_api.py`.

- **LLM quotes:** `explain` needs its quote to appear word for word in the abstract. On maths-heavy abstracts the LLM may rewrite the LaTeX, so expect more retries and sometimes a paper shown without its plain-English explanation. `extract` and `summarize` point to a sentence label, so they are not affected.

## Code review (4 December 2026, commit `5c4a229`)

The whole program was run twice on the README's example question, with three recommended papers: `10.48550/arXiv.1706.03762`, `{"doi": "10.48550/arXiv.2101.99999", "title": "A paper my advisor told me about"}` and `10.48550/arXiv.2008.05402`.

- **With the packages from `requirements.txt` installed** (ollama 0.3.3): the run ended after 56 s with **no papers**. Every `screen` call failed with `'dict' object has no attribute 'response'`, all 17 papers found were skipped, and both real recommended papers were reported as `UNCHECKED`.
- **With ollama 0.6.5** in a fresh virtual environment, and nothing else installed: the run took 101 s. The statuses were right (`REAL_NOT_FIT`, `BROKEN`, `REAL_FITS`, with the screener's reason for the paper that does not fit), and 5 papers were ranked, `2008.05402` first.

What to fix, most serious first. Each person changes their own file.

| # | File | Problem | What happens | Fix |
|---|---|---|---|---|
| 1 | `requirements.txt` | It pins `ollama==0.3.3`. In that version the LLM's answer is a plain dict, but `screener.py`, `summarizer.py` and `explainer.py` read it as `output.response`. On 4 December at 11:10, `pip install -r requirements.txt` was run on this computer and replaced ollama 0.6.3 with 0.3.3. The file also lists about 40 packages the code never imports (Jupyter, pandas, numpy, pymupdf, `schema` ...). | No paper can be screened, so no paper is ranked: every graded question fails. Anyone who follows the usual setup step gets this. | Replace the whole file with one line: `ollama>=0.4`. The code imports nothing else outside Python itself (checked by running it in a fresh virtual environment with only that package). |
| 2 | `main.py` | Has no `load_request`, and `main()` never reads a file. The README says the grader "gives each question as a JSON file ... and runs your `main.py` on it". | `python3 main.py request.json` ignores the file and waits for typing. A recommended paper given as a dict (with a title or abstract) cannot be entered at all. | Add `load_request` and read the path from `sys.argv` (see "Functions"). |
| 3 | `main.py` | Screening stops as soon as 5 papers fit, so the ranking has exactly 5 papers to put in order and cannot leave out a weak one. | In the test run, the "Why read it" of papers 3, 4 and 5 said the paper does not address the question, for example: "The paper does not address the research question of how self-driving cars see the road when it snows." The README gives the point only when each paper "fits the question". | Keep screening until about 8 papers fit, or until all of round 1 is screened. Then leave out papers graded below 50 (the grading scale's "partially relevant" starts at 50) before taking the top 5. Measured cost: about 1 s per extra `screen` and 2.6 s per extra grade. |
| 4 | `main.py` | Wider search rounds add at most 3 papers each (`EXTRA_ROUND_TOTAL = 3`), but round 2 still sends one arXiv request per query. Round 1 takes only 3 papers per query (`MAX_PER_QUERY = 3`). | In the failed run, round 2 took 9 s to find 3 papers. If round 1 finds too few, at most 18 papers are ever screened. | Take more per query in round 1 (for example `MAX_PER_QUERY = 6`, 24 in all). An arXiv request takes the same time whether it returns 3 papers or 6, and early stopping means the extra papers are only screened when needed. |
| 5 | `main.py`, `main_adjust.py` | Two versions of the pipeline. `main_adjust.py` shows the elapsed time on each line, takes up to 10 or 20 papers per query, and screens every paper found (no stop at 5). | The grader runs `main.py`; a fix made in one file is easily missed in the other. | Keep `main.py`, copy over the elapsed-time display from `main_adjust.py`, and delete `main_adjust.py`. |
| 6 | `main.py` | When a real recommended paper cannot be screened, `_verify_and_screen` sets its status to `unchecked`. This plan uses `unchecked` to mean arXiv could not be reached. | In the failed run, two real papers were shown as `UNCHECKED`, as if arXiv could not find them. | Keep the status `real` and say in `message` that the paper could not be screened. |
| 7 | `main.py` | `_call_verifier` tries 4 function names and guesses the arguments with `inspect`, to cope with versions of `verifier.py` that no longer exist. | Works, but is 30 lines that are hard to explain in the code description. | Call `check_citation(entry)` directly. |
| 8 | `llm/explainer.py` | The quote must be copied character for character. | In the test run, 1 of 5 papers had no explanation ("no usable explanation after 3 tries"). | Ask for a sentence label, as `extract` and `summarize` do, and look the sentence up. |
| 9 | `llm/clarifier.py` | Marked the README question as unclear (`is_clear` false) only because of its filler words, although its own rules say "Filler words alone do not make a question unclear." It also has no `if __name__ == "__main__":` test block. | The report printed "Clarification note: Removed filler words and polite phrases to clarify the question." The cleaned question itself was right. | Minor. Add a test block; consider not printing the note when the cleaned question only lost filler words. |
| 10 | `llm/verifier.py` | `except Exception` catches every error, including mistakes in our own code, and reports them as `unchecked`. | A bug would look like a network problem. | Catch only `ConnectionError` and `ValueError`, the two errors `arxiv_api.py` raises. |
| 11 | `llm/details.py` | The final `except Exception` also turns "Ollama is not running" into "Extract failed after 3 attempts". | The real cause is only in the traceback. | Include the last error in the message, as `summarizer.py` does. |

Fixed since the review earlier on 4 December (commit `d4e9ee0`):

- `search.py` works for any topic, and `main.py` falls back to `fallback_query` if it fails.
- `clarifier.py` is written.
- `rank.py`: no `import schema`, the example runs only under `if __name__ == "__main__":`, `rank_papers` sorts on `grade`, and the grade is checked to be between 0 and 100.
- `main.py` joins all the tools, and a failure in one step becomes a warning instead of stopping the run.

What works well and should stay:

- `arxiv_api.py` keeps arXiv's rules in one place (`ask_arxiv`), never sends the same request twice, and tells "no such paper" apart from "arXiv could not be reached".
- `verifier.py` uses no LLM, so it cannot make up a title or a paper.
- `extract` and `summarize` ask for a sentence label and look up the sentence themselves, so their quotes always come from the abstract.
- `screener.py`, `clarifier.py`, `search.py` and `rank.py` use `temperature` 0, so the same input gets the same answer on each run.
- `main.py` grades papers before running `extract` and `summarize`, and runs those two on the top 5 only.
- `main.py` prints what it is doing at each step, so a slow step is easy to see.

## Execution time

### Whole run, measured

`main.py` at commit `5c4a229`, the README's example question with the three recommended papers above, on an Apple M1 Pro with `llama3.2` in Ollama 0.40 and ollama-python 0.6.5. One run; LLM times vary between runs.

| Step | Calls | Time |
|---|---|---|
| `clarify_question` (includes loading the model) | 1 LLM | 3 s |
| `build_queries` | 1 LLM | 2 s |
| Check and screen 3 recommended papers | 3 arXiv, 2 LLM | 8 s |
| `find_papers`, round 1, 4 queries | 4 arXiv | 10 s |
| `screen` until 5 papers fit (9 papers) | 9 LLM | 8 s |
| `grade_papers` on 5 papers | 5 LLM | 13 s |
| `extract` and `summarize` on the top 5 | 10 LLM | **41 s** |
| `explain` the top 5 | 5 LLM, plus retries | 16 s |
| **Total** | | **101 s** |

The estimate for the plan's earlier flow (screening 30 papers, then `extract` and `summarize` on every paper that fits) was about 5 minutes. Commit `5c4a229` made the three biggest savings from the list below: `extract` and `summarize` on the top 5 only, grading on the abstract only, and stopping early.

### Cost of each step, measured on its own

Same computer, with the sample papers in `data/cases.json`.

| Step | Time |
|---|---|
| Load the model into memory (first LLM call after Ollama has been idle about 5 minutes) | 3.0 s |
| `screen`, one paper | 0.8 to 2.3 s; about 1.1 s on average over 6 papers |
| `grade_papers`, one paper (from the whole run) | about 2.6 s |
| `extract`, one paper | 7.4 s |
| `summarize`, one paper | 4.9 s |
| `explain`, one paper | 4.1 s |
| `find_papers` with 3 queries (3 arXiv requests) | 6.8 s |
| The same 3 queries joined with `OR` (1 request) | 3.3 s |
| `fetch_paper` on 3 IDs, one request each | 8.0 s |
| The same 3 IDs in one request (`id_list` = `"1706.03762,2008.05402,1810.04805"`) | 3.4 s |
| 6 `screen` calls one after another | 6.8 s |
| The same 6 calls from 4 threads at once | 7.3 s (no gain: this Ollama runs one request at a time) |

### How to make it faster

| # | Change | State | Saving in the run above |
|---|---|---|---|
| 1 | Run `extract` and `summarize` on the top 5 only, after ranking | **Done** in `5c4a229` | About 2 minutes compared with the earlier flow |
| 2 | Grade on `paper_text` only (`grade_papers`, not `grade_multiple_aspects`) | **Done** | Would otherwise double the 13 s of grading |
| 3 | Screen in order and stop early | **Done**, but it stops at exactly 5; see "Code review", row 3 | Stopping at 8 would cost back about 10 to 15 s |
| 4 | Drop `extract` and `summarize` from the report | Team decision | 41 s, bringing a run to about 60 s. The README asks only for the title, the link and why to read each paper; "Why read it" and the quote from `explain` already cover that. |
| 5 | Look up all recommended papers in one arXiv request | To do, in `arxiv_api.py` | About 3 s per recommended paper after the first (the 3 papers above: about 9 s down to 4 s). arXiv leaves out an ID that does not exist but refuses the whole request if one ID is badly written, so fall back to one request per ID when it refuses. |
| 6 | Ask the LLM for a sentence label in `explain` ("Code review", row 8) | To do | Fewer retries, about 4 s each; the slowest `explain` above took 6 s and still failed |
| 7 | Send the queries as one request joined with `OR` | Team decision | About 7 s of the 10 s search. arXiv then sorts all results together, so one query's papers can push out another's. |
| 8 | Keep the model loaded (`keep_alive="30m"` in each `ollama.generate` call) | To do | 3 s per question when Ollama has been idle for about 5 minutes |
| 9 | Grade while screening, in one call | Team decision | Up to 13 s; changes `screener.py` and its score in `score.py` |
| 10 | Show the elapsed time on each progress line | Written in `main_adjust.py`, not in `main.py` | No saving; lets everyone check these numbers on their own computer |

Not worth doing: running several LLM calls at the same time. Ollama on this computer serves one request at a time, and 4 threads were slower than 1.

Not recommended: halving the number of papers found to save time. In the run above only 9 papers were screened before 5 fit, which took 8 s. Finding fewer papers saves little and makes it more likely that fewer than 5 fit.

## To decide as a team

- Which file is the program: `main.py` or `main_adjust.py`? Delete the other.
- Stop screening at 5 papers that fit, or screen more so the ranking can leave out weak papers ("Code review", row 3)?
- Keep `extract` and `summarize` in the report? Without them a run takes about 60 s instead of about 100 s.
- Ranking uses the abstract only. The expected workflow says to rank "using the extracted details and summaries". Do we pass those to `grade_papers` as well? (This would undo saving 1.)
- Show exactly 5 papers, or more?
- Should `screen` also give the grade, so that each paper needs one LLM call in place of two?
- Send all queries as one `OR` request to arXiv, or keep one request per query?
