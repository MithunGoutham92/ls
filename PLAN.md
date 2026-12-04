# LitScout build plan

What we need to build so that `python3 main.py data/request.json` reads one research question (plus optional recommended papers) and prints the five best arXiv papers, with a check of each recommended paper.

File names for code not yet written are suggestions. The full specification, with examples and an arXiv API guide, is in `LitScout_Software_Specification.docx`.

## Progress

Checked against the code on 4 December 2026 (commit `d4e9ee0`). See "Code review" and "Execution time" near the end.

| Part | State |
|---|---|
| arXiv lookup and search (`llm/arxiv_api.py`) | Done and tested against arXiv |
| Screening for any topic (`llm/screener.py`) | Done. Commit `d4e9ee0` asks for explicit evidence in the abstract before including a paper. |
| Ranking (`llm/rank.py`) | Written; still cannot be imported. Four fixes needed (see below) |
| Summary and plain-English explanation | Done earlier; use as is |
| Search queries for any topic (`llm/search.py`) | To change. **Blocks every question that is not about rain, fog or snow** (see "Code review") |
| Details (`llm/details.py`) | Done in commit `0ec47e6`: only raises `ValueError` |
| Clean up the question (`llm/clarifier.py`) | To write |
| Check recommended papers (`llm/verifier.py`) | Written in commit `a367b14`. Says `real`, `broken` or `unchecked`; `run_pipeline` must still split `real` into `real_fits` and `real_not_fit` |
| Run everything and print the report (`main.py`) | To rewrite. Today it is still the interactive demo on `data/cases.json` |
| Package list (`requirements.txt`) | To fix (see "Code review") |

## Flow

1. `load_request` reads the input file.
2. `clarify_question` cleans the question; `build_queries` makes search queries.
3. `check_citation` checks each recommended paper with arXiv and screens it.
4. `find_papers` searches arXiv; `screen` keeps the papers that fit. If fewer than 5 fit, search wider (at most 2 more times).
5. `extract` and `summarize` run on each paper that fits.
6. `grade_papers` gives each paper a grade from 0 to 100; `rank_papers` puts them in order.
7. `explain` runs on the top 5.
8. `format_report` prints the result.

## Files

| File | State | Functions |
|---|---|---|
| `main.py` | Rewrite | `load_request`, `run_pipeline`, `format_report`, `main` |
| `llm/clarifier.py` | New | `clarify_question` |
| `llm/arxiv_api.py` | Done | `parse_arxiv_id`, `fetch_paper`, `search_arxiv`, `search_by_title`, `find_papers`, `title_match` |
| `llm/verifier.py` | Written | `check_citation` |
| `llm/rank.py` | Written, needs fixes | `grade_papers`, `rank_papers` |
| `llm/search.py` | Change | `build_queries` |
| `llm/screener.py` | Done | `screen` |
| `llm/details.py` | Done | `extract` |
| `llm/summarizer.py` | Use as is | `summarize` |
| `llm/explainer.py` | Use as is | `explain` |
| `llm/utils.py` | Do not change | `split_sentences`, `read_json` |

## Shared data

All are plain dicts.

- **Paper**: `arxiv_id`, `title`, `abstract`, `link`, `paper_text`, `source` (`"user"` or `"search"`). Later steps add `screening`, `details`, `summary`, `grade`, `reason`, `rank`, `explanation`, `quote`.
- **`paper_text`**: the abstract with one numbered sentence per line: `"[S1] ...\n[S2] ..."`. Every LLM function takes this.
- **CitationCheck**: `doi`, `status`, `message`, `mismatches`, `paper`, `rank`. `status` is `real_fits`, `real_not_fit`, `broken`, or `unchecked` (arXiv could not be reached).
- **Report**: `original_question`, `clarified_question`, `is_clear`, `note`, `queries`, `citation_checks`, `ranking`, `warnings`.

## Functions

### `main.py` (to rewrite)

| Function | Input | Output |
|---|---|---|
| `load_request(path)` | Path to the JSON input file | List of `{"question": str, "papers": [{"doi": str, "title"?: str, "abstract"?: str}]}`. A DOI given on its own becomes `{"doi": ...}`. |
| `run_pipeline(request)` | One request from `load_request` | Report |
| `format_report(report)` | Report | The text to print: question, one line per recommended paper, top 5 papers |
| `main()` | File path from the command line | Prints one report per request |

### `llm/clarifier.py` (to write)

| Function | Input | Output |
|---|---|---|
| `clarify_question(question)` | The spoken question, filler words included | `{"is_clear": bool, "clarified_question": str, "note": str, "criteria": str}`. `criteria` says which papers to include and exclude; `screen` uses it. |

### `llm/arxiv_api.py` (done)

No LLM. Uses only `urllib` and `xml.etree.ElementTree`. Wait 3 seconds between requests to arXiv.

| Function | Input | Output |
|---|---|---|
| `parse_arxiv_id(reference)` | A DOI such as `"10.48550/arXiv.1706.03762"` | `"1706.03762"`, or `None` if it holds no arXiv ID |
| `fetch_paper(arxiv_id)` | `"1706.03762"` | Paper, or `None` if arXiv has no such paper |
| `search_arxiv(query, max_results=10)` | `"snow vehicle detection"`, or `"snow vehicle OR rain lidar"` (see OR search below) | List of Paper, best match first |
| `search_by_title(title, max_results=5)` | A paper's title, or most of it | List of Paper, closest title first |
| `title_match(title_a, title_b)` | Two titles | A number from 0 (nothing in common) to 1 (the same) |
| `find_papers(queries, exclude_ids, max_per_query=10, max_total=30)` | List of queries; set of arXiv IDs we already have | List of Paper with no repeats, `source` = `"search"` |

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

### `llm/verifier.py` (written)

No LLM. Test it with `python3 llm/verifier.py`, which checks the papers in `data/verifier_test.json`.

| Function | Input | Output |
|---|---|---|
| `check_citation(entry)` | One item from `papers`: a DOI string, or a dict with some of `doi`, `title`, `abstract` | CitationCheck with `status` = `real`, `broken` or `unchecked`. `paper` is arXiv's paper with `source` = `"user"` when the status is `real`. Never raises. |

How it decides, in the file's own words: "If a DOI is given, the DOI decides. A wrong title on a real DOI is only a mismatch." With no DOI, the title must match an arXiv title exactly once capital letters, accents, punctuation and spaces are ignored.

The function does not take the question, so it does not screen. `run_pipeline` does that step: for each check with status `real`, call `screen(check["paper"]["paper_text"], clarified_question, criteria)` and set the status to `real_fits` (decision `include`) or `real_not_fit` (decision `exclude`, and add the screener's `reason` to `message`). If `screen` raises `ValueError`, keep the paper and say it could not be screened.

### `llm/rank.py` (written, needs fixes)

| Function | Input | Output |
|---|---|---|
| `grade_papers(question, paper_list, Grading_Aspect)` | The clarified question; a list of Paper dicts; the name of the key to grade on, normally `"paper_text"` | A dict keyed by the paper's position in the list, starting at 1: `{1: {"grade": 84, "reason": "..."}, 2: {...}}`. `grade` is a whole number from 0 to 100. A paper the LLM could not grade is left out. |
| `rank_papers(grades_dict)` | The output of `grade_papers` | The same dict, highest grade first |

`run_pipeline` then copies each `grade` and `reason` back onto its Paper (position 1 is the first paper in the list), sets `rank`, and keeps the top 5. The `reason` is what the report shows as "why read it"; the quote from `explain` backs it up with a sentence from the abstract.

Fixes needed before `main.py` can import this file (checked again on 4 December 2026):

- **It cannot be imported on a computer without the `schema` package.** Line 83 is `import schema`. Commit `5231be8` added `schema` to `requirements.txt`, but a computer that has not run `pip install -r requirements.txt` since then stops with `ModuleNotFoundError`. The line is not needed: line 153 replaces the name `schema` with an ordinary dict anyway. Remove the import (and `schema` from `requirements.txt`).
- **Importing it runs the example.** The test code at the bottom (lines 214 to 243: three sample papers, graded on two aspects, so six LLM calls) is not inside `if __name__ == "__main__":`, so it would run every time `main.py` starts. Move it inside that block.
- **`rank_papers` cannot sort the output of `grade_papers`.** It sorts on the key `mean_grade`, which only `grade_multiple_aspects` adds. Given `grade_papers` output, as this plan uses it, it stops with `KeyError: 'mean_grade'`. Sort on `grade` when `mean_grade` is missing, or add a `key` argument.
- **The grade is not checked to be between 0 and 100.** Add that check, and retry when it fails.

Use `grade_papers` on `"paper_text"` only, not `grade_multiple_aspects` with `["title", "paper_text"]`. Grading the title as well doubles the LLM calls, and the example output in the file's own docstring shows the title getting a grade of 1 where the abstract gets 95.

## The five original tools

| Function | Input | Output | What to do |
|---|---|---|---|
| `build_queries(research_question)` | The clarified question | List of 3 to 5 short queries | Prompt and checks only accept rain/fog/snow driving queries. Make them work for any topic. |
| `screen(paper_text, research_question, criteria)` | Numbered abstract; question; criteria | `{"decision": "include" or "exclude", "reason": str}` | Nothing. Made general in commit `3480809`. |
| `extract(paper_text)` | Numbered abstract | `{"task": {"value": str, "quote": str}, "data": {...}, "method": {...}, "results": {...}}` | Nothing. Done in commit `0ec47e6`: the LLM now gives a sentence label such as `S3`, the code looks the sentence up, and every failure becomes `ValueError`. |
| `summarize(paper_text)` | Numbered abstract | `"- point [S1]\n- point [S2]\n- point [S3]"` | Nothing |
| `explain(paper_text, audience)` | Numbered abstract; `"a new student in a research lab"` | `{"explanation": str, "quote": str}` | Nothing |

## How to test each part

Before any test:

- Run every command from the project folder (the one that holds `main.py`).
- Ollama must be running with the model installed: `ollama pull llama3.2` (once).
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
| Screening | `python3 llm/screener.py` | A short abstract, a question, and criteria (or press Enter) | `{'decision': 'include' or 'exclude', 'reason': '...'}`. Try one abstract that fits the question and one that clearly does not. |
| Screening, scored | `python3 score.py screener` | Nothing | A pass or fail for each of the 40 test papers and a total. The total should not drop after a change to the prompt. |
| Search queries | `python3 llm/search.py` | A research question | A list of 3 to 5 short queries. Today this only works for questions about driving in rain, fog or snow. |
| Details | `python3 llm/details.py` | Nothing | A dict with `task`, `data`, `method`, `results`; every `quote` is a sentence of the sample paper |
| Summary | `python3 llm/summarizer.py` | Nothing | Three lines, each ending in `[S1]`, `[S2]` or `[S3]` |
| Explanation | `python3 llm/explainer.py` | Nothing | A dict with a plain `explanation` and a `quote` copied from the sample abstract |
| Ranking | `python3 llm/rank.py` (after the fixes above) | Nothing | Grades for three sample papers. For the question about driving in fog, paper 2 (stereo ranging for driving) should get the highest grade. |
| Check recommended papers | `python3 llm/verifier.py` | Nothing | One CitationCheck per paper in `data/verifier_test.json`. `10.48550/arXiv.2008.05402` and `10.48550/arXiv.1706.03762` are `real`; `10.48550/arXiv.2101.99999` and `10.1109/5.771073` (not arXiv) are `broken`; the paper with the abstract "We study whales." is `real` with an abstract mismatch. (Run on 4 December 2026: all 17 entries gave these statuses.) With Wi-Fi off, every DOI is `unchecked`, never `broken`. |

`python3 score.py details`, `summarizer`, `search` and `explainer` work the same way as `python3 score.py screener`. Their test papers are all about driving in bad weather, so they show that a change did not break the original topic. They do not show that a tool works for other topics.

### Parts still to write

Give each new file a test block at the bottom (`if __name__ == "__main__":`), like the other files, so that it can be run on its own.

| Part | Try this | It works when |
|---|---|---|
| `build_queries`, after the change | A question about driving in snow, and questions on two unrelated topics, such as "How is machine learning used to find new antibiotics?" | Each gives 3 to 5 queries of 2 to 5 words, about the question that was asked, with no weather words unless the question had them |
| `clarify_question` | The README question ("umm so like, how do self-driving cars, you know, see the road when it snows?"), and a vague one ("uh, what about AI and, like, health stuff?") | First: `is_clear` is `True` and the clarified question has no filler words and no new topic. Second: `is_clear` is `False` and `note` says what was unclear. |
| `check_citation` followed by `screen`, inside `run_pipeline` | Four DOIs with the snow question: `10.48550/arXiv.2008.05402` (real, about vehicles in bad weather), `10.48550/arXiv.1706.03762` (real, about translation), `10.48550/arXiv.2101.99999` (does not exist), `10.1000/xyz123` (not arXiv). Then the first one again with Wi-Fi off. | The final statuses are `real_fits`, `real_not_fit`, `broken`, `broken`, and then `unchecked`. Also give the second DOI the title "A paper my advisor told me about": `mismatches` should say the title is different. |
| `load_request` | The README example file; a file with no `papers` key; a file with no `question`; a file that is not JSON | The first two return a request with `papers` as a list of dicts. The last two stop with a clear `ValueError`. |

### The whole program

Make one input file of each kind the README says will be graded, in the README's format, and run `python3 main.py <file>` on each. Use topics other than driving for at least half of them.

| Kind of input | Example `papers` for the snow question | It passes when |
|---|---|---|
| No recommended papers (5 of the 10 graded questions) | `[]` | At least five papers are shown in order, and each is about the question |
| Recommended papers that are real and fit (3 of 10) | `["10.48550/arXiv.2008.05402"]` | As above. The paper is reported as real, with arXiv's title. It is in the top five, or the report says other papers ranked higher. |
| Recommended papers that do not fit, or broken DOIs (2 of 10) | `["10.48550/arXiv.1706.03762", {"doi": "10.48550/arXiv.2101.99999", "title": "A paper my advisor told me about"}]` | The first is reported as ignored, with the reason. The second is reported as broken, and its title is not shown anywhere. Five papers from the search are still ranked. |

Check these on every run:

- Open every arXiv link in the report. Each must lead to a real paper with the same title.
- Every sentence shown in quotation marks can be found, word for word, in that paper's abstract on arXiv.
- The run finishes. Note how long it takes; the 3-second wait between arXiv requests and the LLM calls add up to several minutes.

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

## Code review (4 December 2026)

What the code does today, most serious first. Each person changes their own file.

| # | File | Problem | What happens | Fix |
|---|---|---|---|---|
| 1 | `main.py` | Still the interactive demo. It reads `data/cases.json`, waits for typed commands, and never reads the JSON request file that the README says will be graded. | `python3 main.py request.json` ignores the file and waits for input. All 10 graded questions fail. | Rewrite as described in "Functions". |
| 2 | `llm/search.py` | The prompt says "The research topic concerns how rain, fog, and snow affect ..." and the checks reject any query without one of the words `rain`, `rainy`, `rainfall`, `fog`, `foggy`, `snow`, `snowy`. | For any other topic, a correct LLM answer is rejected three times and `build_queries` raises `ValueError`. With no queries there are no papers. Every graded question on another topic fails. | Make the prompt and checks general: 3 to 5 queries of 2 to 5 words, no duplicates, no weather words required. |
| 3 | `llm/clarifier.py` | Does not exist. | The filler words ("umm", "you know") go to the search and the screener. | Write it, or as a first step use the question as given. |
| 4 | `llm/rank.py` | Four problems, listed under "`llm/rank.py`" above. | `import llm.rank` fails, or runs six LLM calls, and `rank_papers(grade_papers(...))` stops with `KeyError`. | See above. |
| 5 | `requirements.txt` | It pins `ollama==0.3.3`, but this computer has 0.6.3 installed. `screener.py`, `search.py`, `summarizer.py` and `explainer.py` read the answer as `output.response`. In ollama 0.3.3 the answer is a plain dict (its `_types.py` defines it as a `TypedDict`), so this line stops with `AttributeError`. The file also lists about 40 packages the project never imports (Jupyter, pandas, numpy, pymupdf ...). | A teammate or grader who installs from the file gets the old ollama, and the program fails on its first LLM call. Installing also takes much longer than it needs to. | Keep only what the code imports: `ollama>=0.4`. Check with a fresh virtual environment. |
| 6 | `llm/verifier.py` | `except Exception` catches every error, including mistakes in our own code, and reports them as `unchecked`. | A bug would look like a network problem. | Catch only `ConnectionError` and `ValueError`, the two errors `arxiv_api.py` raises. |
| 7 | `llm/details.py` | The final `except Exception` also turns "Ollama is not running" into "Extract failed after 3 attempts". | The real cause is only in the traceback. | Let `ConnectionError` and `ollama.ResponseError` through, or include the last error in the message, as `summarizer.py` does. |
| 8 | `llm/explainer.py` | The quote must be copied character for character. | More retries (each about 4 seconds) on abstracts with LaTeX; sometimes no explanation. | Ask for a sentence label, as `extract` and `summarize` do, and look the sentence up. |

What works well and should stay:

- `arxiv_api.py` keeps arXiv's rules in one place (`ask_arxiv`), never sends the same request twice, and tells "no such paper" apart from "arXiv could not be reached".
- `verifier.py` uses no LLM, so it cannot make up a title or a paper.
- `extract` and `summarize` ask for a sentence label and look up the sentence themselves, so their quotes always come from the abstract.
- `screener.py` uses `temperature` 0, so the same paper gets the same decision on each run.

## Execution time

### Measured cost of each step

Measured on 4 December 2026 on an Apple M1 Pro with `llama3.2` in Ollama 0.40, with the sample papers in `data/cases.json`. One run each; LLM times vary between runs.

| Step | Time |
|---|---|
| Load the model into memory (first LLM call after Ollama has been idle about 5 minutes) | 3.0 s |
| `screen`, one paper | 0.8 to 2.3 s; about 1.1 s on average over 6 papers |
| `extract`, one paper | 7.4 s |
| `summarize`, one paper | 4.9 s |
| `explain`, one paper | 4.1 s |
| `find_papers` with 3 queries (3 arXiv requests) | 6.8 s |
| The same 3 queries joined with `OR` (1 request) | 3.3 s |
| `fetch_paper` on 3 IDs, one request each | 8.0 s |
| The same 3 IDs in one request (`id_list` = `"1706.03762,2008.05402,1810.04805"`) | 3.4 s |
| 6 `screen` calls one after another | 6.8 s |
| The same 6 calls from 4 threads at once | 7.3 s (no gain: this Ollama runs one request at a time) |

`grade_papers` was not measured because `rank.py` cannot be imported yet. Its prompt and answer are about the size of `screen`'s, so it is counted below as about 1.5 s.

### Estimated whole run, following "Flow"

For one question with 2 recommended papers, 5 queries, 30 papers screened, 15 of them included, and no wider search:

| Step | Calls | Time |
|---|---|---|
| Load model, `clarify_question`, `build_queries` | 2 LLM | about 8 s |
| `check_citation` and `screen` on 2 papers | 2 arXiv, 2 LLM | about 8 s |
| `find_papers`, 5 queries | 5 arXiv | about 12 s |
| `screen` 30 papers | 30 LLM | about 35 s |
| `extract` and `summarize` on 15 papers | 30 LLM | **about 185 s** |
| `grade_papers` on 15 papers | 15 LLM | about 22 s (45 s with `grade_multiple_aspects` on two aspects) |
| `explain` the top 5 | 5 LLM | about 20 s |
| **Total** | | **about 5 minutes** |

Each wider search (step 4 of "Flow") adds about 45 s more: 5 arXiv requests and 30 more `screen` calls. `extract` and `summarize` take about 60% of the run, and the ranking does not use their output.

### How to make it faster

Biggest saving first. The times are for the example above.

1. **Run `extract` and `summarize` on the top 5 only, after ranking.** `grade_papers` grades the abstract, so these two are only needed for the papers the report shows. 30 calls become 10. **Saves about 2 minutes (40% of the run).** If the team decides to grade on details and summaries too (see "To decide as a team"), this saving is lost.
2. **Grade on `paper_text` only** (`grade_papers`, not `grade_multiple_aspects`). The estimate above already assumes this; using `grade_multiple_aspects` would add 15 calls, about 22 s.
3. **Screen in order and stop early.** `find_papers` returns each query's best match first. Screen in that order and stop once, for example, 10 papers are included. Fewer `screen` calls, and the wider search runs less often. Saves up to about 20 s, and about 45 s for each wider search avoided.
4. **Grade while screening, in one call.** If the screener also returned the 0 to 100 grade, the separate grading call per paper would go away. Saves about 22 s, but it changes `screener.py` and its score in `score.py`, so it is a team decision.
5. **Look up all recommended papers in one arXiv request.** arXiv's `id_list` takes several IDs separated by commas. Measured: 3 IDs took 3.4 s together and 8.0 s one by one. Needs a new function next to `fetch_paper`. Test first what arXiv answers when one of the IDs does not exist, so that one broken DOI does not make the others `unchecked`.
6. **Send the queries as one request joined with `OR`.** Measured: 3.3 s in place of 6.8 s for 3 queries; about 12 s down to 3 s for 5. The cost: arXiv sorts all results together, so one query's papers can push out another's. `find_papers` today takes each query's best match in turn. Try it on the test questions before switching.
7. **Ask the LLM for a sentence label in `explain`** (row 8 of "Code review"). Fewer retries, each about 4 s.
8. **Keep the model loaded.** Ollama unloads the model after about 5 minutes without a request, and loading it again took 3 s. Passing `keep_alive="30m"` to `ollama.generate` keeps it in memory between the grader's questions. Saves 3 s per question.
9. **Put the same LLM tool's calls together.** Ollama reuses its work on a prompt's beginning when the next prompt begins the same way: the same `screen` prompt took 2.3 s the first time and 0.8 s the second. Running `screen` on every paper, then `summarize` on every paper, was 3 to 9% faster than `screen` then `summarize` on each paper in turn (measured on 4 papers). Small, but free: keep each tool's fixed text (instruction, examples) at the start of its prompt and the paper at the end, as every tool does now.
10. **Print how long each step took** (`time.perf_counter()` around each step in `run_pipeline`). Then the team can check these estimates on their own computers.

Not worth doing: running several LLM calls at the same time. Ollama on this computer serves one request at a time, and 4 threads were slower than 1. It would only help on a computer where Ollama is set up with `OLLAMA_NUM_PARALLEL` above 1, and we do not know the grader's setup.

With 1, 2, 3, 5, 8 and 9: about 5 minutes becomes about 2.5 minutes. 4, 6 and 7 save more but change other people's files or the search results, so they need a team decision first.

## To decide as a team

- Ranking now uses the abstract only. The expected workflow says to rank "using the extracted details and summaries". Do we pass those to `grade_papers` as well?
- Show exactly 5 papers, or more?
- Does `main.py` take the input file from the command line?
- Should `clarify_question` write the screening criteria, or do we use one fixed sentence?
- How many found papers do we screen per search (30 now)? Each costs one LLM call.
- Run `extract` and `summarize` on the top 5 only? Saves about 2 minutes per question (see "Execution time").
- Should `screen` also give the grade, so that each paper needs one LLM call in place of two?
- Send all queries as one `OR` request to arXiv, or keep one request per query?
