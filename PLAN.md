# LitScout build plan

What we need to build so that `python3 main.py data/request.json` reads one research question (plus optional recommended papers) and prints the five best arXiv papers, with a check of each recommended paper.

File names for code not yet written are suggestions. The full specification, with examples and an arXiv API guide, is in `LitScout_Software_Specification.docx`.

## Progress

Checked against the code on 4 December 2026 (commit `e35f6a6`), and run end to end with `python3 main.py <file>` on two questions: the README's example and a question about antibiotics. See "Code review" and "Execution time" near the end.

| Part | State |
|---|---|
| arXiv lookup and search (`llm/arxiv_api.py`) | Done and tested against arXiv |
| Screening for any topic (`llm/screener.py`) | Done. Commit `aa5e889` asks for evidence of the question's task before including a paper |
| Ranking (`llm/rank.py`) | Done in commit `5c4a229`: the four fixes are made |
| Summary and plain-English explanation | Done. `explain` now asks the LLM for a sentence label (changed on 4 December, not committed yet; see "Why `explain` fails") |
| Search queries for any topic (`llm/search.py`) | Done in commit `5c4a229`: works for any topic, with `fallback_query` if the LLM fails |
| Details (`llm/details.py`) | Done |
| Clean up the question (`llm/clarifier.py`) | Done in commit `5c4a229`. Has no test block yet |
| Check recommended papers (`llm/verifier.py`) | Done. `main.py` screens each real paper and sets `real_fits` or `real_not_fit` |
| Run everything and print the report (`main.py`) | Works. Since commit `6df33ab`, `python3 main.py request.json` reads the README's JSON format; with no file it asks by typing. **The top 5 still includes papers whose "Why read it" says they do not answer the question** (see "Code review", row 1) |
| Second copy of the pipeline (`main_adjust.py`) | Added in commit `5c4a229`. Different search settings, and it cannot read a JSON file. Keep one of the two |
| Package list (`requirements.txt`) | Fixed in commit `e35f6a6`: one line, `ollama>=0.6`. **That commit is not pushed yet**, so GitHub still has the old file |

## Flow

What `run(question, user_entries)` in `main.py` does today:

1. `main()` reads the JSON file named on the command line with `_read_requests`, and calls `run` once for each request in it. (This plan called the reading function `load_request`; the code calls it `_read_requests`.)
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
| `main.py` | Done; see "Code review" | `run`, `format_report`, `main`, `broaden_queries`, `_read_requests`, and other helpers whose names start with `_` |
| `main_adjust.py` | Older copy of `main.py`; keep one | Same as `main.py`, without `_read_requests` |
| `test.json` | Added in commit `fb82011` | Three requests on the README question: a broken DOI with a title, a title with an empty DOI, and an empty DOI and title |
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

### `main.py` (done)

| Function | Input | Output |
|---|---|---|
| `run(question, user_entries=None)` | The question as spoken; a list of recommended papers (DOI strings or dicts) | Report. One failing step adds a line to `warnings` instead of stopping the run. |
| `format_report(report)` | Report | The text to print: question, one block per recommended paper, top 5 papers with "Why read it", key details, summary, quote and plain-English explanation |
| `_read_requests(filename)` | Path to the JSON input file | List of `{"question": str, "papers": [...]}`. A single request object is put in a list. `papers` may be missing; each item must be a DOI string or a dict. Raises `ValueError` for a file that is not JSON, an empty list, a missing question, or `papers` that is not a list. |
| `main()` | Optional: the path of a JSON file, from the command line | With a file: one report per request. With no file: asks for a question, then one DOI per line until `finish`. A bad file stops with a one-line error message. |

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
| `explain(paper_text, audience)` | Numbered abstract (an abstract without labels is numbered for it); `"a new student in a research lab"` | `{"explanation": str, "quote": str}`. The LLM gives the label of a sentence; the code copies that sentence as `quote`. | Done |

## How to test each part

Before any test:

- Run every command from the project folder (the one that holds `main.py`).
- Ollama must be running with the model installed: `ollama pull llama3.2` (once).
- The Python package `ollama` must be version 0.4 or newer: check with `python3 -m pip show ollama`. Once commit `e35f6a6` is pushed and pulled, `python3 -m pip install -r requirements.txt` installs the right version. With the old `requirements.txt` (`ollama==0.3.3`), every screening call fails and no paper is ranked; to repair that, run `python3 -m pip install "ollama>=0.6"`.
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

### Reading the request file

| Part | Try this | It works when |
|---|---|---|
| `_read_requests` through `main()` | `python3 main.py` with: the README example file; a file with no `papers` key; a file with no `question`; a file that is not JSON; a file name that does not exist | The first two run. The last three stop at once with one line naming the file and the problem, and no LLM call. |
| `test.json` | `python3 main.py test.json` | Three reports. `10.48550/arXiv.1706.03762` is `REAL_NOT_FIT` each time; the other paper is `BROKEN` each time, and "A paper my advisor told me about" does not appear in any report. (It does appear in a progress line; see "Code review", row 10.) |

### The whole program

Make one input file of each kind the README says will be graded, in the README's format, and run `python3 main.py <file>` on each. Use topics other than driving for at least half of them. One file can hold several requests; each gets its own report.

| Kind of input | Example `papers` for the snow question | It passes when |
|---|---|---|
| No recommended papers (5 of the 10 graded questions) | `[]` | At least five papers are shown in order, and each is about the question |
| Recommended papers that are real and fit (3 of 10) | `["10.48550/arXiv.2008.05402"]` | As above. The paper is reported as real, with arXiv's title. It is in the top five, or the report says other papers ranked higher. |
| Recommended papers that do not fit, or broken DOIs (2 of 10) | `["10.48550/arXiv.1706.03762", {"doi": "10.48550/arXiv.2101.99999", "title": "A paper my advisor told me about"}]` | The first is reported as ignored, with the reason. The second is reported as broken, and its title is not shown anywhere. Five papers from the search are still ranked. |

Check these on every run:

- Open every arXiv link in the report. Each must lead to a real paper with the same title.
- Every sentence shown in quotation marks can be found, word for word, in that paper's abstract on arXiv.
- Read every "Why read it". None should say that the paper does not address the question (see "Code review", row 1).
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

- **LLM quotes:** `explain`, `extract` and `summarize` all ask the LLM for a sentence label and copy the sentence in code, so maths, double quotes and backslashes cannot break their quotes. Before 4 December, `explain` asked the LLM to copy the sentence, and every try failed on a sentence with a double quote or a backslash (see "Why `explain` fails").

## Code review (4 December 2026, commit `e35f6a6`)

**First, push commit `e35f6a6`.** It fixes `requirements.txt`, but it is only on this computer. GitHub still has the old file, which pins `ollama==0.3.3`. In that version the LLM's answer is a plain dict, but `screener.py`, `summarizer.py` and `explainer.py` read it as `output.response`. Earlier today the old file was installed on this computer, and a run ended after 56 s with **no papers**: every `screen` call failed with `'dict' object has no attribute 'response'`. Anyone who clones from GitHub and installs from the file gets the same result. The code imports nothing outside Python itself except `ollama` (checked by running it in a fresh virtual environment with only that package).

The whole program was run with `python3 main.py <file>` on a file with two requests:

- The README's example question, with `10.48550/arXiv.1706.03762`, `{"doi": "10.48550/arXiv.2101.99999", "title": "A paper my advisor told me about"}` and `10.48550/arXiv.2008.05402`. The statuses were right: `REAL_NOT_FIT` (with the screener's reason), `BROKEN`, `REAL_FITS`. 5 papers were ranked, `2008.05402` first. 92 s.
- "uhh so how is, like, machine learning used to, you know, find new antibiotics?", with no recommended papers. The queries were about the question (for example "machine learning antibiotic discovery"), and 5 papers were ranked. 75 s. This is the first run on a topic other than driving.

What to fix, most serious first. Each person changes their own file.

| # | File | Problem | What happens | Fix |
|---|---|---|---|---|
| 1 | `main.py` | Screening stops as soon as 5 papers fit, so the ranking has exactly 5 papers to put in order and cannot leave out a weak one. "Why read it" shows the grader's `reason`, even when it is negative. Commit `aa5e889` made the screener stricter, but on the README question the same 5 papers were included as before. | **In both runs, papers 3, 4 and 5 had a "Why read it" saying the paper does not address the question**, for example "The paper does not address the research question of how self-driving cars see the road when it snows." The README gives the point only when each paper "fits the question". | Two parts. (a) No extra LLM calls: show the screener's reason for including the paper (`paper["screening"]["reason"]`) as "Why read it", or show it when the grade is below 50. (b) Keep screening until about 8 papers fit, or until all of round 1 is screened, and leave out papers graded below 50 (the grading scale's "partially relevant" starts at 50). Measured cost: about 1 s per extra `screen` and 2.6 s per extra grade. |
| 2 | `main.py` | Wider search rounds add at most 3 papers each (`EXTRA_ROUND_TOTAL = 3`), but round 2 still sends one arXiv request per query. Round 1 takes only 3 papers per query (`MAX_PER_QUERY = 3`). | In an earlier run, round 2 took 9 s to find 3 papers. If round 1 finds too few, at most 18 papers are ever screened, so fewer than 5 may fit. This matters more if row 1 (b) is done. | Take more per query in round 1 (for example `MAX_PER_QUERY = 6`, 24 in all). An arXiv request takes the same time whether it returns 3 papers or 6, and early stopping means the extra papers are only screened when needed. |
| 3 | `main.py`, `main_adjust.py` | Two versions of the pipeline. `main_adjust.py` shows the elapsed time on each line, takes up to 10 or 20 papers per query, screens every paper found (no stop at 5), and cannot read a JSON file. | The grader runs `main.py`; a fix made in one file is easily missed in the other. | Keep `main.py`, copy over the elapsed-time display from `main_adjust.py`, and delete `main_adjust.py`. |
| 4 | `main.py` | When a real recommended paper cannot be screened, `_verify_and_screen` sets its status to `unchecked`. This plan uses `unchecked` to mean arXiv could not be reached. | In the run with ollama 0.3.3, two real papers were shown as `UNCHECKED`, as if arXiv could not find them. | Keep the status `real` and say in `message` that the paper could not be screened. |
| 5 | `main.py` | `_call_verifier` tries 4 function names and guesses the arguments with `inspect`, to cope with versions of `verifier.py` that no longer exist. | Works, but is 30 lines that are hard to explain in the code description. | Call `check_citation(entry)` directly. |
| 6 | `llm/explainer.py` | **Fixed on 4 December, not committed yet.** The model had to copy its quote character for character inside a JSON string, and could not for a sentence with a double quote or a backslash. | Paper `2011.10753` had no explanation in both runs. | Now asks for a sentence label and copies the sentence in code. See "Why `explain` fails". |
| 7 | `llm/clarifier.py` | Marks a question as unclear only because of its filler words, although its own rules say "Filler words alone do not make a question unclear." It also has no `if __name__ == "__main__":` test block. | Happened on both questions. For the antibiotics question the report said "The question is unclear because it uses filler words like 'uhh', 'so', 'like', and 'you know', which make it hard to understand the topic and the researcher's goal", next to a correct cleaned question. | Add a test block. Consider not printing the note when the cleaned question only lost filler words. |
| 8 | `llm/verifier.py` | `except Exception` catches every error, including mistakes in our own code, and reports them as `unchecked`. | A bug would look like a network problem. | Catch only `ConnectionError` and `ValueError`, the two errors `arxiv_api.py` raises. |
| 9 | `llm/details.py` | The final `except Exception` also turns "Ollama is not running" into "Extract failed after 3 attempts". | The real cause is only in the traceback. | Include the last error in the message, as `summarizer.py` does. |
| 10 | `main.py` | When a recommended paper has an empty `doi` and a `title`, as in `test.json`, the progress line names it by the researcher's title: "Checking recommended citation 'A paper my advisor told me about' with arXiv...". | The report itself is right (`(no DOI) — BROKEN`, no title). Only the progress line shows a title that arXiv has not confirmed. | Minor. In `_entry_label`, show the DOI, or "(no DOI)". |

### Why `explain` fails

Tested on 4 December 2026 with `llama3.2`, calling `explain` and its prompt directly.

`explain` accepts an answer only if its `quote` appears word for word in the abstract (`quote in paper_text`). The model writes its answer as JSON, and in a JSON string a double quote must be written `\"` and a backslash `\\`. `llama3.2` does not do this. It changes the characters instead, so the quote no longer matches.

| Abstract | Tries that passed |
|---|---|
| `2011.10753`, which contains `"road rules"` | 0 of 3. The model wrote `road rules`, `'road rules'` and `“road rules”` (curly quotes). A 4th try stopped with an Ollama error: "prediction aborted, token repeat limit reached". |
| `2009.10282`, `2411.06009`, `2005.11248` (no quotes or backslashes) | 18 of 18 |
| A sample abstract from `data/cases.json`, as it is | 5 of 5 calls to `explain` |
| The same abstract with a word in double quotes added to each sentence | 0 of 5 (15 LLM calls) |
| The same abstract with `$x_{1}$` added to each sentence | 5 of 5 |
| The same abstract with `$\alpha_{1}$` added to each sentence | 0 of 5 |
| Test version that asks for a sentence label (`"S3"`) and copies the sentence in code, on the abstract with double quotes | 5 of 5, and every quote was a sentence of the abstract |
| The same test version on the abstract as it is | 5 of 5 |

Three more things made it worse before the fix:

- **The retry sends the same prompt again.** When the sentence has a double quote, every try fails the same way.
- **An Ollama error is not retried.** `explain` does not catch `ollama.ResponseError`, so the "token repeat limit" error ends `explain` at once, and `main.py` reports "Explanation failed".
- **`score.py explainer` cannot catch it.** None of the 10 papers in `data/cases.json` and `data/my_cases/` has a double quote, a `$` or a backslash. Add a few such abstracts to `data/my_cases/explainer.json`.

**Fixed on 4 December (not committed yet).** `explain` now works like `extract` and `summarize`: the model answers `{"sentence": "S3", "explanation": "..."}`, and the code copies sentence S3 from `paper_text` as `quote`. What `explain` returns is unchanged, so `main.py` and `score.py` needed no change. Also changed:

- An Ollama error (`ollama.ResponseError`) now counts as a failed try and is tried again.
- When all 3 tries fail, the error message gives the last problem, such as "the sentence label 'S9' is not in the paper".
- An abstract without `[S1]` labels is numbered first, with `split_sentences`, so `python3 llm/explainer.py` still works on its plain sample.

Results after the change:

| Test | Before | After |
|---|---|---|
| The sample abstract as it is | 5 of 5 | 5 of 5 |
| With a word in double quotes in each sentence | 0 of 5 | 5 of 5 |
| With `$\alpha_{1}$` in each sentence | 0 of 5 | 5 of 5 |
| `2011.10753` from arXiv | 0 of 3 tries | 5 of 5 |
| `python3 score.py explainer` | not measured | 40 of 40 |

Every quote was a sentence of its abstract, word for word. Still worth doing: add abstracts with double quotes and backslashes to `data/my_cases/explainer.json`, so that `score.py` checks this from now on.

Fixed since the last review (commit `5c4a229`):

- `main.py` reads the README's JSON format from a file named on the command line, checks the file before any LLM call, and runs every request in it (commit `6df33ab`).
- `requirements.txt` holds only `ollama>=0.6` (commit `e35f6a6`, not pushed yet).
- `test.json` gives three ready-made requests with unusual recommended papers (commit `fb82011`).

What works well and should stay:

- `arxiv_api.py` keeps arXiv's rules in one place (`ask_arxiv`), never sends the same request twice, and tells "no such paper" apart from "arXiv could not be reached".
- `verifier.py` uses no LLM, so it cannot make up a title or a paper.
- `extract` and `summarize` ask for a sentence label and look up the sentence themselves, so their quotes always come from the abstract.
- `screener.py`, `clarifier.py`, `search.py` and `rank.py` use `temperature` 0, so the same input gets the same answer on each run.
- `main.py` grades papers before running `extract` and `summarize`, and runs those two on the top 5 only.
- `main.py` prints what it is doing at each step, so a slow step is easy to see.

## Execution time

### Whole run, measured

`main.py` at commit `e35f6a6` on an Apple M1 Pro with `llama3.2` in Ollama 0.40 and ollama-python 0.6.5. One run each; LLM times vary between runs.

| Step | README question, 3 recommended papers | Antibiotics question, none |
|---|---|---|
| `clarify_question` (the first includes loading the model) | 4 s | 2 s |
| `build_queries` | 1 s | 0 s (under 1 s) |
| Check and screen the recommended papers (3 arXiv requests, 2 `screen` calls) | 8 s | none |
| `find_papers`, round 1, 4 queries (4 arXiv requests) | 10 s | 10 s |
| `screen` until 5 papers fit | 7 s (5 papers) | 8 s (5 papers) |
| `grade_papers`, then `extract`, `summarize` and `explain` on the top 5 (25 LLM calls) | 61 s | 55 s |
| **Total** | **92 s** | **75 s** |

The earlier run at commit `5c4a229` (101 s, same README request) split the last row into: grading 13 s, `extract` and `summarize` **41 s**, `explain` 16 s. The antibiotics question ran second in the same file, with the model already loaded.

The estimate for the plan's first flow (screening 30 papers, then `extract` and `summarize` on every paper that fits) was about 5 minutes. Commit `5c4a229` made the three biggest savings from the list below: `extract` and `summarize` on the top 5 only, grading on the abstract only, and stopping early.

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

| # | Change | State | Saving, from the measured runs |
|---|---|---|---|
| 1 | Run `extract` and `summarize` on the top 5 only, after ranking | **Done** in `5c4a229` | About 2 minutes compared with the earlier flow |
| 2 | Grade on `paper_text` only (`grade_papers`, not `grade_multiple_aspects`) | **Done** | Would otherwise double the 13 s of grading |
| 3 | Screen in order and stop early | **Done**, but it stops at exactly 5; see "Code review", row 1 | Stopping at 8 would cost back about 10 to 15 s |
| 4 | Drop `extract` and `summarize` from the report | Team decision | 41 s (measured at `5c4a229`), bringing a run to about 50 to 60 s. The README asks only for the title, the link and why to read each paper; "Why read it" and the quote from `explain` already cover that. |
| 5 | Look up all recommended papers in one arXiv request | To do, in `arxiv_api.py` | About 3 s per recommended paper after the first (the 3 papers in the README run: about 8 s down to 4 s). arXiv leaves out an ID that does not exist but refuses the whole request if one ID is badly written, so fall back to one request per ID when it refuses. |
| 6 | Ask the LLM for a sentence label in `explain` | **Done** (not committed yet) | About 12 s for each paper whose abstract has a double quote or a backslash (3 failed tries), and that paper now gets its explanation |
| 7 | Send the queries as one request joined with `OR` | Team decision | About 7 s of the 10 s search. arXiv then sorts all results together, so one query's papers can push out another's. |
| 8 | Keep the model loaded (`keep_alive="30m"` in each `ollama.generate` call) | To do | 3 s per question when Ollama has been idle for about 5 minutes |
| 9 | Grade while screening, in one call | Team decision | Up to 13 s; changes `screener.py` and its score in `score.py` |
| 10 | Show the elapsed time on each progress line | Written in `main_adjust.py`, not in `main.py` | No saving; lets everyone check these numbers on their own computer |

Not worth doing: running several LLM calls at the same time. Ollama on this computer serves one request at a time, and 4 threads were slower than 1.

Not recommended: halving the number of papers found to save time. In the test runs only 5 to 9 papers were screened before 5 fit, which took 7 to 8 s. Finding fewer papers saves little and makes it more likely that fewer than 5 fit.

## To decide as a team

- Which file is the program: `main.py` or `main_adjust.py`? Only `main.py` reads the JSON file. Delete the other.
- Stop screening at 5 papers that fit, or screen more so the ranking can leave out weak papers ("Code review", row 1)? In both test runs, 3 of the 5 papers shown had a "Why read it" saying they do not address the question.
- Keep `extract` and `summarize` in the report? Without them a run takes about 50 to 60 s instead of 75 to 100 s.
- Ranking uses the abstract only. The expected workflow says to rank "using the extracted details and summaries". Do we pass those to `grade_papers` as well? (This would undo saving 1.)
- Show exactly 5 papers, or more?
- Should `screen` also give the grade, so that each paper needs one LLM call in place of two?
- Send all queries as one `OR` request to arXiv, or keep one request per query?
