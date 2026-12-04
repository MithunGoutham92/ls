# LitScout build plan

What we need to build so that `python3 main.py data/request.json` reads one research question (plus optional recommended papers) and prints the five best arXiv papers, with a check of each recommended paper.

File names for code not yet written are suggestions. The full specification, with examples and an arXiv API guide, is in `LitScout_Software_Specification.docx`.

## Progress

| Part | State |
|---|---|
| arXiv lookup and search (`llm/arxiv_api.py`) | Done and tested against arXiv |
| Screening for any topic (`llm/screener.py`) | Done |
| Ranking (`llm/rank.py`) | Written; needs three fixes before `main.py` can use it (see below) |
| Summary and plain-English explanation | Done earlier; use as is |
| Search queries for any topic (`llm/search.py`) | To change |
| Details (`llm/details.py`) | Small fix needed |
| Clean up the question (`llm/clarifier.py`) | To write |
| Check recommended papers (`llm/verifier.py`) | To write |
| Run everything and print the report (`main.py`) | To rewrite |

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
| `llm/verifier.py` | New | `check_citation` |
| `llm/rank.py` | Written, needs fixes | `grade_papers`, `rank_papers` |
| `llm/search.py` | Change | `build_queries` |
| `llm/screener.py` | Done | `screen` |
| `llm/details.py` | Small fix | `extract` |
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

### `llm/verifier.py` (to write)

| Function | Input | Output |
|---|---|---|
| `check_citation(entry, research_question, criteria)` | One item from `papers`; the clarified question; the criteria | CitationCheck. Never raises. |

### `llm/rank.py` (written, needs fixes)

| Function | Input | Output |
|---|---|---|
| `grade_papers(question, paper_list, Grading_Aspect)` | The clarified question; a list of Paper dicts; the name of the key to grade on, normally `"paper_text"` | A dict keyed by the paper's position in the list, starting at 1: `{1: {"grade": 84, "reason": "..."}, 2: {...}}`. `grade` is a whole number from 0 to 100. A paper the LLM could not grade is left out. |
| `rank_papers(grades_dict)` | The output of `grade_papers` | The same dict, highest grade first |

`run_pipeline` then copies each `grade` and `reason` back onto its Paper (position 1 is the first paper in the list), sets `rank`, and keeps the top 5. The `reason` is what the report shows as "why read it"; the quote from `explain` backs it up with a sentence from the abstract.

Fixes needed before `main.py` can import this file:

- **It cannot be imported today.** Line 15 is `import schema`, a package that is not installed and not in `requirements.txt`, so Python stops with `ModuleNotFoundError`. The line is not needed: `schema` is defined further down as an ordinary dict. Remove the import.
- **Importing it runs the example.** The test code at the bottom (three sample papers, graded by the LLM) is not inside `if __name__ == "__main__":`, so it would run every time `main.py` starts. Move it inside that block.
- **The grade is not checked to be between 0 and 100.** Add that check, and retry when it fails.

## The five original tools

| Function | Input | Output | What to do |
|---|---|---|---|
| `build_queries(research_question)` | The clarified question | List of 3 to 5 short queries | Prompt and checks only accept rain/fog/snow driving queries. Make them work for any topic. |
| `screen(paper_text, research_question, criteria)` | Numbered abstract; question; criteria | `{"decision": "include" or "exclude", "reason": str}` | Nothing. Made general in commit `3480809`. |
| `extract(paper_text)` | Numbered abstract | `{"task": {"value": str, "quote": str}, "data": {...}, "method": {...}, "results": {...}}` | Can raise `KeyError` or `TypeError` on a bad LLM answer. Retry, then raise only `ValueError`. |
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

`python3 score.py details`, `summarizer`, `search` and `explainer` work the same way as `python3 score.py screener`. Their test papers are all about driving in bad weather, so they show that a change did not break the original topic. They do not show that a tool works for other topics.

### Parts still to write

Give each new file a test block at the bottom (`if __name__ == "__main__":`), like the other files, so that it can be run on its own.

| Part | Try this | It works when |
|---|---|---|
| `build_queries`, after the change | A question about driving in snow, and questions on two unrelated topics, such as "How is machine learning used to find new antibiotics?" | Each gives 3 to 5 queries of 2 to 5 words, about the question that was asked, with no weather words unless the question had them |
| `extract`, after the fix | `python3 score.py details`, and an abstract of only two sentences | It returns the four details, or stops with `ValueError`. It never stops with `KeyError` or `TypeError`. |
| `clarify_question` | The README question ("umm so like, how do self-driving cars, you know, see the road when it snows?"), and a vague one ("uh, what about AI and, like, health stuff?") | First: `is_clear` is `True` and the clarified question has no filler words and no new topic. Second: `is_clear` is `False` and `note` says what was unclear. |
| `check_citation` | Four DOIs with the snow question: `10.48550/arXiv.2008.05402` (real, about vehicles in bad weather), `10.48550/arXiv.1706.03762` (real, about translation), `10.48550/arXiv.2101.99999` (does not exist), `10.1000/xyz123` (not arXiv). Then the first one again with Wi-Fi off. | The statuses are `real_fits`, `real_not_fit`, `broken`, `broken`, and then `unchecked`. Also give the second DOI the title "A paper my advisor told me about": `mismatches` should say the title is different. |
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

## To decide as a team

- Ranking now uses the abstract only. The expected workflow says to rank "using the extracted details and summaries". Do we pass those to `grade_papers` as well?
- Show exactly 5 papers, or more?
- Does `main.py` take the input file from the command line?
- Should `clarify_question` write the screening criteria, or do we use one fixed sentence?
- How many found papers do we screen per search (30 now)? Each costs one LLM call.
