# LitScout

LitScout is a literature-review assistant. A researcher can enter a research question—originally spoken and potentially containing speech-to-text filler words—and LitScout searches arXiv, retrieves paper information, screens papers for relevance, ranks the strongest matches, and explains in plain language why they may be worth reading. Researchers can also submit recommended arXiv citations for verification.

LitScout runs its LLM calls locally with Ollama and the `llama3.2` model. This keeps model use consistent across teammates and means the model runs on the user's computer. An internet connection is still required to retrieve papers from arXiv and to install/download the model and project dependencies.

## What LitScout does

For each research request, LitScout:

1. Clarifies the spoken research question and builds arXiv search queries.
2. Searches arXiv through its API and retrieves candidate-paper information.
3. Screens and ranks papers against the research question, using their abstracts as evidence.
4. Presents the strongest available matches with titles, arXiv links, relevance reasons, and plain-language explanations.
5. Checks each researcher-supplied citation against arXiv, reports whether it is real and relevant, and avoids inventing papers, links, or findings.

A researcher-supplied paper does not have to appear in the final ranking. If stronger matches are found, the supplied paper may be omitted from the ranked list, but its citation is still checked and the result should explain why it was not included when applicable.

## Run LitScout locally

Readers and graders can download the project and run it on their own computer. The web app is a local Streamlit app; it is not a hosted public website. Each user needs Python, Ollama, the project dependencies, and an internet connection for arXiv access.

### 1. Get the project from GitHub

The project is hosted in the team's GitHub repository on the `phase3-paper-comparison` branch:

- Repository: [jooyeonlee118/ls-baker](https://github.com/jooyeonlee118/ls-baker/tree/phase3-paper-comparison)
- Branch: `phase3-paper-comparison`

**Clone the branch (recommended):**

```bash
git clone --branch phase3-paper-comparison https://github.com/jooyeonlee118/ls-baker.git
cd ls-baker
```

On Windows PowerShell, the same commands work:

```powershell
git clone --branch phase3-paper-comparison https://github.com/jooyeonlee118/ls-baker.git
cd ls-baker
```

If the professor already has a local clone and wants the latest commits on this branch, open a terminal in the repository folder and run:

```bash
git checkout phase3-paper-comparison
git pull origin phase3-paper-comparison
```

A pull only downloads commits that have already been pushed to GitHub. If GitHub says the repository is private or access is denied, the repository owner must grant the professor access (or make the repository public, if course policy allows) before cloning or pulling.

**Download ZIP instead:** Open the repository link above, select the `phase3-paper-comparison` branch, choose **Code → Download ZIP**, and extract it. Then open a terminal in the extracted `ls-baker` folder. Run all setup and launch commands below from this repository root.

### 2. Install Python dependencies

Install a supported Python version, then install the dependencies listed by the project:

```bash
python -m pip install -r requirements.txt
```

On Windows, `py` can be used instead of `python`:

```powershell
py -m pip install -r requirements.txt
```

If the repository does not contain `requirements.txt`, install the dependencies using the setup instructions included in the repository before continuing.

### 3. Install Ollama and download the model

Install Ollama for your operating system from [ollama.com](https://ollama.com/). Then open a terminal and download the model LitScout uses:

```bash
ollama pull llama3.2
```

Make sure Ollama is running before starting LitScout. The first model download may take some time and requires an internet connection and enough disk space. Every reader/grader who runs LitScout locally must complete this setup on their own computer.

### 4. Start the web app

From the repository root, run:

```bash
python -m streamlit run web_app.py
```

On Windows, this also works:

```powershell
py -m streamlit run web_app.py
```

Streamlit will print a local URL, usually <http://localhost:8501>, and may open it in a browser. Keep the terminal and Ollama running while using the app. To stop the app, press **Ctrl+C** in the terminal.

### 5. Use the app

In a new conversation, choose **Chat** to talk with LitScout or **Search** to submit a research question. In Chat mode, enter **Search Article** to switch to article-search mode. After a search, results remain available in the conversation for follow-up questions and paper comparisons. The app can also accept an optional JSON upload containing paper data; see [Web-app JSON upload format](#web-app-json-upload-format).

### Troubleshooting

- **The app cannot connect to Ollama:** Make sure Ollama is installed and running, and verify that the model is available with `ollama list`. If `llama3.2` is missing, run `ollama pull llama3.2`.
- **arXiv searches fail:** Check the internet connection and try again later; arXiv API availability and rate limits can affect searches.
- **Streamlit cannot find `web_app.py`:** Check that the terminal is in the repository root and that the app file has that name.

## JSON formats

LitScout has two different JSON formats. Do not use the batch-test request file as the web app's paper upload; they serve different purposes.

### Batch research request format

The command-line evaluator uses a JSON request file. Each request contains a spoken research question and an optional list of recommended arXiv citations:

```json
[
  {
    "question": "umm so like, how do self-driving cars, you know, see the road when it snows?",
    "papers": [
      "10.48550/arXiv.1706.03762",
      {
        "doi": "10.48550/arXiv.2101.99999",
        "title": "A paper my advisor told me about"
      }
    ]
  }
]
```

For course evaluation, the evaluator runs the required command-line entry point, `main.py`, with a request file, as specified by the course instructions. To run a batch locally, use the entry point and command documented in the current repository. For example, if `main.py` accepts a request-file argument:

```bash
python main.py data/my_cases/example.json
```

On Windows:

```powershell
py main.py data\my_cases\example.json
```

### Web-app JSON upload format

The optional **Supply papers as JSON** uploader is for paper records, not batch research questions. It expects a nonempty JSON list. Each paper must include a title, paper text or abstract, and a link or URL. For example:

```json
[
  {
    "title": "Example paper title",
    "abstract": "Paste the paper's abstract here.",
    "url": "https://arxiv.org/abs/1234.56789"
  }
]
```

Upload this file in the web app's sidebar. When you submit a research question, LitScout analyzes the supplied papers instead of searching arXiv for candidate papers. Without an upload, Search mode searches arXiv automatically.

## Function guide

This section summarizes the functions in `web_app.py`, `main_chat.py`, `research_pipeline.py`, and the supplied `llm/` modules. It describes each function's role based on the code shared for this README.

### `web_app.py` — Streamlit interface

- `_initialize_state()` creates Streamlit session values for the current conversation, mode, reports, and LitScout agent. It also adds the welcome message for a new conversation.
- `_load_supplied_papers(upload)` reads the uploaded JSON file, accepts supported paper-list shapes, and checks that each paper has a title, content/abstract, and URL before analysis.
- `_general_chat(question)` sends a normal Chat-mode message and recent chat history to local Ollama, saves the reply, and returns it for display.
- `_run_search(question, upload)` handles one research request. It analyzes uploaded papers when a file is supplied; otherwise, it calls the research pipeline to search arXiv. It saves the report for follow-ups and comparisons, displays the result, and returns the interface to Chat mode.
- `_handle_input(question, upload)` routes each submitted message based on the current mode. It handles the initial Chat/Search choice, switches from Chat to Search when the user enters `Search Article`, sends ordinary messages to the chatbot, and sends the next Search-mode message to `_run_search()` as the research question.

### `main_chat.py` — conversation and research agent

- `load_dependencies()` imports Ollama and research-pipeline functions when the agent starts.
- `LitScout.__init__()` initializes the agent's message history, tool mapping, latest report, research history, and last research question.
- `LitScout.research(question)` runs the research pipeline for a question.
- `LitScout.remember_report(report)` stores a completed report so later follow-up and comparison requests can use its ranked papers.
- `LitScout._reply(content)` adds an assistant response to the conversation history and returns it.
- `LitScout._history()` returns a short recent user/assistant history, excluding the system prompt and tool-call records.
- `LitScout.requested_ranks(question)` extracts paper numbers or ordinals (such as “paper 2” or “third paper”) mentioned in a request.
- `LitScout.answer_from_memory(question, intent)` answers follow-up questions using the saved report and selected paper abstracts, while preserving the ranks shown in the report.
- `LitScout.compare_recommendations(question)` validates the requested paper ranks and calls the paper-comparison module to compare two or three papers from the latest report.
- `LitScout._finish_research(report, offer_comparison=False)` saves a report, formats it for display, and optionally appends a comparison hint.
- `LitScout.classify_intent(question)` classifies a message as new research, a follow-up, or general chat. It applies deterministic text rules first and asks Ollama to classify less obvious cases.
- `LitScout.needs_research(question)` returns whether the intent classifier identifies a message as a new research request.
- `LitScout.chat(question)` is the agent's interactive entry point. It routes comparison requests to comparison, follow-ups to saved-paper answers, and new research requests to the research pipeline.
- `LitScout.batch_research(question, papers, supplied)` runs a batch request, using supplied paper records when present or arXiv search otherwise, and returns a formatted report.
- `analyze_supplied(question, papers)` screens, grades, ranks, and enriches paper records supplied as JSON without searching arXiv for candidate papers.
- `main()` starts the command-line program. It handles an optional JSON batch file or starts an interactive terminal conversation.

### `research_pipeline.py` — paper search and analysis

- `progress(message, started=None)` prints a progress update to the terminal immediately.
- `_query_key(query)` normalizes a search query so equivalent queries with words in a different order can be recognized as duplicates.
- `_safe_text(value)` returns a string unchanged and converts other values to an empty string for safe report formatting.
- `_entry_label(entry)` creates a readable label for a recommended citation, using its DOI or title when available.
- `_call_verifier(entry, question, criteria)` finds a supported citation-verification function in `llm.verifier` and calls it with the arguments its signature accepts.
- `_normalize_check(entry, result)` standardizes citation-verifier results so reports have consistent fields and statuses.
- `_paper_id(paper)` gets a paper's arXiv identifier from its record.
- `_screen_paper(paper, question, criteria, source)` checks a paper's abstract against the research question and criteria, records the screening decision, and returns the paper only when included.
- `_verify_and_screen(entry, question, criteria, started)` verifies a user-recommended citation with arXiv, screens the returned paper for relevance, and reports its verification result.
- `_grade_papers(question, papers, warnings)` assigns relevance grades to papers and records warnings or screening-based fallback reasons if grading fails.
- `_rank_papers(papers)` sorts papers by relevance grade, preferring a user-recommended paper when grades tie, with the paper ID as a stable tie-breaker.
- `add_topic_overview(question, papers, warnings, started=None)` creates an optional cross-paper overview with abstract-grounded citations; failures become warnings rather than stopping the search.
- `run(question, user_entries=None)` executes the complete research pipeline: question clarification, query generation, optional citation verification, iterative arXiv search, screening, grading, ranking, paper-detail extraction, summaries, plain-language explanations, and the final report object.
- `format_report(report)` turns the structured report into readable text, including citation checks, ranked papers, overview, and warnings.
- `_read_user_papers()` interactively collects optional recommended DOI/citation entries in the terminal until the user types `finish`.
- `_run_and_print(question, entries=None)` runs a research request and prints its progress and formatted report in the terminal.
- `_read_requests(filename)` loads and validates the JSON batch-request file used by the command-line workflow.

The functions imported from `llm/` perform specialized tasks called by the pipeline: question clarification, search-query generation, arXiv retrieval, citation verification, screening, relevance grading, detail extraction, summarization, plain-language explanation, topic-overview writing, and paper comparison. Their implementation is defined in their module files.

### `llm/arxiv_api.py` — arXiv retrieval (no LLM calls)

- `parse_arxiv_id(reference)` extracts an arXiv ID from an arXiv DOI, URL, or ID string; it does not verify existence.
- `explain_problem(problem)` converts common network, HTTP, timeout, and XML errors into a user-readable explanation.
- `ask_arxiv(params)` sends a rate-limited API request, retries selected failures, caches successful responses for the current process, and parses Atom XML entries.
- `number_sentences(abstract)` labels abstract sentences `[S1]`, `[S2]`, and so on for evidence references.
- `entry_to_paper(entry)` converts one arXiv XML entry into a normalized paper dictionary, or returns `None` for an invalid entry.
- `fetch_paper(arxiv_id)` retrieves one paper by ID, returning its arXiv metadata or `None` when no paper exists.
- `run_search(search_query, max_results, start=0)` sends an arXiv query and converts valid entries to paper dictionaries.
- `search_arxiv(query, max_results=10, start=0)` converts keyword groups into arXiv search syntax and searches titles, abstracts, and author fields.
- `simplify(text)` normalizes text for matching by removing accents and punctuation and standardizing case and spacing.
- `title_match(title_a, title_b)` calculates a similarity score between normalized titles.
- `title_search(words, max_results)` searches arXiv titles for all supplied words; it is a helper for title lookup.
- `search_by_title(title, max_results=5)` searches by title words, retries with the longest terms if needed, and orders results by title similarity.
- `find_papers(queries, exclude_ids, max_per_query=5, max_total=5, page_offsets=None)` runs multiple keyword searches, removes excluded/duplicate IDs, interleaves results across queries, and optionally tracks pagination offsets.

### `llm/clarifier.py` — spoken-question cleanup

- `_build_prompt(question)` creates instructions for removing speech fillers while preserving the question's meaning and returning the required JSON fields.
- `_validate_result(result)` checks the model output's keys, types, question length, punctuation, and consistency of the clarity note.
- `clarify_question(question)` asks Ollama to clarify the question, validates the JSON, retries failures, and returns the clarification fields.

### `llm/search.py` — search-query generation (does not contact arXiv)

- `_build_prompt(question)` asks the model for focused, varied keyword queries that preserve the question's subject and task.
- `_validate_queries(queries)` normalizes queries and checks their count, word count, characters, boolean words, and uniqueness.
- `_get_response_text(response)` extracts nonempty generated text from Ollama response objects or dictionaries.
- `_parse_query_response(raw_text)` reads a JSON object or list and returns its query list.
- `build_queries(question, earlier_queries=(), rejection_reasons=())` generates and validates new search queries, avoiding earlier queries when extending a search.
- `fallback_query(question)` creates a simple keyword query without using the model if query generation fails.

### `llm/verifier.py` — researcher-supplied citation validation

- `same_key(text)` normalizes a title or abstract fragment for comparison.
- `check_citation(entry)` checks a supplied DOI against arXiv, or searches for an exact title when no DOI is given. It returns a structured status (`real`, `broken`, or `unchecked`), mismatch notes, and arXiv-sourced paper data when found; relevance screening is handled elsewhere.

### `llm/screener.py` — eligibility screening

- `build_prompt(paper_text, research_question, criteria)` combines the abstract, question, and inclusion criteria into the screening prompt.
- `screen(paper_text, research_question, criteria)` asks Ollama whether the abstract meets the criteria, validates the include/exclude decision and reason, and retries invalid responses.

### `llm/rank.py` — relevance grading and ordering helpers

- `build_prompt(question, paper_text)` creates the relevance-grading prompt for one paper.
- `_response_text(result)` extracts nonempty model text from an Ollama response.
- `_parse_and_validate(raw_text)` parses and validates the integer score (0–100) and nonempty reason.
- `grade_papers(question, paper_list, Grading_Aspect)` grades each paper's requested text field; papers that fail validation after retries are omitted.
- `rank_papers(grades_dict)` orders grade results from highest to lowest, including legacy mean-grade entries.
- `grade_multiple_aspects(question, paper_list, Grading_Aspects)` grades several fields and calculates a mean from successful scores.

### `llm/details.py` — extracting evidence-backed paper details

- `build_prompt(paper_text)` creates instructions for extracting task, data, method, and results from the abstract.
- `text_to_dict(text)` maps sentence labels to sentence text.
- `label_sentences(paper_text)` preserves existing sentence labels or adds labels to unlabelled text.
- `extract(paper_text)` asks Ollama for the four fields, checks each cited sentence label against the abstract, retries invalid output, and returns values with verified source sentences.

### `llm/summarizer.py` — three-point abstract summary

- `build_prompt(paper_text)` creates the prompt for exactly three short, sentence-cited summary points.
- `check_points(result, paper_text)` checks that there are three points and that they cite three distinct labels present in the abstract.
- `summarize(paper_text)` generates, validates, and formats the three-point summary, retrying invalid responses.

### `llm/explainer.py` — plain-language explanation

- `label_sentences(paper_text)` maps abstract sentence labels to text, creating labels when needed.
- `labeled_text(sentences)` formats the labeled sentences for model input.
- `build_prompt(paper_text, audience)` asks for a short plain-English explanation grounded in the abstract.
- `_generate(prompt, schema, seed, num_predict)` calls Ollama with a constrained output schema and parses its JSON response.
- `_is_supported(paper_text, explanation, quote)` asks the model to check that the explanation is supported by its cited abstract sentence.
- `explain(paper_text, audience)` generates and checks an explanation and supporting quote, retrying before falling back to a direct abstract sentence.

### `llm/topic_explainer.py` — evidence-cited overview across papers

- `_reference(rank, label)` formats a citation such as `#2 S3`.
- `_summary_points(summary)` extracts sentence-cited points from the summarizer's output for use as non-evidence hints.
- `_sources(papers)` builds a map from ranked abstract references to their exact sentence text.
- `_context(question, papers)` serializes the question and paper information for the overview prompt.
- `_build_prompt(audience, context)` asks for a short, plain-language overview grounded in abstracts.
- `_claims_schema(references)` creates a strict JSON schema that limits model citations to known sentences.
- `_content_stems(text)` extracts normalized distinctive word stems for a basic topic-drift check.
- `_clean_claims(raw_claims, sources)` discards malformed, duplicate, uncited, or weakly matched claims.
- `_is_supported(claim, sources)` checks whether cited sentences support a proposed overview claim.
- `_missing_question_terms(claim, question, sources)` detects distinctive terms taken from the question but absent from cited evidence.
- `_discusses(terms, claim, sources)` asks whether cited sentences discuss flagged terms, including equivalent wording.
- `_check_question_terms(claims, question, sources)` removes claims whose question-specific terms are not supported by their citations.
- `_check_support(claims, sources)` retains claims the support check confirms.
- `_format(claims, sources)` renders the overview and returns its claims and exact cited evidence.
- `explain_topic(question, papers, audience)` generates and validates a cross-paper overview, or returns `None` when it cannot verify a claim.

### `llm/paper_comparison.py` — compare selected ranked papers

- `is_comparison_request(question)` detects comparison requests and rank-only selections.
- `comparison_hint(count)` returns a suggested comparison prompt when at least two papers are available.
- `selected_ranks(question)` extracts paper numbers from the user's selection.
- `_comparison_schema(papers)` defines the structured response format and restricts evidence labels to sentences that exist in each abstract.
- `_display(value)` normalizes table text and escapes vertical bars for Markdown.
- `_resolve_excerpt(excerpt, preferred_label, sentences)` verifies that a proposed excerpt appears in a source sentence and resolves its label.
- `compare_papers(report, ranks, model)` compares two or three selected papers from the saved report, checks excerpts against their abstracts, and returns a Markdown table with citations.

### `llm/utils.py` — shared data and text helpers

- `load_data(name)` reads a JSON file from the project's `data` directory.
- `save_data(name, data)` writes JSON to the project's `data` directory.
- `load_text(name)` reads a text file from the project's `data` directory.
- `read_json(text)` parses JSON and returns an empty dictionary when the text is incomplete, invalid, or not a JSON object.
- `split_sentences(text)` splits text into sentences while preserving a configured set of common abbreviations.

## Project goals and evaluation

The assistant is evaluated on spoken-style questions with filler words, supplied one at a time as JSON requests in the batch format above. Test the system with questions of your own before submission.

The team should test:

- **5 questions without DOIs:** LitScout builds its own search and returns at least five real, relevant papers in ranked order.
- **3 questions with valid, relevant arXiv DOIs:** LitScout verifies each citation, retrieves its arXiv details, and includes it in the ranking when appropriate alongside papers from its own search.
- **2 questions with unrelated or broken arXiv DOIs:** LitScout explains why a real but irrelevant paper is excluded, or reports that a broken DOI has no matching paper. It should still return at least five relevant papers from its own search.

## Team repository workflow

1. **Choose a repository owner.** The owner forks or copies the starter repository to create the team's GitHub repository, invites every teammate as a collaborator, and shares the repository URL. Each teammate creates a free GitHub account if needed and accepts the invitation.
2. **Clone the team repository.** Each teammate clones it to their own computer. Each person copies their assigned tool file (for example, `llm/screener.py`) and test-case file (for example, `data/my_cases/screener.json`) into the clone.
3. **Test and contribute.** Each person runs their tool, commits their work under their own GitHub account, and pushes it to the team repository. Each teammate must also pull and merge teammates' commits, then push their own commits, following the class guidance.
4. **Integrate the tools.** Once the individual work is in the team repository, combine the tools into one working assistant. The team defines and divides the remaining work, supports one another, and makes sure each member can explain the code they committed.

Agentic coding tools such as Claude Code and OpenAI Codex are permitted, but each person must be able to describe their own contribution in their own words.

## Rubric

**Total: 28 points — peer evaluation (15) + technical submission (13).**

### Peer evaluation (15 points)

Evaluate each teammate, not yourself. Responses are confidential and will not be shared with teammates.

| Question | Answer |
|---|---|
| Name | Their full name |
| Proactively seeks solutions, moving the team forward | Number: 1–5 Likert scale |
| Communicates respectfully | Number: 1–5 Likert scale |
| Can be trusted to complete their assigned task on time | Number: 1–5 Likert scale |
| Knows how and when to ask for help | Number: 1–5 Likert scale |
| Strengths | What does this teammate do particularly well? Give at least one specific detail. |
| Weaknesses | What are specific ways this teammate could improve their contribution? Be constructive. |

Likert scale: **5** = strongly agree, **4** = somewhat agree, **3** = neutral, **2** = somewhat disagree, **1** = strongly disagree.

### Technical submission (13 points)

| Part | Points | Who | Full points when |
|---|---:|---|---|
| Git merge | 1 | Each person | The team repository history shows your own commits and at least one merge that joined teammates' commits with yours (for example, a `git pull` that resulted in a merge). |
| Code description | 2 | Each person | You describe, in your own words, the code you contributed, what it does, and how it works. |
| 5 questions without DOIs | 5 (1 each) | Whole team, shared equally | For each question, the assistant shows at least five real papers in ranked order, each with a working arXiv link and relevance to the question. |
| 3 questions with valid DOIs | 3 (1 each) | Whole team, shared equally | For each question, the assistant verifies every DOI, retrieves the paper's title and abstract from arXiv, and ranks at least five relevant papers; a supplied paper is included when appropriate. |
| 2 questions with unrelated or broken DOIs | 2 (1 each) | Whole team, shared equally | For each question, the assistant explains that a real but irrelevant paper was excluded, or that a broken DOI has no matching paper, and still shows at least five relevant ranked papers. |

All team members receive the same shared points for the ten research questions. The Git merge point and code-description points are awarded individually.
