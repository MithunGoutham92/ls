# LitScout build plan

What we need to build so that `python3 main.py data/request.json` reads one research question (plus optional recommended papers) and prints the five best arXiv papers, with a check of each recommended paper.

File names for new code are suggestions. The full specification, with examples and an arXiv API guide, is in `LitScout_Software_Specification.docx`.

## Flow

1. `load_request` reads the input file.
2. `clarify_question` cleans the question; `build_queries` makes search queries.
3. `check_citation` checks each recommended paper with arXiv and screens it.
4. `find_papers` searches arXiv; `screen` keeps the papers that fit. If fewer than 5 fit, search wider (at most 2 more times).
5. `extract` and `summarize` run on each paper that fits.
6. `rank_papers` scores and orders them.
7. `explain` runs on the top 5.
8. `format_report` prints the result.

## Files

| File | State | Functions |
|---|---|---|
| `main.py` | Rewrite | `load_request`, `run_pipeline`, `format_report`, `main` |
| `llm/clarifier.py` | New | `clarify_question` |
| `llm/arxiv_api.py` | Written, tested against arXiv | `parse_arxiv_id`, `fetch_paper`, `search_arxiv`, `search_by_title`, `find_papers`, `title_match` |
| `llm/verifier.py` | New | `check_citation` |
| `llm/ranker.py` | New | `score_paper`, `rank_papers` |
| `llm/search.py` | Change | `build_queries` |
| `llm/screener.py` | Change | `screen` |
| `llm/details.py` | Small fix | `extract` |
| `llm/summarizer.py` | Use as is | `summarize` |
| `llm/explainer.py` | Use as is | `explain` |
| `llm/utils.py` | Do not change | `split_sentences`, `read_json` |

## Shared data

All are plain dicts.

- **Paper**: `arxiv_id`, `title`, `abstract`, `link`, `paper_text`, `source` (`"user"` or `"search"`). Later steps add `screening`, `details`, `summary`, `score`, `why`, `why_quote`, `rank`, `explanation`, `quote`.
- **`paper_text`**: the abstract with one numbered sentence per line: `"[S1] ...\n[S2] ..."`. Every LLM function takes this.
- **CitationCheck**: `doi`, `status`, `message`, `mismatches`, `paper`, `rank`. `status` is `real_fits`, `real_not_fit`, `broken`, or `unchecked` (arXiv could not be reached).
- **Report**: `original_question`, `clarified_question`, `is_clear`, `note`, `queries`, `citation_checks`, `ranking`, `warnings`.

## Functions to write

### `main.py`

| Function | Input | Output |
|---|---|---|
| `load_request(path)` | Path to the JSON input file | List of `{"question": str, "papers": [{"doi": str, "title"?: str, "abstract"?: str}]}`. A DOI given on its own becomes `{"doi": ...}`. |
| `run_pipeline(request)` | One request from `load_request` | Report |
| `format_report(report)` | Report | The text to print: question, one line per recommended paper, top 5 papers |
| `main()` | File path from the command line | Prints one report per request |

### `llm/clarifier.py`

| Function | Input | Output |
|---|---|---|
| `clarify_question(question)` | The spoken question, filler words included | `{"is_clear": bool, "clarified_question": str, "note": str, "criteria": str}`. `criteria` says which papers to include and exclude; `screen` uses it. |

### `llm/arxiv_api.py`

No LLM. Uses only `urllib` and `xml.etree.ElementTree`. Wait 3 seconds between requests to arXiv.

| Function | Input | Output |
|---|---|---|
| `parse_arxiv_id(reference)` | A DOI such as `"10.48550/arXiv.1706.03762"` | `"1706.03762"`, or `None` if it holds no arXiv ID |
| `fetch_paper(arxiv_id)` | `"1706.03762"` | Paper, or `None` if arXiv has no such paper |
| `search_arxiv(query, max_results=10)` | `"snow vehicle detection"` | List of Paper, best match first |
| `search_by_title(title, max_results=5)` | A paper's title, or most of it | List of Paper, closest title first |
| `title_match(title_a, title_b)` | Two titles | A number from 0 (nothing in common) to 1 (the same) |
| `find_papers(queries, exclude_ids, max_per_query=10, max_total=30)` | List of queries; set of arXiv IDs we already have | List of Paper with no repeats, `source` = `"search"` |

`fetch_paper`, `search_arxiv` and `search_by_title` raise `ConnectionError` if arXiv cannot be reached after 3 tries.

### `llm/verifier.py`

| Function | Input | Output |
|---|---|---|
| `check_citation(entry, research_question, criteria)` | One item from `papers`; the clarified question; the criteria | CitationCheck. Never raises. |

### `llm/ranker.py`

| Function | Input | Output |
|---|---|---|
| `score_paper(research_question, paper)` | The clarified question; one Paper with `details` and `summary` | `{"score": 0 to 10, "why": str, "sentence": "S3"}` |
| `rank_papers(research_question, papers, top_n=5)` | The clarified question; the Papers that fit | The same Papers, best first, each with `score`, `why`, `why_quote`, `rank` |

## Existing functions

| Function | Input | Output | What to do |
|---|---|---|---|
| `build_queries(research_question)` | The clarified question | List of 3 to 5 short queries | Prompt and checks only accept rain/fog/snow driving queries. Make them work for any topic. |
| `screen(paper_text, research_question, criteria)` | Numbered abstract; question; criteria | `{"decision": "include" or "exclude", "reason": str}` | Prompt background and examples are about driving in bad weather. Make them general. |
| `extract(paper_text)` | Numbered abstract | `{"task": {"value": str, "quote": str}, "data": {...}, "method": {...}, "results": {...}}` | Can raise `KeyError` or `TypeError` on a bad LLM answer. Retry, then raise only `ValueError`. |
| `summarize(paper_text)` | Numbered abstract | `"- point [S1]\n- point [S2]\n- point [S3]"` | Nothing |
| `explain(paper_text, audience)` | Numbered abstract; `"a new student in a research lab"` | `{"explanation": str, "quote": str}` | Nothing |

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

- Show exactly 5 papers, or more?
- Does `main.py` take the input file from the command line?
- Should `clarify_question` write the screening criteria, or do we use one fixed sentence?
- How many found papers do we screen per search (30 now)? Each costs one LLM call.
