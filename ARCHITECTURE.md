# LitScout architecture

This file describes how LitScout is built today: what each feature does, how a request moves through the program, what every file and function is for, and how the current code measures up against the Phase 3 rubric.

- **Code described:** branch `phase3-paper-comparison`, commit `fc3e263`, plus changes that were not committed when this was written: the web page's two-pane layout and its live view of a search in `web_app.py` (section 5.4), the new file `search_progress.py`, the way the tool call's question is cleaned in `main_chat.py` (section 5.2), `MIN_RELEVANCE` set back to 10 in `research_pipeline.py`, two new test files, and the matching lines of the README.
- **Use commit `809ad33` or a later one.** Commit `6b19388`, just before it, is not complete on its own. It has `main_chat.py` without the line in `llm/arxiv_api.py` that the file needs, so a first message that reads like a title ends with "Error: name 'start' is not defined". It also holds the first version of the routing fix; `809ad33` has the second (section 9.9, problems 2 and 10).
- **Checked on:** December 11, 2026, by reading every file and by running the program with `llama3.2`. Section 10 lists exactly what was run. The rubric analysis in section 9 was measured at commit `10c3b3b`; the note at its top says what has changed since.
- **Words used here:** "the model" means `llama3.2` running in Ollama. "Terminal" means the command line. "Was seen" means it happened in a run on that day.

Contents:

1. [LitScout in one paragraph](#1-litscout-in-one-paragraph)
2. [System flowchart](#2-system-flowchart)
3. [File structure](#3-file-structure)
4. [Features](#4-features)
5. [How the program flows](#5-how-the-program-flows)
6. [Shared data](#6-shared-data)
7. [Where the model is called](#7-where-the-model-is-called)
8. [Files and functions](#8-files-and-functions)
9. [Phase 3 rubric analysis](#9-phase-3-rubric-analysis), with the list of known problems in 9.9
10. [How this review was done](#10-how-this-review-was-done)
11. [Mac setup for arXiv](#11-mac-setup-for-arxiv)
12. [Context window](#12-context-window): what it is, how to see it, and what LitScout does when it fills up

## 1. LitScout in one paragraph

LitScout helps a researcher start a literature review. The researcher asks a question in everyday words. LitScout cleans up the question, searches arXiv, reads each abstract it finds, keeps the papers that fit, ranks them, and shows the best five, each with a link and a reason to read it. It also checks papers the researcher was told about: is each one real, and does it fit the question? After a search, the researcher can keep talking: ask about one of the papers, or compare two or three of them side by side. Every title, abstract, and link comes from arXiv. Every quote is copied from an abstract by the code, not typed by the model. The model is `llama3.2`, and it runs on the user's own computer through Ollama.

## 2. System flowchart

The chart shows the three ways to start LitScout, the parts they share, and the two outside services. Solid arrows are calls inside the program. Dotted arrows leave the program.

```mermaid
flowchart TD
    U(["Researcher"])

    subgraph E["Ways to start LitScout"]
        W["web_app.py<br/>web page (Streamlit)"]
        T["main_chat.py<br/>terminal conversation"]
        F["main_chat.py requests.json<br/>file mode"]
    end
    U --> W
    U --> T
    U --> F

    subgraph A["Conversation layer: main_chat.py"]
        R{"LitScout.chat()<br/>What kind of message?"}
        C["compare_recommendations()<br/>comparison table"]
        M["answer_from_memory()<br/>answer from the saved papers"]
        S["analyze_supplied()<br/>papers supplied as JSON"]
        TC["plan_tool_call(), run_tool_call()<br/>the model calls research or find_paper"]
        FP["find_paper()<br/>one named paper, looked up on arXiv"]
        L[("latest_report<br/>the last ranked papers")]
    end

    G["_general_chat() in web_app.py<br/>general chat"]

    T --> R
    R -- "comparison request" --> C
    R -- "follow-up or small talk" --> M
    R -- "new research" --> TC
    W -- "Search mode" --> TC
    TC -- "research(question)" --> P
    TC -- "find_paper(reference)" --> FP
    FP --> L
    F -- "question and recommended papers" --> P
    F -- "papers with their own text" --> S
    W -- "Search mode with a JSON upload" --> S
    W -- "reply after a search" --> M
    W -- "Chat mode: comparison request" --> C
    W -- "Chat mode: a question, once papers are found" --> M
    W -- "Chat mode: small talk, or no papers yet" --> G

    subgraph P["Search pipeline: run() in research_pipeline.py"]
        direction TB
        P1["Step 1: clarify_question"] --> P2["Step 2: build_queries"]
        P2 --> P3["Step 3: check_citation and screen<br/>each recommended paper"]
        P3 --> P4["Step 4: find_papers, screen, grade_papers<br/>up to 5 search rounds"]
        P4 --> P5["Step 5: rank and keep the top 5"]
        P5 --> P6["Steps 6 and 7: extract, summarize, explain"]
        P6 --> P7["explain_topic<br/>overview across the papers"]
        P7 --> P8["Step 8: Report"]
    end

    P --> L
    S --> L
    L --> C
    L --> M
    P8 --> OUT["format_report()<br/>report text shown to the researcher"]

    subgraph X["Outside the program"]
        O[("Ollama<br/>llama3.2")]
        AX[("arXiv API")]
    end

    P -. "ollama.generate()" .-> O
    S -. "ollama.generate()" .-> O
    P -. "web requests" .-> AX
    R -. "ollama.chat()" .-> O
    TC -. "ollama.chat() with tools" .-> O
    FP -. "ollama.generate()" .-> O
    FP -. "web requests" .-> AX
    C -. "ollama.chat()" .-> O
    M -. "ollama.chat()" .-> O
    G -. "ollama.chat()" .-> O

    OLD["main.py<br/>Phase 2 program with its own copy of run()"]
    U -.-> OLD
```

How to read it:

- **Three layers.** The entry points take the user's words. The conversation layer decides what kind of message it is and keeps the last report. The search pipeline turns one question into one report.
- **Two kinds of model call.** Everything that answers the user directly uses `ollama.chat()`. Every step inside a search uses `ollama.generate()`.
- **A search starts with a tool call.** In the terminal conversation and the web page, the model calls one of two tools: `research` for a question or a topic, or `find_paper` for one named paper. LitScout checks the call, shows it, and runs it. File mode calls the pipeline directly.
- **One memory.** `latest_report` holds the ranked papers of the last search. Follow-up answers and comparisons read from it, so they need no new search.
- **`main.py` is separate.** It is the Phase 2 program. Nothing else imports it, and it does not import `research_pipeline.py`.

## 3. File structure

```text
ls-baker/
├── main_chat.py               The program: terminal conversation and file mode
├── web_app.py                 The web page (Streamlit)
├── search_progress.py         Follows a running search, for the web page's short live view
├── research_pipeline.py       One search, from question to report
├── main.py                    Phase 2 program, with its own older copy of the search
├── llm/
│   ├── arxiv_api.py           Every request to arXiv (no model)
│   ├── verifier.py            Is a recommended paper real? (no model)
│   ├── clarifier.py           Clean up the spoken question
│   ├── search.py              Make search queries
│   ├── screener.py            Does a paper fit the question?
│   ├── rank.py                Grade how well a paper fits, from 0 to 100
│   ├── details.py             Task, data, method, and results, each with a quote
│   ├── summarizer.py          Three-point summary
│   ├── explainer.py           Plain-English explanation of one paper
│   ├── topic_explainer.py     Overview across the top papers
│   ├── paper_comparison.py    Side-by-side comparison of 2 or 3 papers
│   └── utils.py               Shared helpers: files, JSON, sentence splitting
├── tests/                     The unit tests. Run all of them with: python3 -m unittest
│   ├── __init__.py                Empty. It lets that command find the tests.
│   ├── test_paper_comparison.py   10 tests of comparison, with fixed model answers
│   ├── test_topic_explainer.py    14 tests of the overview, with fixed model answers
│   ├── test_tool_call.py          27 tests of the tool call and the one-paper lookup, with fixed answers
│   ├── test_context_window.py     7 tests of the context-window counts and warnings
│   ├── test_routing.py            42 tests of how the terminal conversation routes a message, with fixed answers
│   ├── test_search_progress.py    9 tests of the live view of a search, on the messages of a real search
│   └── test_web_app.py            8 tests of the web page, run without a browser, with fixed answers
├── score.py                   Phase 1 scoring script for five of the tools
├── data/
│   ├── cases.json             10 papers used by score.py
│   ├── my_cases/              30 more papers per tool, used by score.py
│   └── verifier_test.json     17 recommended-paper entries for llm/verifier.py
├── examples/
│   ├── request.json           One request with three recommended papers: the README's example
│   └── papers.json            Four papers with their abstracts, to upload on the web page
├── test2.json                 10 sample requests
├── TEST3.json                 3 sample requests
├── requirements.txt           Two lines: ollama>=0.6 and streamlit>=1.27
├── README.md
└── ARCHITECTURE.md            This file
```

What depends on what:

| File | Imports from this project |
|---|---|
| `web_app.py` | `main_chat` (`LitScout`, `MODEL`, `analyze_supplied`), `research_pipeline` (`run`, `format_report`), `llm.paper_comparison` |
| `main_chat.py` | `llm.paper_comparison`, and on first use `research_pipeline` |
| `research_pipeline.py` | `llm.arxiv_api`, `llm.clarifier`, `llm.details`, `llm.explainer`, `llm.rank`, `llm.screener`, `llm.search`, `llm.summarizer`, `llm.topic_explainer`, `llm.verifier` |
| `main.py` | The same `llm` tools as `research_pipeline.py`, except `llm.topic_explainer` |
| `llm/verifier.py` | `llm.arxiv_api`, `llm.utils` |
| `llm/paper_comparison.py`, `llm/topic_explainer.py` | `llm.explainer` (`label_sentences`); `topic_explainer` also uses `llm.utils` |
| Other `llm` tools | `llm.utils` only, or nothing |

## 4. Features

"Phase 2" means the feature existed in the Phase 2 program (`main.py`). "New" means it was added after that.

| Feature | Phase 2 or new | How the user reaches it | What comes back | Where it lives |
|---|---|---|---|---|
| Search and rank | Phase 2 | Any of the three ways to start | The cleaned-up question, the search queries, and up to 5 ranked papers. Each has a title, an arXiv link, "Why read it", key details (task, data, method, results) with a quote for each, a three-point summary, one quoted sentence, and a plain-English explanation. | `run` in `research_pipeline.py` |
| Check recommended papers | Phase 2 | File mode only: the `papers` list of a request | For each paper: `REAL_FITS` (it joins the ranking), `REAL_NOT_FIT` (with the reason), `BROKEN` (no such paper), or `UNCHECKED` (it could not be checked) | `llm/verifier.py`, then `_verify_and_screen` in `research_pipeline.py` |
| Requests from a file | Phase 2 | `python3 main_chat.py requests.json` | One report per request in the file | `main` in `main_chat.py` |
| Topic overview | New | Automatic, in every report that ranks 2 or more papers | Up to 5 short claims about what the papers say, each followed by the abstract sentences it rests on, such as `[#2 S3]`, and then those sentences in full | `llm/topic_explainer.py` |
| Terminal conversation | New | `python3 main_chat.py` | Each message is handled as a new search, a question about the papers already found, a comparison, or small talk | `LitScout.chat` in `main_chat.py` |
| Find one paper | New | The terminal conversation, or the web page's Search mode: send a paper's title, arXiv link, arXiv ID, or DOI | That one paper from arXiv: its title, link, a plain-English explanation, a quote, a summary, and key details. No overview and no offer to compare, because one paper is not a list of suggestions. If the paper is not found, the reason, and for a title the closest titles on arXiv. | `find_paper` in `main_chat.py` |
| Tool call | New | Automatic, at the start of every search in the terminal conversation and in the web page | The model calls a function: `research(question)` for a question or a topic, or `find_paper(reference)` for one named paper. LitScout checks the call, runs it once, and shows it: a progress line in the terminal; a status box, a chat line, and a caption in the library on the web page. | `plan_tool_call` and `run_tool_call` in `main_chat.py` |
| Context-window display | New | Automatic: a bar in the web page's sidebar, and a warning line in the terminal | How many tokens the last reply used out of its window, and a warning to start a new conversation when the window is almost full or full | `context_usage` and `context_warning` in `main_chat.py`; the sidebar in `web_app.py` |
| Follow-up questions | New | In the terminal conversation or the web page's Chat mode, after a search: "explain paper 2 in plain words" | An answer written from the saved abstracts. For one named paper, the reply starts with "Essay 2:" and the paper's title. | `answer_from_memory` in `main_chat.py` |
| Compare papers | New | In the terminal or the web page, after a search: "compare 1, 3" | A table with one column per paper and four rows: research question, method, data or setting, reported finding. Each cell is a quote with its sentence label, such as (#1 S3). | `llm/paper_comparison.py` |
| Web page | New | `python3 -m streamlit run web_app.py` | Two panes that fill the window and scroll on their own. On the left, a chat with a Chat mode and a Search mode, its input box, and at its top a list of the latest papers by number. On the right, a "Research library" with every paper found, the overview, and a button to download each report. | `web_app.py` |
| Supplied papers | New | Web page: upload a JSON list of papers. File mode: a request with `top_papers`. | The supplied papers graded and ranked against the question, with no arXiv search and no check that the papers are real | `analyze_supplied` in `main_chat.py` |

## 5. How the program flows

### 5.1 Starting the program

| Command | What happens |
|---|---|
| `python3 main_chat.py requests.json` | `main()` reads the file with `_read_requests`. For each request it makes a new `LitScout` and calls `batch_research`, which calls `run(question, papers)` or `analyze_supplied(question, papers)`, then prints `format_report(report)`. |
| `python3 main_chat.py` | `main()` loops: read a line after `You:`, call `LitScout.chat(line)`, print the reply. `reset` starts a new `LitScout`. `quit` or `exit` stops. |
| `python3 -m streamlit run web_app.py` | Streamlit runs the script again after every message. One `LitScout`, the chat shown so far, and the reports are kept in `st.session_state`. See 5.4. |
| `python3 main.py requests.json` | The Phase 2 program. It uses its own copy of `run` inside `main.py`, with different search settings and no overview. |
| `python3 main.py` | The Phase 2 question-and-DOI prompt. No conversation. |

### 5.2 One message in the terminal conversation

This is `LitScout.chat(message)`.

```mermaid
flowchart TD
    A(["One message typed in the terminal"]) --> B{"is_comparison_request()"}
    B -- "yes" --> C{"At least 2 ranked papers,<br/>and 2 or 3 valid ranks named?"}
    C -- "no" --> C1["Reply that says what to type"]
    C -- "yes" --> C2["compare_papers()<br/>one ollama.chat() call"]
    C2 --> C3["Comparison table"]
    B -- "no" --> N{"Does the message name one paper outright?<br/>a DOI, a link, a quoted title"}
    N -- "yes" --> F
    N -- "no" --> D{"classify_intent()"}
    D -- "NEW_RESEARCH" --> E{"Does the message name a topic?"}
    E -- "no, and there is no earlier topic" --> E1["Reply: What research topic would you<br/>like me to search for?"]
    E -- "no, so reuse the last topic" --> F
    E -- "yes" --> F["plan_tool_call()<br/>ollama.chat() with the tools research and find_paper"]
    F --> F1{"One paper? It is named outright,<br/>or arXiv has a paper with exactly this title"}
    F1 -- "yes" --> P1["run_tool_call()<br/>find_paper(reference)"]
    P1 --> P2["The one paper, or why it was not found<br/>no overview and no comparison hint"]
    F1 -- "no" --> G["run_tool_call()<br/>research(question)"]
    G --> H["format_report(), then the comparison hint<br/>when 2 or more papers are ranked"]
    D -- "FOLLOW_UP" --> I["answer_from_memory()<br/>ollama.chat() with the abstracts"]
    D -- "GENERAL_CHAT" --> J["answer_from_memory()<br/>ollama.chat() with no papers"]
```

**How `classify_intent` decides.** It returns one of three routes: `NEW_RESEARCH` (start a search), `FOLLOW_UP` (answer from the papers on screen), or `GENERAL_CHAT` (small talk). The first rule that matches wins. Rules 1 to 4 and 6 to 8 are text patterns and never ask the model.

1. **The message asks for a search in so many words.** It asks to change topic ("I want to change my research topic to robotics", "new topic: ..."). Or it has "find", "search for", "look for", "look up", "retrieve", "fetch", or "get me", followed by "papers", "essays", "articles", "studies", "publications", "literature", or "a paper", with only words such as "me", "some", "five", "more", or "the latest" in between. Either way: `NEW_RESEARCH`. A message that says "don't search" never matches this rule, rule 3, or rule 8.
2. **It names a paper by rank:** "paper 2", "the second paper", "the last article", and, when papers are on screen, "number 2" or "#3": `FOLLOW_UP`.
3. **It asks for more papers or other papers:** "any other papers?", "show me different ones", "anything newer?": `NEW_RESEARCH`. "The other papers" does not count, because those are the papers on screen.
4. **It is small talk** (`is_small_talk`): `GENERAL_CHAT`. Small talk is a message made only of greetings, thanks, and short reactions ("hi", "cool, thanks", "ok great"); or "are you a bot?"; or a question such as "who are you?", "what can you do?", or "how are you?" that names no subject.
5. **No papers are on screen yet.** There is nothing to follow up on, so the message is a search or small talk.
   - A message that names no subject is `GENERAL_CHAT`: "how does this work?", "help", "heyyy whats up", "can you help me with my literature review?". A message names a subject when it has at least one word that is not in `NOT_SUBJECT_WORDS`.
   - A message that names a subject is `NEW_RESEARCH`, after one check. If the message has a word that can point at LitScout itself ("you", "your", "search", "arxiv", "this", "here", "do I", "can I"), the model is asked whether the message is about LitScout or about a research subject (`ABOUT_LITSCOUT_PROMPT`). "How long does a search usually take?" is about LitScout: `GENERAL_CHAT`. "How do you train a neural network with little data?" is about a subject: `NEW_RESEARCH`. The filler "you know" does not count as such a word, so the 12 sample questions are searched with no model call.
6. **The message says "don't search":** `FOLLOW_UP`.
7. **It points at the papers on screen or at an earlier answer:** "these papers", "which paper", "the authors", "the first one", "any of them", "that approach", "you said", "your summary": `FOLLOW_UP`.
8. **It starts with a request to search, or it asks for papers on a topic:** "search for quantum annealing", "ok, now look up graph neural networks", "show me some papers on topological qubits", "I also need literature on federated learning": `NEW_RESEARCH`. "Can you look up whether ..." does not count: it asks about something already said.
9. **Every other message goes to the model step** (`_same_topic_or_new`).

**The model step: the current topic, or a new one?** After a search, a plain question can be about the papers ("what are the main limitations?") or about a new subject ("how does CRISPR gene editing work?"). No pattern can tell these apart, so the model is asked. Its answer is not trusted on its own, because a wrong new search takes minutes and replaces the papers on screen. A search starts only when every check agrees:

1. The model reads the current topic, the titles of the papers, and the message with its filler words removed. It answers `SAME`, `NEW`, or `CHAT` (`SAME_TOPIC_PROMPT`). `CHAT` gives `GENERAL_CHAT`. `SAME`, or an answer that is none of the three, gives `FOLLOW_UP`.
2. After `NEW`, a message with a word that can point at LitScout ("you", "search", "arxiv") gets the same check as in rule 5: is it about LitScout itself? If it is: `GENERAL_CHAT`. This keeps "can you search stuff outside of arxiv too?" from starting a search.
3. The model is asked to name the subject of the message in a few words, or to write `NONE` (`SUBJECT_PROMPT`). `NONE` gives `FOLLOW_UP`.
4. The code compares the subject's words with the papers on screen: their titles, abstracts, summaries, and explanations, and the question that was searched. Word endings do not count, so "errors" matches "error". If the papers already use every word, the message is about the current topic: `FOLLOW_UP`. Only a subject with at least one word that the papers do not use gives `NEW_RESEARCH`.

When Ollama cannot be reached, rule 5 searches and the model step answers `FOLLOW_UP`.

**Why the model does not decide alone.** Three ways of asking it were tried on 67 messages sent after a search, none of which the patterns decided. The earlier short prompt answered `FOLLOW_UP` for all 67, so no new topic was ever searched. `SYSTEM_PROMPT` answered `NEW_RESEARCH` for 66 of the 67, so nearly every question about the papers would have started a search. A prompt with the three choices `SAME`, `NEW`, and `CHAT` got 49 right, and it still called "what does that mean?" a new topic. Having the model name the subject, and having the code compare that subject with the papers, removed those mistakes. Section 9.9 gives the measurements under problems 2 and 10.

**How a new search runs: the tool call.**

1. **Pick the text to search.** `_search_text` takes the user's own words, with "change my topic to" cut from the front and "find me some papers" cut from the end. If the message names no subject at all ("find me some papers", "Great, find me five more papers."), the last topic is used again. If there is no last topic, the reply is "What research topic would you like me to search for?" and nothing runs. A request to change topic that names no new one ("let's change the topic") gets the same reply, and the old topic is not searched again.
2. **Ask the model to call a tool.** `plan_tool_call` sends that text to `ollama.chat()` with two tools. `research(question)` is for a question or a topic. `find_paper(reference)` is for one named paper: a title, an arXiv link, an arXiv ID, or a DOI. The system message tells the model to call exactly one of them, once. The reply is capped at 120 tokens.
3. **Check which function fits.** The model's choice is not the last word. `find_paper` runs when the message names one paper outright (a DOI, a link, an ID, a title in quotes, or wording such as "find the paper ..."), or when arXiv has a paper with exactly the title that was typed. Otherwise `research` runs. LitScout asks arXiv about the title when the model called `find_paper`, or when the text has 4 or more words and is not worded as a question. Section 5.8 describes the lookup.
4. **Clean the question.** For `research`, the question that is searched is the user's own words without the filler words ("umm", "like", "you know"). The model does the cleaning, and each version it gives is used only if it is a faithful copy: the user's words with nothing removed but filler words.
   - **First, the question in the model's tool call.**
   - **If that version dropped, added, or changed other words, the model is asked once more,** in a plain request with no tools (`CLEAN_QUESTION_PROMPT`): rewrite the question without its filler words, and keep every other word. The call's `note` then reads "The model cleaned the question in a second request, because its tool call changed other words."
   - **If that version is not a faithful copy either, LitScout removes the filler words itself** with `_without_fillers`, and the `note` says so.
   - **The model's version gets that same cleanup at the end,** because the model sometimes leaves a filler in ("how do chatbots, like, look up ...").
   - A message with no filler words is searched as it is.

   Whenever the call that runs is not exactly the model's own, the call's `note` says why.
5. **Show the call.** The terminal prints it, for example `[LitScout] Tool call: research(question="how do self-driving cars see the road when it snows")`. Section 5.4 says how the web page shows it.
6. **Run it once.** `run_tool_call` calls the function through `self.tools`. Only the model's first call is used, so one message starts one search.
7. **Give the report to the user.** The report records the call (`tool_call`), the question that was searched (`search_question`), and, as `original_question`, what the user typed. The comparison hint is added only to a ranked list of 2 or more papers. The model's call and a short result are also added to `messages`, as an `assistant` message with `tool_calls` and a `tool` message. Later answers do not read those two messages.

A message that names one paper outright skips `classify_intent` and goes straight to step 2.

**Why the check is strict.** In a trial on 24 messages, the model called the tool 23 times, and 15 of its questions were faithful copies. The others had dropped or added words, and that changes what is searched. For "how to prevent heart attack" the model passed "prevent heart attack", which the question cleaner then turned into "What is the cause of a heart attack?". With an earlier wording of the prompt, the model also added things the user never said ("AI tools like Deep Dream or Prisma").

**Why the model is asked twice.** On 35 spoken questions, the question in the model's tool call was a faithful copy 15 times. Most of the other 20 were cut short at an apostrophe: for "so, uh, how can a bunch of phones, like, train an AI model together without, um, sharing people's private data?" the tool call held "how can a bunch of phones train an AI model together without sharing people". Asked again in a plain request, the model gave a faithful copy for 15 of those 20. So the model cleaned 30 of the 35 questions, and LitScout's own cleanup handled the other 5. All 35 questions that would be searched were faithful copies with no filler words left.

**Why the report is not sent back to the model.** The usual tool-call pattern returns the tool's result to the model, which then writes a closing reply. That was tried. In 8 of 8 tries the closing reply contained paper records the model had made up, and one reply with no length cap never ended. So the `research` tool returns its report straight to the user, and the list of papers always comes from the code.

**How a follow-up is answered.** `answer_from_memory` builds a JSON object with the topic, the ranks the user named, the chosen papers, and the question. It sends that to `ollama.chat()` with a prompt that tells the model to use only the supplied abstracts.

- If the user named ranks, only those papers are sent, and earlier messages are left out.
- If a named rank does not exist, the code replies "The requested paper is unavailable. Available ranks: ..." without calling the model.
- If the user named exactly one rank, the code itself writes the heading: "Essay", the rank, and the paper's title.
- If the user named no rank, all ranked papers and up to 7 earlier messages are sent.
- For small talk (`GENERAL_CHAT`), no papers are sent, but the same prompt and up to 7 earlier messages are.

### 5.3 One search

This is `run(question, user_entries)` in `research_pipeline.py`. Every model call in it is `ollama.generate()`. A step that fails adds a line to the report's `warnings`, and the run goes on. The step names below are the ones the code prints ("Step 1/8", ...).

```mermaid
flowchart TD
    S(["Question, plus optional recommended papers"]) --> A["Step 1: clarify_question<br/>clean question and screening criteria"]
    A --> B["Step 2: build_queries<br/>3 to 5 search queries"]
    B --> C{"Recommended papers?"}
    C -- "yes" --> D["Step 3: check_citation asks arXiv,<br/>then screen each real paper"]
    D --> D1["Status: real_fits, real_not_fit,<br/>broken, or unchecked"]
    D1 --> E
    C -- "no" --> E["Step 4: find_papers on arXiv"]
    E --> F["screen each paper, then<br/>grade_papers each paper that fits"]
    F --> G{"Do 5 papers fit?"}
    G -- "yes" --> K
    G -- "no, and rounds are left" --> H["build_queries again, given<br/>the queries already tried"]
    H -- "new queries" --> E
    H -- "none, or it failed" --> I
    G -- "no, and no rounds are left" --> I["Grade the screened-out papers<br/>and keep those graded 75 or more"]
    I --> K["Step 5: sort by grade, keep the top 5"]
    K --> L["Steps 6 and 7: extract, summarize,<br/>and explain each of the top 5"]
    L --> M["explain_topic<br/>overview across the papers"]
    M --> N(["Step 8: Report, then format_report"])
```

- **Step 1: clean up the question.** `clarify_question` removes filler words and writes the screening criteria. If the cleaned question starts with a different question word than the original ("how" became "what"), the original question is used.
- **Step 2: make search queries.** `build_queries` returns 3 to 5 queries of 2 to 5 words. If it fails, `fallback_query` builds one query from the question's own words, with no model.
- **Step 3: check recommended papers.** For each entry, `check_citation` asks arXiv. A real paper is then screened against the question. If the screener says no, the paper is graded once, and a grade of 90 or more keeps it. The status becomes `real_fits` or `real_not_fit`. A `broken` or `unchecked` paper never enters the ranking.
- **Step 4: search and screen, in up to 5 rounds.**
   - `find_papers` runs the round's queries and mixes the results: the first result of each query, then the second of each, and so on. Round 1 takes up to 12 results per query and 30 papers in all. Later rounds take up to 17, 22, 27, and 30 per query, and 24 papers in all. At most 126 papers are screened in one run.
   - Each paper goes to `screen`. A paper that fits is graded at once with `grade_papers`, and dropped if its grade is below 10.
   - **Screening stops the moment 5 papers fit.** Papers later in the list are never looked at.
   - If arXiv cannot be reached, the search stops and a warning is added.
   - Before the next round, `build_queries` is called again with the queries already tried and up to 8 reasons papers were screened out. Queries that only reorder earlier words are dropped. If it fails, or gives nothing new, the search stops and a warning is added.
- **Second chance.** If fewer than 5 papers fit, every screened-out paper is graded, and those graded 75 or more are added.
- **Step 5: rank.** Sort by grade, highest first. On equal grades a recommended paper comes first; after that the order is by arXiv ID. Keep the top 5.
- **Steps 6 and 7: read the top 5.** `extract`, `summarize`, and `explain` run on each.
- **Overview.** `explain_topic` runs on the top papers when there are 2 or more (see 5.6).
- **Step 8: finish.** Each recommended paper gets its rank. One that fits but ranks below 5 gets the message "The paper is real and relevant, but five other papers ranked higher." `run` returns the Report, and `format_report` turns it into text.

### 5.4 The web page

This is `web_app.py`. The page has a mode, kept in `st.session_state.mode`: not chosen yet, `chat`, or `search`.

```mermaid
flowchart TD
    A(["Message typed in the web page"]) --> B{"Current mode"}
    B -- "not chosen yet" --> C{"What was typed?"}
    C -- "Chat" --> C1["Mode becomes chat"]
    C -- "Search" --> C2["Mode becomes search"]
    C -- "anything else" --> C3["Reply: Please type Chat or Search"]
    B -- "chat" --> D{"What was typed?"}
    D -- "Search Article" --> C2
    D -- "a comparison request" --> D1["agent.compare_recommendations()"]
    D -- "a request to find papers,<br/>or a DOI or an arXiv link" --> D3["Fixed reply: type Search Article first"]
    D -- "any other question,<br/>once papers are found" --> D4["agent.answer_from_memory()<br/>ollama.chat() with the abstracts"]
    D -- "small talk, or no papers yet" --> D2["_general_chat()<br/>ollama.chat() without the papers"]
    B -- "search" --> E{"JSON file uploaded?"}
    E -- "yes" --> E1["analyze_supplied()"]
    E -- "no" --> E2["plan_tool_call(), then run_tool_call()<br/>shown as Tool call: research(...) or find_paper(...)"]
    E2 -- "find_paper" --> H["Reply: the one paper, or why it was not found<br/>no overview and no comparison hint"]
    E2 -- "research" --> F["Report added to the Research library"]
    E1 --> F
    F --> G["Reply: agent.answer_from_memory(), then the overview and<br/>the comparison hint when 2 or more papers are ranked"]
    G --> C1
    H -- "found" --> C1
```

**The layout.** The page is two panes that fill the window, next to Streamlit's sidebar. Each pane scrolls on its own, and the page itself does not scroll.

- **The chat pane, on the left,** has three parts from top to bottom: the list "Papers you can ask about", the messages, and the input box. Only the messages scroll, and they move to the newest message after every reply.
- **The list "Papers you can ask about"** appears once a report has ranked papers. It shows the papers of the latest report by number, and each title is a link. These are the papers that "paper 2" and "compare 1, 3" mean. Clicking its heading folds the list away, and it stays folded while the chat goes on.
- **The library pane, on the right,** holds the "Research library". It keeps its scroll position while the user chats.
- **The input box is inside the chat pane.** Streamlit pins a chat input to the bottom of the whole page only when it is outside every container.
- **How the panes get their size.** Each pane is a container with a key: `chat_pane`, `chat_messages`, `library_pane`, and `pinned_papers`. Streamlit turns a key into the CSS class `st-key-<key>`. `PAGE_CSS` uses those classes to make both panes as tall as the window, and to give the messages the room that the list and the input box leave.
- **On a narrow window,** such as a phone, Streamlit puts the library pane under the chat pane, and the page scrolls.
- **On an older Streamlit** that does not know keys or fixed heights for containers, `_box` falls back to a plain container. The page then works, but the panes do not fill the window.

1. A new conversation starts with "Welcome to LitScout, Do you want to chat with me or search for ArXiv articles? (please type in Chat or Search)". Until the user types `Chat` or `Search`, every other message gets "Please type **Chat** or **Search** to choose a mode."
2. **Search mode** takes exactly one message as the research question.
   - With an uploaded JSON file, `analyze_supplied` ranks the uploaded papers. With no file, the search goes through the tool call of section 5.2: `agent.plan_tool_call(question)`, then `agent.run_tool_call(call)`. No recommended papers are passed, so nothing is checked against arXiv as a citation.
   - **The page shows the tool call in three places.** While the search runs, a status box reads "Tool call: research" with the call inside it, such as `research(question="how do self-driving cars see the road when it snows")`. The chat reply then starts with the same line, after "**Tool call:**". The Research library repeats it as a caption under the report's heading. The note about the call, when there is one, is in the chat reply only, in italics under that line. It says, for example, that the model cleaned the question in a second request, or that LitScout ran the tool without a call from the model (section 5.2, step 4).
   - **The status box shows the search as it runs.** Under the call, a few lines of small print are rewritten in place at every step: the step in bold ("Searching arXiv, round 2 of at most 5"); "Searching for:" with the question as the question cleaner left it; "Keywords:" with the keyword sets of the current round; and a count such as "3 of 5 papers found · 12 screened · Screening paper 9 of 20: ...". `SearchProgress` in `search_progress.py` builds these lines from the search's progress messages. `_watching_search` in `web_app.py` hands it each message by wrapping `research_pipeline.progress` for the length of the search, so the terminal still gets every line.
   - **The library keeps a record of the search.** Under the heading of each search, a folded box "How this search ran" holds the question that was searched, every keyword set, and one line of counts, such as "Search rounds: 2 · papers screened: 15 · papers ranked: 5". A report from an uploaded file, or for one named paper, has no keywords, so it gets no such box.
   - **One named paper.** When the tool call is `find_paper`, the reply is that paper as `format_lookup` lays it out: title, link, plain-English explanation, quote, summary, and key details. There is no overview and no comparison hint. The paper joins the Research library, and the mode goes back to `chat`. If the paper was not found, the reply says why, nothing is added to the library, and the page stays in Search mode.
   - **A ranked list.** The report is added to the "Research library" column on the right. The chat reply is written by `agent.answer_from_memory(question, "FOLLOW_UP")`: the model answers the research question from the ranked abstracts. The overview text and the comparison hint are added after it, and only when 2 or more papers were ranked. If no paper was ranked, the reply is `format_report(report)`. The mode goes back to `chat`.
3. **Chat mode.**
   - `Search Article` switches to Search mode.
   - A comparison request goes to `agent.compare_recommendations`, the same code the terminal uses.
   - A request to find papers ("find me papers about ..."), or a message with a DOI or an arXiv link, gets a fixed reply: "I can search arXiv for that. Type **Search Article** first. Then send your question, or one paper's title, link, or DOI." The chat never searches, and it never lists papers of its own.
   - **Once a search has found papers, any other message that is not small talk is answered from those papers.** It goes to `agent.answer_from_memory(question, "FOLLOW_UP")`, the same code the terminal uses, so "explain paper 2 in plain words" explains paper 2.
   - Small talk (a greeting, thanks, a question about LitScout itself), and every message before the first search, goes to `_general_chat`. It sends `ollama.chat()` a short system prompt and the last 12 general-chat messages, with no papers. The text `(If you want to search for ArXiv Articles, then type "Search Article")` is added to every reply.
4. **The sidebar** has a "New conversation" button, a check box "Find or add research papers" (when it is off, Search mode replies "Research is turned off."), the JSON upload, and a "Context window" bar: the tokens the last reply used out of its window, such as "660 of 4,096 tokens (16%)". Section 12 explains it.
5. **Context warnings.** After the last message, the page shows a warning when the last reply used 80% or more of its window, and an error when the window is full. Both say that the oldest messages are cut off and ask the user to click "New conversation".
6. **Several passes per message.** The script saves the user's message and reruns, reruns once more so the message is on screen, and only then does the work and reruns to show the reply. While the work runs, the "Choosing a tool…" spinner and the tool-call status box are drawn in the chat pane, under the last message.

The page does not use `LitScout.chat` or `classify_intent`. The user picks the mode by typing a word. In Chat mode two simple checks in `main_chat.py`, `asks_to_search` and `is_small_talk`, decide who answers a message.

### 5.5 A comparison

This is `compare_recommendations` in `main_chat.py`, then `compare_papers` in `llm/paper_comparison.py`.

1. The latest report must hold at least 2 papers, and the message must name 2 or 3 different ranks that exist. If not, the reply says what to type, and the model is not called.
2. Each chosen abstract is split into labeled sentences (`S1`, `S2`, ...).
3. One `ollama.chat()` call is made. Its answer format only allows, for each paper and each of the four rows, a sentence label of that same paper (or `NONE`) and a short excerpt.
4. The code checks each excerpt. It must appear word for word in a sentence of that same paper. If the model gave the wrong label but the excerpt is found in exactly one sentence, the label is corrected. If the excerpt is not found, the whole cited sentence is shown instead.
5. A cell with nothing usable falls back to the quote that `extract` found for that row during the search. If there is none, the cell says "No verified excerpt for this field".
6. The reply is the table, then "Suggested first read" if the model picked one, then "Abstract evidence": every cited sentence in full.

### 5.6 The topic overview

This is `add_topic_overview` in `research_pipeline.py`, then `explain_topic` in `llm/topic_explainer.py`. It runs at the end of every search and every supplied-papers run that ranks 2 or more papers. Setting `ENABLE_TOPIC_OVERVIEW = False` turns it off.

1. Every abstract sentence of the ranked papers gets a reference, such as `#2 S3` (paper 2, sentence 3).
2. One `ollama.generate()` call asks for up to 5 short claims. Its answer format only allows citations that are real references.
3. The code drops a claim that is malformed, repeated, shorter than 4 or longer than 45 words, or that shares fewer than 2 distinctive words with the sentences it cites.
4. If a claim uses words from the research question that its cited sentences lack, one more model call asks only whether those sentences discuss those words. If not, the claim is dropped.
5. One model call per remaining claim asks whether the cited sentences support it. Unsupported claims are dropped.
6. If no claim is left, the whole thing is tried once more with a request for simpler claims. If still none, there is no overview, and the report gets the warning "Topic overview skipped: no claim could be verified against the abstracts."
7. The result has `text` (the claims, each followed by its references), `claims`, and `evidence` (each reference with its exact sentence). The report prints it under "OVERVIEW ACROSS THESE PAPERS".

### 5.7 Supplied papers

This is `analyze_supplied(question, papers)` in `main_chat.py`.

1. Each paper must be a JSON object with text (`paper_text`, `abstract`, or `content`) and a link (`link`, `url`, or `URL`). If one is missing, the function raises `ValueError("Paper N requires content and URL.")`. The web page also requires a `title`.
2. `grade_papers` grades every paper against the question. The papers are sorted by grade, and the top 5 are kept.
3. `extract`, `summarize`, `explain`, and the overview run on those papers.
4. The report has no cleaned question, no search queries, and no citation checks. The papers are not screened and are not checked against arXiv.

In file mode a request counts as supplied papers when it has a `top_papers` list, or when **every** item of `papers` is an object that carries `paper_text`, `abstract`, or `content`.

### 5.8 Looking up one paper

This is `find_paper(reference)` in `main_chat.py`. It runs when the tool call of section 5.2 settles on one paper. It asks arXiv for that paper and never searches a topic.

| What was sent | What `find_paper` does | The reply |
|---|---|---|
| An arXiv DOI, an arXiv link, or an arXiv ID | `parse_arxiv_id`, then `fetch_paper` | The paper. If arXiv has no such paper: "No paper exists on arXiv with this DOI, link, or ID." |
| A DOI of another publisher | Nothing is asked | "This is not an arXiv DOI, so the paper cannot be looked up on arXiv." |
| A title | `search_by_title`, then the paper whose title is exactly the one sent. Capital letters, accents, punctuation, and spaces do not count. | The paper. If no title matches exactly: "No arXiv paper has exactly this title.", and the closest titles on arXiv with their links. |
| Anything, when arXiv cannot be reached | | "arXiv could not be asked, so the paper could not be looked up." with the cause |

When the paper is found, `extract`, `summarize`, and `explain` run on it, as they do on a ranked paper. The result is a Report of the kind `paper_lookup`, with that one paper at rank 1.

What the user sees is laid out by `format_lookup`: "Found on arXiv:" and the title, the link, the plain-English explanation, a quote, the summary, and the key details. A lookup never gets an overview across papers or the offer to compare. Those belong to a list of suggested papers.

After a lookup the paper is the latest report, so follow-up questions are about it. When nothing was found, the earlier papers stay the latest report.

**Why a title is checked against arXiv.** A bare title such as "Attention is All You Need" used to be cleaned into the question "What is Attention is All You Need?" and searched as a topic. The real paper was never fetched, two other papers were ranked, and the reply described one of them as "the paper you requested". In a trial on 24 messages the model chose the right tool 22 times; it missed a title typed in lowercase letters. So the code also asks arXiv whether a paper has exactly that title.

## 6. Shared data

All of these are plain Python dictionaries.

- **Paper:** `arxiv_id`, `title`, `abstract`, `link`, `paper_text`, `source` (`"user"` or `"search"`). Later steps add `screening`, `grade`, `reason`, `rank`, `details`, `summary`, `explanation`, `quote`. A paper found by `find_papers` in `research_pipeline.py` also has `search_query`. A supplied paper has `id` (its position in the list) and no `arxiv_id`.
- **`paper_text`:** the abstract with one numbered sentence per line: `"[S1] ...\n[S2] ..."`. Every tool reads this, and the labels are how quotes are looked up.
- **CitationCheck:** `doi`, `status`, `message`, `mismatches`, `paper`, `rank`. `check_citation` sets `status` to `real`, `broken`, or `unchecked`. `run` changes `real` to `real_fits` or `real_not_fit`.
- **Report:** `original_question`, `clarified_question`, `is_clear`, `note`, `queries`, `citation_checks`, `ranking` (the top 5 Papers), `warnings`, `topic_overview`. A supplied-papers report has only `original_question`, `clarified_question`, `is_clear`, `ranking`, `warnings`, and `topic_overview`. A report that came through a tool call also has `search_question` (the question the tool searched, or the paper's title after a lookup) and `tool_call`, and its `original_question` is what the user typed.
- **Lookup report:** a Report with `kind` set to `"paper_lookup"`, at most one paper in `ranking`, no `topic_overview`, and `lookup`: the `reference` that was sent, a `status` (`found`, `not_found`, or `unchecked`), a `message`, and the `closest` titles when a title did not match.
- **Tool call:** `name` (the function: `"research"` or `"find_paper"`), `arguments` (what it is run with), `text` (the call as one line, such as `research(question="...")`), `called_by_model` (true when the model called this same function), `note` (why the call is not exactly the model's own, or empty), `user_message`, and `reused_topic`. The report keeps the first five.
- **Context usage:** `label` (which call), `read` (tokens the model read), `written` (tokens it wrote), `used` (their sum), and `limit` (the call's context window).
- **Topic overview:** `None`, or `text`, `claims` (each with `text` and `citations`), and `evidence` (reference to sentence).
- **Request file:** a list of `{"question": "...", "papers": [...]}`. One request object on its own is also accepted. Each item of `papers` is a DOI string, or an object with some of `doi`, `title`, `abstract`.
- **Upload file for the web page:** a list of `{"title": "...", "abstract": "...", "url": "..."}`. An object with a `top_papers` or `papers` list is also accepted.

## 7. Where the model is called

Every call uses `llama3.2`.

| Where | Call | Answer format | Options |
|---|---|---|---|
| `_about_litscout` in `main_chat.py` (rules 5 and 9 of `classify_intent`) | `ollama.chat()`, only for a message with a word such as "you" or "search" | One word: `TOOL` or `TOPIC` | temperature 0, at most 8 tokens |
| `_same_topic_or_new` in `main_chat.py` (rule 9 of `classify_intent`) | `ollama.chat()`, once, and once more after the answer `NEW` | One word (`SAME`, `NEW`, or `CHAT`); then the subject in a few words, or `NONE` | temperature 0, at most 8 tokens, then at most 24 |
| `_model_tool_call` in `main_chat.py` (the `research` and `find_paper` tools) | `ollama.chat()` with `tools` | A tool call | temperature 0, at most 120 tokens |
| `_model_cleaned_question` in `main_chat.py` (step 4 of the tool call) | `ollama.chat()`, only when the question in the tool call was not a faithful copy | The question without its filler words, as text | temperature 0, at most 160 tokens |
| `answer_from_memory` in `main_chat.py` | `ollama.chat()` | Free text | temperature 0, `num_ctx` 16384 (`ANSWER_NUM_CTX`) |
| `compare_papers` in `llm/paper_comparison.py` | `ollama.chat()` | JSON that must match a schema | temperature 0, `num_ctx` 12288 |
| `_general_chat` in `web_app.py` | `ollama.chat()` | Free text | temperature 0, `num_ctx` 4096 (`CHAT_NUM_CTX`) |
| `clarify_question` | `ollama.generate()` | JSON | temperature 0 |
| `build_queries` | `ollama.generate()` | JSON that must match a schema | temperature 0 |
| `screen` | `ollama.generate()` | JSON | temperature 0, at most 500 tokens |
| `grade_papers` | `ollama.generate()` | JSON that must match a schema | temperature 0, at most 300 tokens |
| `extract` | `ollama.generate()` | JSON | at most 500 tokens. No temperature is set, so this is the one step that can change from run to run. |
| `summarize` | `ollama.generate()` | JSON | temperature 0, seed 42 plus the try number, at most 500 tokens |
| `explain` | `ollama.generate()`, twice per try | JSON that must match a schema | temperature 0, seed 42, at most 250 tokens (40 for the support check) |
| `explain_topic` | `ollama.generate()`, once for the claims and once or twice per claim | JSON that must match a schema | temperature 0, seed 42, `num_ctx` 8192, at most 700 tokens (40 for each check) |

`find_paper` makes no model call of its own. It runs `extract`, `summarize`, and `explain` on the one paper.

`classify_intent` asks the model nothing when one of its patterns decides. In independent set 2 (section 9.9, problem 10), a pattern decided 32 of the 40 first messages and 32 of the 60 messages sent after a search.

No model is used by `llm/arxiv_api.py`, `llm/verifier.py`, `format_report`, `format_lookup`, or the code that looks up every quote.

**One side effect of the mixed `num_ctx` values.** Ollama loads the model again each time a call asks for a different context size. Its log for the test runs shows "reloading model ... runner options changed" each time the program moved between a call with no `num_ctx` (4096 on this computer) and a call with 8192, 12288, or 16384. Each reload took about 1 second here. Section 12 explains the context window and what happens when it fills up.

## 8. Files and functions

Each table lists every function in the file. "Problem N" points to the numbered list in section 9.9.

### `main_chat.py`: the program (1,062 lines)

The terminal conversation, the file mode, the tool call, the one-paper lookup, the context-window counts, and the choice between search, follow-up, and comparison.

| Name | Input | Output and behavior |
|---|---|---|
| `MODEL` | | `"llama3.2"`, used for every `ollama.chat()` call |
| `ANSWER_NUM_CTX` | | `16384`: the context window of `answer_from_memory`, in tokens |
| `CONTEXT_ALMOST_FULL`, `CONTEXT_FULL` | | `0.8` and `0.9`: the shares of the window at which `context_warning` speaks up |
| `context_usage(response, limit, label)` | An Ollama reply; the `num_ctx` the call was made with; a name for the call | A context usage (section 6): the tokens the model read (`prompt_eval_count`), the tokens it wrote (`eval_count`), their sum, and the limit |
| `context_warning(usage)` | A context usage, or `None` | `(level, text)`. The level is `"full"` when the tokens used reach the limit or the tokens read reach 90% of it, `"almost"` when the tokens used reach 80%, and `""` otherwise. The text asks the user to start a new conversation. See section 12. |
| `TOOL_SCHEMAS` | | The descriptions of the two tools given to the model: `research(question)` and `find_paper(reference)` |
| `TOOL_PROMPT` | | The system message for the tool call: call exactly one tool, once. `find_paper` for one named paper; `research` for a question or a topic, with the user's message copied word for word, minus filler words. |
| `FILLER_WORDS`, `FILLER_PHRASES` | | The filler words ("umm", "like") and phrases ("you know") the model may remove from the user's message |
| `HESITATION_WORDS`, `QUESTION_STARTS` | | Hesitation sounds ("um", "uh", "hmm"), which `_without_fillers` removes wherever they are; and the words that open a question ("how", "can", "is"), which let it spot a filler in front of one ("so how do ...") |
| `CLEAN_QUESTION_PROMPT` | | The system message of the second request for a cleaned question: rewrite the question without its filler words, keep every other word, and do not answer it |
| `NOT_SUBJECT_WORDS` | | Words that cannot name a research subject on their own: function words, filler words, request words ("find", "papers", "more"), everyday words of greetings and small talk ("good", "afternoon", "work"), and words about the user's own task or about papers in general ("thesis", "review", "abstract") |
| `NOT_TITLE_STARTS` | | Words that start a question or a request ("how", "find", "tell"). A text that starts with one is not checked as a paper title. |
| `DOI_PATTERN` | | The pattern of a DOI |
| `SMALL_TALK_WORD`, `SMALL_TALK_PATTERN` | | One greeting, thanks, or short reaction; and a whole message made only of those ("cool, thanks") |
| `ABOUT_LITSCOUT_PATTERN`, `ARE_YOU_PATTERN` | | Questions about LitScout ("who are you?", "what can you do?", "how are you?"), and "are you a bot?" |
| `PAPERS_NOUN`, `ONE_PAPER`, `BETWEEN_WORDS` | | Parts of the patterns below: "papers", "studies", "literature"; "a paper", "another article"; and the words that may stand between a verb and the noun ("me", "five", "more", "the latest") |
| `CHANGE_TOPIC_PATTERN`, `FIND_PAPERS_PATTERN` | | Rule 1 of `classify_intent` (section 5.2): a request to change topic; and "find", "search for", "look for", or "get me" followed by "papers" |
| `RANK_PATTERN`, `NUMBER_PATTERN` | | Rule 2: "paper 2", "the second paper"; and "number 2", "#3" |
| `MORE_PAPERS_PATTERN` | | Rule 3: "more papers", "other studies", "different ones", "anything newer" |
| `NO_SEARCH_PATTERN` | | "don't search", "without searching" |
| `LITSCOUT_WORDS_PATTERN`, `THIS_HERE_PATTERN` | | Words that can point at LitScout itself: "you", "your", "search", "arxiv", "keywords", "account", "do I", "can I"; and, before the first search only, "this" and "here". Only a message with one of them is checked with `ABOUT_LITSCOUT_PROMPT`. |
| `PAPER_WORDS`, `POINTS_AT_PAPERS_PATTERN` | | Rule 7: words that point at the papers on screen or at an earlier answer |
| `OPENING_WORDS`, `SEARCH_FIRST_PATTERN`, `PAPERS_ON_PATTERN` | | Rule 8: a message that starts with "search" or "look up", after opening words such as "ok" or "now"; and "papers about ...", "literature on ..." |
| `ABOUT_LITSCOUT_PROMPT` | | The system message that asks whether a message is about LitScout itself (`TOOL`) or about a research subject (`TOPIC`), with 12 examples of the first and 6 of the second |
| `SAME_TOPIC_PROMPT`, `SUBJECT_PROMPT` | | The two system messages of the model step. The first asks whether the message is about the current topic (`SAME`), a new subject (`NEW`), or small talk (`CHAT`). The second asks which subject the message names, or `NONE`. |
| `SYSTEM_PROMPT` | | A long routing prompt with examples. It is stored as the first message of every `LitScout`, but no model call sends it. Sending it was tried, and it made routing worse (section 5.2). |
| `load_dependencies()` | | Imports `ollama`, the pipeline functions, and the arXiv functions the first time a `LitScout` is made, so the test files can load this file without them |
| `format_lookup(report, markdown=False)` | A lookup report | The reply for a one-paper lookup: "Found on arXiv:" and the title, the link, the explanation, a quote, the summary, and the key details; or the reason the paper was not found, with the closest titles. Never an overview or a comparison hint. `markdown=True` gives the web page's layout. |
| `report_text(report)` | A Report | `format_lookup(report)` for a lookup report, `format_report(report)` for a ranked search |
| `LitScout()` | | One conversation. It holds `messages` (the history), `tools` (tool name to function), `latest_report`, `research_history`, `last_research_question`, `last_tool_call`, and `last_context`. |
| `LitScout.research(question)` | A question | The Report from `run(question)`. This is the function behind the `research` tool. |
| `LitScout.find_paper(reference)` | A DOI, an arXiv link, an arXiv ID, or a title | A lookup report (section 6) with that one paper, or with no paper and the reason. See 5.8. This is the function behind the `find_paper` tool. |
| `LitScout.remember_report(report)` | A Report | Stores it as the latest report. The current topic becomes the report's `search_question`, or its `original_question` when it has none. |
| `LitScout._reply(content)` | Reply text | Adds it to the history and returns it |
| `LitScout._history()` | | The last 8 user and assistant messages. Tool-call records are left out. |
| `LitScout.requested_ranks(question)` | A message | The ranks it names: "paper 2 and the fourth essay" gives `[2, 4]`. Only the first number after each word is read, so "papers 4 and 5" gives `[4]`. |
| `LitScout.answer_from_memory(question, intent)` | A message and its kind | The reply to a follow-up or to small talk, from one `ollama.chat()` call. See 5.2. It records how much of its window the call used in `last_context`. The web page's Chat mode uses it too. |
| `LitScout.compare_recommendations(question)` | A comparison request | The comparison table, or a sentence that says what to type. A model or format error gives "I couldn't generate a comparison with valid abstract references. Try again." |
| `LitScout._finish_research(report, offer_comparison=False)` | A Report | Remembers the report and returns `report_text(report)`. The comparison hint is added in a conversation, for a ranked list of 2 or more papers, and never for a lookup. |
| `LitScout.classify_intent(question)` | A message | `"NEW_RESEARCH"`, `"FOLLOW_UP"`, or `"GENERAL_CHAT"`, from nine rules checked in order. See 5.2. |
| `LitScout._without_fillers(text)` | Text | The text without its filler words, and with nothing else changed: "so, uh, how can phones, like, train a model without, um, sharing data?" gives "how can phones train a model without sharing data?". A hesitation sound is removed wherever it is. Another filler ("like", "so", "you know") is removed only where it is set off from the sentence: by commas on both sides, or in the run of fillers that opens the message. So "apps like Netflix" and "do you know" keep their words. It is used for the routing prompts, as the last resort for the tool call's question, and as the final cleanup of the model's version. |
| `LitScout._stem(word)` | A word | The word without a common ending, so "errors" and "error", or "predicting" and "prediction", count as the same word |
| `LitScout._new_subject_words(text)` | Text | Its words that can name a subject and that the papers on screen do not use in their titles, abstracts, summaries, or explanations, or in the question that was searched |
| `LitScout._short_answer(system, user, limit)` | A system message, a user message, and a limit in tokens | The model's short answer from one `ollama.chat()` call, or `""` when Ollama cannot be reached |
| `LitScout._about_litscout(question)` | A message | `True` when the message has a word that can point at LitScout and the model answers `TOOL`. A message with no such word gives `False` with no model call. |
| `LitScout._same_topic_or_new(question)` | A message | Rule 9 of `classify_intent`. `"NEW_RESEARCH"` only when the model says the subject is new, the message is not about LitScout, the model can name the subject, and the papers on screen do not use its words. Otherwise `"FOLLOW_UP"`, or `"GENERAL_CHAT"` for small talk. |
| `LitScout.needs_research(question)` | A message | `True` when `classify_intent` says `NEW_RESEARCH`. Nothing calls it now. |
| `LitScout.chat(question)` | One message | The reply. See 5.2. A message that names one paper outright skips `classify_intent`. A new search goes through `plan_tool_call` and `run_tool_call`, and the call is printed as a progress line. When a lookup finds nothing, the earlier report stays the latest one. |
| `LitScout._subject_words(text)` | Text | Its words that can name a subject, cut to 5 letters so "errors" matches "error". Stretched spellings are shortened first, so "heyyy" counts as "hey". |
| `LitScout._plain_words(text)` | Text | Its words without filler words and filler phrases |
| `LitScout._is_faithful_copy(candidate, source)` | The model's question; the user's text | `True` when the two have the same words once filler words are removed |
| `LitScout._search_text(question)` | A message | `(text, reused)`: the text to search for, and whether it is the last topic used again. The text is `None` when the message names no subject and there is no last topic, and when the message asks to change topic without naming a new one. |
| `LitScout._model_tool_call(source)` | The text to search for | `(name, arguments)` for the model's first call to a function in `tools`, or `None` when it made no usable call or Ollama could not be reached |
| `LitScout._model_cleaned_question(source)` | The text to search for | The model's answer to a plain request to rewrite the text without its filler words (`CLEAN_QUESTION_PROMPT`), or `""` when Ollama cannot be reached. `plan_tool_call` uses it only when it is a faithful copy. |
| `LitScout._named_paper(text)` | A message | The one paper it names outright, or `None`: an arXiv DOI, link, or ID; another publisher's DOI; a title in double quotes; or a title after wording such as "find the paper ..." or "paper titled ..." |
| `LitScout._could_be_title(text)` | Text | `True` when it is not worded as a question or a request: no question mark at the end, at most 30 words, and no first word from `NOT_TITLE_STARTS` |
| `LitScout._exact_arxiv_title(text)` | Text | The arXiv paper whose title is exactly this text, or `None`. Also `None` when arXiv cannot be reached. |
| `LitScout.is_small_talk(question)` | A message | `True` for a message made only of greetings, thanks, and short reactions, for "are you a bot?", and for a question about LitScout that names no subject: "what can you do?", but not "what can you do about overfitting?". It is rule 4 of `classify_intent`, and the web page's Chat mode sends these messages to the general chat. |
| `LitScout.asks_to_search(question)` | A message | `True` for "find papers about ...", or a message with a DOI or an arXiv link or ID. The web page's Chat mode answers these with a fixed reply. |
| `LitScout.plan_tool_call(question)` | A message | The tool call to run (section 6), or `None` when there is no topic. It asks the model, then settles on `find_paper` or `research` as section 5.2 describes. For `research`, the question comes from the model's tool call, or from a second request to the model, or from LitScout's own cleanup, in that order (section 5.2, step 4). |
| `LitScout.run_tool_call(call)` | A planned tool call | The Report from running the function once, with `search_question`, `tool_call`, and the user's words as `original_question` |
| `LitScout.batch_research(question, papers, supplied)` | One request from a file | The report text. It calls `analyze_supplied` when `supplied` is given, and `run(question, papers)` when it is not. No tool call is made in file mode. |
| `analyze_supplied(question, papers)` | A question and a list of paper objects | A Report with no search. See 5.7. |
| `main()` | An optional file name on the command line | File mode or conversation mode. See 5.1. In a conversation it prints the context warning after a reply when there is one. |

Known problems: 1, 5, 9, 11, 12, 13, and 21. Problems 2 and 10 are fixed.

### `web_app.py`: the web page (440 lines)

Streamlit runs this file from the top after every click or message.

| Name | Input | Output and behavior |
|---|---|---|
| `CHAT_NUM_CTX` | | `4096`: the context window of the general chat, in tokens. It is set in every call, so the limit shown in the sidebar is the limit the model really has. |
| `CHAT_SYSTEM_PROMPT` | | The system message for general chat: be friendly and brief, do not mention internal labels, do not claim to have searched |
| `CHAT_SEARCH_HINT` | | `(If you want to search for ArXiv Articles, then type "Search Article")`, added to every general-chat reply |
| `SEARCH_GUIDE` | | The fixed reply when a chat message asks for a search: "I can search arXiv for that. Type **Search Article** first. Then send your question, or one paper's title, link, or DOI." |
| `WELCOME` | | The first message of a new conversation |
| `PANE_HEIGHT` | | `640`: the height of a pane in pixels where `PAGE_CSS` does not apply, such as an old browser |
| `PAGE_CSS` | | The page's CSS: less empty space above and below, both panes as tall as the window, only the messages scrolling inside the chat pane, and close-set lines in the list of papers. It finds the panes by the classes `st-key-chat_pane`, `st-key-chat_messages`, `st-key-library_pane`, and `st-key-pinned_papers`. |
| `_initialize_state()` | | Fills `st.session_state` on first run: `agent` (a `LitScout`), `transcript`, `reports`, `mode`, `pending_question`, `pending_render`, `research_enabled`, `general_messages`, `context_usage` |
| `_load_supplied_papers(upload)` | The uploaded file | The list of papers. Raises `ValueError` with a plain message for a file that is not JSON, an empty list, or a paper with no text, no link, or no title. |
| `_box(key, height=None, border=False)` | A key, and optionally a height in pixels and a border | A Streamlit container with that key, so `PAGE_CSS` can find it. An older Streamlit that does not know one of these options gets a plain container. |
| `_paper_line(number, paper)` | A number and a Paper | One line of the list of papers: the number and the title, as a link when the paper's link is a web address. Characters that mean something in Markdown are escaped, so the title shows as it is written. |
| `_show_pinned_papers()` | | Draws the list "Papers you can ask about" at the top of the chat pane: the ranked papers of the agent's latest report. Draws nothing when there are none. |
| `_general_chat(question)` | A chat message | The model's reply plus the search hint, from one `ollama.chat()` call on `general_messages` with `num_ctx` set to `CHAT_NUM_CTX`. Keeps the system message and the last 12 messages. Stores the call's context usage in `st.session_state.context_usage`. |
| `_watching_search(show)` | A function that takes one message | For use with `with`. While the block runs, every progress message of the search is also passed to `show`. It wraps `research_pipeline.progress` and puts the original back afterward, so the terminal still gets every line. |
| `_run_search(question, upload)` | The message sent in Search mode; the upload or `None` | The chat reply. See 5.4. With no upload it plans the tool call, shows it in a status box while it runs, and starts the reply with the "Tool call:" line. For `find_paper` the reply is the one paper, with no overview and no comparison hint. For `research` it is the answer from the papers, then the overview and the hint when 2 or more papers were ranked. While a `research` call runs, the status box shows the live view that `SearchProgress` builds, and the report gets a `search_summary` line for the library. |
| `_handle_input(question, upload)` | One message | The reply, chosen by the current mode. See 5.4. In Chat mode: a comparison, the fixed search guide, an answer from the papers found, or the general chat. |
| Script body | | Sidebar: new conversation (which also clears the context reading), check box, upload, and the "Context window" bar. Left column, the chat pane: the list of papers, then the messages so far with the context warning after them when there is one, then the input box. Right column, the library pane, "Research library": for each report, newest first, a caption with the tool call, a folded box "How this search ran" (the question that was searched, the keywords, and the counts), the overview, then each ranked paper in a box that opens, with its link, "Why read it", key details, summary, quote, explanation, and abstract; a "Download report" button that saves `report_text(report)` as a text file; and the report's warnings. Last: the handling of a new message in several passes. |

Known problems: 5, 8, 20, and 21.

### `search_progress.py`: the short view of a running search (132 lines)

This file has no Streamlit code and no model call. It turns the progress messages of `research_pipeline.run` into a few short lines for the web page.

| Name | Input | Output and behavior |
|---|---|---|
| `TITLE_LENGTH` | | `70`: a longer paper title is cut between two words, so the view stays short |
| `plain_text(text)` | A paper title or a question | The same text with a backslash before each character that Markdown reads as formatting (`*`, `_`, `` ` ``, `[`, `]`, `~`, `$`, and the backslash), so the page shows the text exactly as it is. Without it, "2*3*4" loses its stars and "a $5 sensor or a $20 one" turns into a formula. |
| `SearchProgress(wanted=5)` | How many papers the search tries to find | One search being followed. It holds the step that is running, the cleaned-up question, the keyword sets of the current round and of all rounds, the number of rounds, the papers screened and kept, and what is being worked on right now. |
| `SearchProgress.update(message)` | One progress message, as `research_pipeline.progress` gets it | Takes in what the message says: "Search round 2/5" sets the step, "Search queries: [...]" sets the keywords, "Screening 9/20: ..." counts one more screened paper, and so on. A message it does not know changes nothing. |
| `SearchProgress.headline()` | | The step that is running, as one bold line of Markdown |
| `SearchProgress.details()` | | At most three lines under it: "Searching for:", "Keywords:", and the counts with the paper being worked on. The question and the paper's title go through `plain_text`. |
| `SearchProgress.markdown()` | | The headline and the details together: the live view, at most four lines |
| `SearchProgress.summary(ranked=None)` | The number of papers in the final ranking, when known | One line for after the search: "Search rounds: 2 · papers screened: 15 · papers ranked: 5" |

### `research_pipeline.py`: one search (550 lines)

| Name | Input | Output and behavior |
|---|---|---|
| `ENABLE_TOPIC_OVERVIEW` | | `True`. Set it to `False` to skip the overview. |
| `AUDIENCE`, `TOP_N` | | `"a new student in a research lab"`; `5` |
| `MIN_RELEVANCE` | | `10`: a paper that fits but is graded below this is dropped. Commit `fc3e263` has `1`; the working file was set back to `10`, which was not committed when this was written (problem 3). |
| `MAX_SEARCH_ROUNDS`, `MAX_PER_QUERY`, `DEEP_SEARCH_PER_QUERY` | | `5`, `12`, `30` |
| `FIRST_ROUND_TOTAL`, `EXTRA_ROUND_TOTAL`, `MAX_CANDIDATES_TOTAL` | | `30`, `24`, `126` |
| `progress(message, started=None)` | A line of text | Prints it at once with `[LitScout]` in front, so a slow step can be seen. `started` is not used. |
| `_query_key(query)` | A query | Its words in lowercase, sorted, so two queries with the same words in a different order count as the same |
| `_safe_text(value)` | Anything | The value if it is a string, or `""` |
| `_entry_label(entry)` | A recommended paper | Its DOI, or its title, for progress lines |
| `_call_verifier(entry, question, criteria)` | A recommended paper | The result of `check_citation(entry)`. It looks for four possible function names and works out the arguments from the function's signature. |
| `_normalize_check(entry, result)` | A verifier result | A CitationCheck with every key present |
| `_paper_id(paper)` | A Paper | Its `arxiv_id`, or `id` |
| `_screen_paper(paper, question, criteria, source)` | A Paper | The Paper with `screening` and `source` set when the decision is `include`; `None` when it is `exclude` |
| `_verify_and_screen(entry, question, criteria, started)` | A recommended paper | `(CitationCheck, Paper or None)`. See step 3 of 5.3. |
| `_grade_papers(question, papers, warnings)` | Papers | Adds `grade` and `reason` to each. A paper that could not be graded gets grade `None` and the screener's reason. |
| `_rank_papers(papers)` | Papers | Sorted by grade, recommended papers first on equal grades |
| `add_topic_overview(question, papers, warnings, started=None)` | The question and the ranked papers | The overview, or `None`. A failure becomes a warning and never stops the run. |
| `run(question, user_entries=None)` | The question as asked; recommended papers | The Report. See 5.3. Raises `ValueError` only for an empty question. |
| `format_report(report)` | A Report | The text shown to the user: the question, the recommended papers, the ranked papers, the overview, and the warnings |
| `_read_user_papers()`, `_run_and_print(question, entries)` | | Copied from `main.py`. Nothing calls them. |
| `_read_requests(filename)` | A JSON file name | A list of requests. Raises `ValueError` for an empty list, a missing question, `papers` that is not a list, or an item that is not a string or an object. |

Known problems: 3, 6, 18, 21, and 22.

### `llm/topic_explainer.py`: overview across the papers (321 lines)

| Name | Input | Output and behavior |
|---|---|---|
| `MODEL`, `SEED`, `MAX_CLAIMS`, `MIN_SHARED_WORDS` | | `"llama3.2"`, `42`, `5`, `2` |
| `OPTIONS` | | temperature 0, seed 42, `num_ctx` 8192, shared by every call in this file |
| `_COMMON_WORDS` | | Words too common to show that a claim and a sentence are about the same thing |
| `_reference(rank, label)` | `2`, `"S3"` | `"#2 S3"` |
| `_summary_points(summary)` | The summarizer's three lines | A list of `{"point": ..., "sentence": "S2"}`, given to the model as hints |
| `_sources(papers)` | The ranked papers | Every reference mapped to its exact abstract sentence, in rank order |
| `_context(question, papers)` | | The JSON text sent to the model: the question, and for each paper its rank, title, labeled sentences, summary hints, and plain-English hint |
| `_build_prompt(audience, context)` | | The prompt |
| `_claims_schema(references)` | The valid references | The answer format: up to 5 claims, each with `text` and 1 to 3 `citations` taken from the valid references |
| `_content_stems(text)` | Text | Its distinctive words, cut to 5 letters, so "chunking" and "chunks" match |
| `_clean_claims(raw_claims, sources)` | The model's claims | The well-formed claims. See step 3 of 5.6. |
| `_is_supported(claim, sources)` | One claim | `True` when a model call says the cited sentences support it |
| `_missing_question_terms(claim, question, sources)` | One claim | Words the claim takes from the question that its cited sentences lack |
| `_discusses(terms, claim, sources)` | Those words | `True` when a model call says the cited sentences discuss them |
| `_check_question_terms(claims, question, sources)` | Claims | The claims that pass step 4 of 5.6 |
| `_check_support(claims, sources)` | Claims | The claims that pass step 5 of 5.6 |
| `_format(claims, sources)` | Claims | `{"text": ..., "claims": ..., "evidence": ...}` |
| `explain_topic(question, papers, audience)` | The question, the ranked papers, the reader | The overview, or `None` when there are fewer than 2 papers or no claim could be verified |

Running the file on its own (`python3 -m llm.topic_explainer`) prints an overview of two sample papers.

### `llm/paper_comparison.py`: compare ranked papers (222 lines)

| Name | Input | Output and behavior |
|---|---|---|
| `DIMENSIONS` | | The four rows: `task` "Research question", `method` "Method", `data` "Data or setting", `results` "Reported finding" |
| `is_comparison_request(question)` | A message | `True` for "compare 1, 3", "compare papers 1 and 2", "what's the difference between paper 2 and 4", a bare "compare", and a message that is only numbers ("1, 3"). `False` for "compare transformers and CNNs", which is a question about a topic. |
| `comparison_hint(count)` | How many papers are ranked | The sentence that invites a comparison, or `""` with fewer than 2 papers |
| `selected_ranks(question)` | A message | Every whole number in it, without repeats, in order |
| `_comparison_schema(papers)` | The labeled sentences of each chosen paper | The answer format. For each paper and row: an `excerpt`, and an `evidence` label that must be one of that paper's labels or `NONE`. Also `start_with`: a chosen rank or null. |
| `_display(value)` | Text | The text on one line, with the vertical bar made safe for a table |
| `_resolve_excerpt(excerpt, preferred_label, sentences)` | The model's excerpt and label; one paper's sentences | `(label, exact text)` when the excerpt is found in that paper, preferring the model's label. `None` when it is not found, or is found in several sentences. |
| `compare_papers(report, ranks, model)` | The latest report; 2 or 3 ranks; the model name | The comparison as Markdown text. See 5.5. Raises `ValueError`, `KeyError`, or `TypeError` on an answer it cannot read. The caller turns these into a plain message. |

Known problems: 14.

### `llm/arxiv_api.py`: everything that talks to arXiv (651 lines)

No model. It uses only Python's own `urllib` and `xml.etree.ElementTree`.

| Name | Input | Output and behavior |
|---|---|---|
| `WAIT_SECONDS`, `TRIES`, `REQUEST_TIMEOUT` | | `3` seconds between requests; `2` tries; `15` seconds before giving up on one request |
| `BUSY_WAIT_SECONDS`, `MAX_BUSY_WAIT_SECONDS` | | When arXiv says it is busy: wait `15` seconds if it does not say how long, and give up at once if it asks for more than `20` |
| `MAX_PER_REQUEST` | | At most `30` papers from one request |
| `saved_answers` | | Replies already received, so the same request is never sent twice in one run |
| `COMMON_WORDS` | | Very common words ("the", "of", ...) left out of every search |
| `parse_arxiv_id(reference)` | A DOI, an arXiv web address, or an ID | The arXiv ID, such as `"1706.03762"`, or `None`. It does not contact arXiv. |
| `explain_problem(problem)` | The error a request ended with | One or two plain sentences on the cause and what to do |
| `ask_arxiv(params)` | The parts of one request | The papers in arXiv's reply, as XML items. It waits between requests and retries. Raises `ConnectionError` when arXiv cannot be reached, and `ValueError` when arXiv refuses the request. |
| `number_sentences(abstract)` | An abstract | `paper_text`: `"[S1] ...\n[S2] ..."` |
| `entry_to_paper(entry)` | One XML item | A Paper, or `None` if the item is not a paper |
| `fetch_paper(arxiv_id)` | An arXiv ID | The Paper, or `None` if no such paper exists. Raises `ConnectionError` if arXiv cannot be reached, so "does not exist" and "could not check" stay apart. |
| `run_search(search_query, max_results, start=0)` | A search in arXiv's own form | A list of Papers, best match first |
| `search_arxiv(query, max_results=10, start=0)` | Keywords. Words separated by spaces must all appear. `OR` in capital letters separates alternative sets of words. | A list of Papers, best match first |
| `simplify(text)` | Text | Lowercase letters and digits only, for comparing: `"$A_4$"` and `"A4"` become alike |
| `title_match(title_a, title_b)` | Two titles | A number from 0 (nothing in common) to 1 (the same) |
| `title_search(words, max_results)` | Words | Papers whose title has every word. (It stopped with an error until it was fixed on December 11; see problem 4.) |
| `search_by_title(title, max_results=5)` | A title, or most of it | A list of Papers, closest title first |
| `find_papers(queries, exclude_ids, max_per_query=5, max_total=5, *, page_offsets=None)` | Queries; IDs already held | Papers with no repeats and `source` set to `"search"`: the first result of each query, then the second of each, and so on. It stops searching after two connection failures in a row, and raises `ConnectionError` only if every query failed. With `page_offsets`, it remembers which page of each query to ask for next and records each paper's `search_query`. |

Known problems: 21.

### `llm/verifier.py`: is a recommended paper real? (103 lines)

No model, so it cannot make up a paper.

| Name | Input | Output and behavior |
|---|---|---|
| `same_key(text)` | Text | Lowercase letters and digits with no spaces, for comparing titles and abstracts |
| `check_citation(entry)` | A DOI string, or an object with some of `doi`, `title`, `abstract` | A CitationCheck. With a DOI, the DOI decides: `real` if arXiv has it, `broken` if not, or if it is not an arXiv DOI. A wrong title or abstract on a real DOI is listed in `mismatches`. With no DOI, the title must equal an arXiv title once capital letters, accents, punctuation, and spaces are ignored. Any error while asking arXiv gives `unchecked`. It never raises. |

Running the file on its own (`python3 llm/verifier.py`) checks the 17 entries in `data/verifier_test.json`.

Known problems: 21 and 22.

### `llm/clarifier.py`: clean up the question (105 lines)

| Name | Input | Output and behavior |
|---|---|---|
| `_build_prompt(question)` | The question as asked | The prompt |
| `_validate_result(result)` | The model's answer | The answer, checked: four keys; a `clarified_question` of 5 to 40 words that ends in `?`; a non-empty `criteria`; a `note` only when `is_clear` is false |
| `clarify_question(question)` | The question, filler words included | `{"is_clear": bool, "clarified_question": str, "note": str, "criteria": str}`. Raises `ValueError` after 3 failed tries; `run` then uses the question as typed. |

It has no test block, so it cannot be tried on its own. Known problems: 15 and 23.

### `llm/search.py`: make search queries (221 lines)

| Name | Input | Output and behavior |
|---|---|---|
| `_build_prompt(question)` | The cleaned question | The prompt, which asks for exactly 4 queries |
| `_validate_queries(queries)` | The model's list | 3 to 5 different queries, each 2 to 5 lowercase words with no punctuation and no `and`, `or`, or `not`. Raises `ValueError` otherwise. |
| `_get_response_text(response)` | Ollama's reply | Its text |
| `_parse_query_response(raw_text)` | The text | The list of queries |
| `build_queries(question, *, earlier_queries=(), rejection_reasons=())` | The cleaned question; for a later round, the queries already tried and why papers were screened out | A list of queries not tried before. Raises `ValueError` after 3 failed tries. |
| `fallback_query(question)` | The question | One query from its first 5 meaningful words, with no model |

Known problems: 6 (a later-round call can fail with "The follow-up repeated the previous search queries").

### `llm/screener.py`: does a paper fit the question? (145 lines)

| Name | Input | Output and behavior |
|---|---|---|
| `build_prompt(paper_text, research_question, criteria)` | | The prompt |
| `screen(paper_text, research_question, criteria)` | A numbered abstract, the question, the criteria | `{"decision": "include" or "exclude", "reason": str}`. Raises `ValueError` after 3 answers that cannot be used. The three tries send the same prompt at temperature 0. |

Known problems: 6.

### `llm/rank.py`: how well does a paper fit? (183 lines)

| Name | Input | Output and behavior |
|---|---|---|
| `build_prompt(question, paper_text)` | | The prompt, with the 0 to 100 scale |
| `_response_text(result)`, `_parse_and_validate(raw_text)` | Ollama's reply | `{"grade": whole number from 0 to 100, "reason": str}` |
| `grade_papers(question, paper_list, Grading_Aspect)` | The question; a list of Papers; the key to grade on, normally `"paper_text"` | A dictionary keyed by position in the list, starting at 1: `{1: {"grade": 84, "reason": "..."}}`. A paper that fails 3 tries is left out. The `reason` is what the report shows as "Why read it". |
| `rank_papers(grades_dict)` | The output above | The same dictionary, highest grade first. Used only by this file's own test block. |
| `grade_multiple_aspects(question, paper_list, Grading_Aspects)` | Several keys to grade on | Grades for each, with their mean. Nothing calls it. |

Known problems: 6 and 21.

### `llm/details.py`: task, data, method, results (235 lines)

| Name | Input | Output and behavior |
|---|---|---|
| `build_prompt(paper_text)` | | The prompt |
| `label_sentences(paper_text)` | An abstract | The abstract as text with `[S1]` labels, added if missing |
| `text_to_dict(text)` | A labeled abstract | `{"S1": "sentence", ...}` |
| `extract(paper_text)` | A numbered abstract | `{"task": {"value": str, "quote": str}, "data": {...}, "method": {...}, "results": {...}}`. The model gives a sentence label, and the code copies that sentence as `quote`. A missing item is `{"value": "Not specified", "quote": ""}`. Raises `ValueError("Extract failed after 3 attempts")` after 3 failed tries. |

Known problems: 23.

### `llm/summarizer.py`: three-point summary (163 lines)

| Name | Input | Output and behavior |
|---|---|---|
| `build_prompt(paper_text)` | | The prompt |
| `check_points(result, paper_text)` | The model's answer | Raises `ValueError` unless it is three points that cite three different labels, all found in the abstract |
| `summarize(paper_text)` | A numbered abstract | `"- point [S1]\n- point [S2]\n- point [S3]"`. Each try uses a different seed, so a retry does not repeat a rejected answer. Raises `ValueError` after 3 failed tries. |

An abstract with fewer than three sentences can never pass `check_points`, so it gets no summary and a warning. Text with no `[S1]` labels cannot pass either (problem 13).

### `llm/explainer.py`: plain-English explanation (125 lines)

| Name | Input | Output and behavior |
|---|---|---|
| `label_sentences(paper_text)` | An abstract, with or without labels | `{"S1": "sentence", ...}`. Also used by `llm/paper_comparison.py` and `llm/topic_explainer.py`. |
| `labeled_text(sentences)` | That dictionary | `"[S1] ...\n[S2] ..."` |
| `build_prompt(paper_text, audience)` | | The prompt |
| `_generate(prompt, schema, seed, num_predict)` | | One `ollama.generate()` call, read as a dictionary |
| `_is_supported(paper_text, explanation, quote)` | | `True` when a second model call judges that the abstract backs up every claim in the explanation |
| `explain(paper_text, audience)` | A numbered abstract; who it is for | `{"explanation": str, "quote": str}`. The model gives a sentence label, and the code copies the sentence as `quote`. After 3 tries without a supported explanation it returns an empty `explanation` and the abstract's first sentence as `quote`. Raises `ValueError` only for an abstract with no sentences. |

`details.py` and `explainer.py` each have a function named `label_sentences`. They return different types: text in `details.py`, a dictionary in `explainer.py`.

### `llm/utils.py`: shared helpers (66 lines)

The file says "Do not change this file."

| Name | Output |
|---|---|
| `load_data(name)`, `save_data(name, data)`, `load_text(name)` | Read and write files in `data/`, always as UTF-8 |
| `read_json(text)` | The model's JSON answer as a dictionary, or `{}` if it is not complete JSON |
| `split_sentences(text)` | The sentences of a text, without splitting after "e.g.", "Dr.", and similar |

### `main.py`: the Phase 2 program (634 lines)

`research_pipeline.py` began as a copy of `main.py`. The two files now differ:

| | `research_pipeline.py` | `main.py` |
|---|---|---|
| Used by | `main_chat.py`, `web_app.py` | Itself only |
| Reads a request file | Through `main_chat.py` | Yes |
| Lowest grade kept | 10 (commit `fc3e263` has 1) | 50 |
| Search rounds | Up to 5 | Up to 4 |
| Results per query | 12, then 17 to 30 | 8 |
| Queries for later rounds | `build_queries` with the queries already tried; the search stops if it gives nothing new | `_follow_up_queries`: the next page of the best query, plus new queries; shorter versions of the old queries if `build_queries` fails |
| Stops screening when 5 fit | Yes | Yes |
| Second chance for screened-out papers | Yes, at grade 75 or more | No |
| Topic overview | Yes | No |
| Calls `ollama.chat()` | No (its callers do) | No |

`main.py` has its own `main()`. With a file, it prints one report per request. With no file, it asks for a question and then DOIs, one per line, until `finish`.

A third copy, `main_adjust.py`, was deleted later on December 11, 2026. It was an older version of `main.py` with only the question-and-DOI prompt, and nothing used it.

Known problems: 18.

### Tests and data

| File | What it is |
|---|---|
| `tests/__init__.py` | Empty. Without it, `python3 -m unittest` finds no tests. |
| `tests/test_paper_comparison.py` | 10 tests of comparison, with the model replaced by fixed answers. `four_row_reuse(markdown)` finds a paper that cites one sentence in all four rows. |
| `tests/test_topic_explainer.py` | 14 tests: 11 of the overview and 3 of how the pipeline adds it to the report, with the model replaced by fixed answers |
| `tests/test_tool_call.py` | 27 tests, with the model, the search, and arXiv replaced by fixed answers. Tool call: the model's question is used only when it is a faithful copy, one search runs even when the model makes no call or Ollama fails, a call to an unknown function is not run, and the report and history record the call. One-paper lookup: a DOI, a link, or an exact title is looked up and not searched, the reply has no overview and no comparison hint, a question is never checked as a title, and a lookup that finds nothing keeps the earlier papers. Web chat: what counts as small talk and as a request to search. Cleaning the question: a tool call that cut the question short leads to a second request, the model's second version is used when it is a faithful copy, LitScout's own cleanup is the last resort, and no second request is made when there is nothing to clean. |
| `tests/test_context_window.py` | 7 tests of `context_usage`, `context_warning`, and the count that `answer_from_memory` records |
| `tests/test_routing.py` | 42 tests of `classify_intent`, with the model replaced by fixed answers. Before the first search: every sample question of `test2.json` and `TEST3.json` starts a search with no model call; small talk and a message with no subject do not; a question about LitScout is checked with the model. After a search: each pattern rule, and every branch of the model step, including "no search when the model cannot name a subject" and "no search when the papers already use the subject's words". Also the helper functions, and three runs of `LitScout.chat` from start to finish. |
| `tests/test_search_progress.py` | 9 tests of `SearchProgress`, on the progress messages of a real search: the question and the keywords appear as soon as they are known, each round shows its own keywords, the counts follow the screening, the view never has more than four lines, a title or a question with Markdown characters is shown as it is, and an unknown message changes nothing |
| `tests/test_web_app.py` | 8 tests of the web page. Streamlit's own test tool runs the real `web_app.py` without a browser, with the model, the search, and arXiv replaced by fixed answers. The start page; a search, after which the list of papers shows the titles by number, with Markdown characters escaped and only a web address made into a link; a question about a listed paper; a one-paper lookup; a second search, after which the list shows the latest papers only; "New conversation"; and a Streamlit whose containers take no options. Also: a search leaves the record "How this search ran" in the library, and the page puts the search's own `progress` function back when the search ends. |
| `score.py` | From Phase 1. It scores `screener`, `details`, `summarizer`, `search`, or `explainer` on the papers in `data/`: `python3 score.py screener`. The file says "Do not change this file." |
| `data/cases.json` | 10 real arXiv papers about driving in bad weather, 5 that fit and 5 that do not, with the question and criteria `score.py` uses |
| `data/my_cases/*.json` | 30 more papers for each of the five tools |
| `data/verifier_test.json` | 17 recommended-paper entries for `python3 llm/verifier.py` |
| `test2.json` | 10 sample requests: 5 with no recommended papers, 5 with two each |
| `TEST3.json` | 3 sample requests; the first has one paper that does not fit and one broken DOI |
| `requirements.txt` | `ollama>=0.6` and `streamlit>=1.27` |

Run all the tests from the project folder with `python3 -m unittest`. Add `-v` to list every test. To run one file, name it with its folder: `python3 -m unittest -v tests.test_routing`. All 117 tests pass. A test file cannot be started on its own: `python3 tests/test_routing.py` ends with "No module named 'main_chat'". `tests/test_routing.py` reads `test2.json` and `TEST3.json` from the project folder. No test covers the wording of `answer_from_memory`'s replies or `analyze_supplied`. The web page's tests cover its flow and its list of papers, not how the page looks; section 10 says how the look was checked.

## 9. Phase 3 rubric analysis

The Phase 3 rubric has six rows and 10 points. This section sets each feature, and then each row, against what the code did when it was run. Quoted text is the rubric's or the assignment's own wording.

**Update, later on December 11, 2026.** The measurements in this section were made at commit `10c3b3b`. Since then:

- **Problem 16 is fixed.** Commit `a253d98` added `streamlit>=1.27` to `requirements.txt`.
- **Problem 4 is fixed.** `title_search` in `llm/arxiv_api.py` no longer stops with an error, so a paper can be found by its title. `python3 llm/verifier.py` now gets all 17 entries right.
- **Problem 7 is fixed.** In the web page's Chat mode, a question asked after a search is answered from the papers found (section 5.4).
- **Problem 8 is smaller.** In Chat mode, "find me papers about ..." and a message with a DOI or an arXiv link now get a fixed reply that tells the user to type "Search Article". Other chat messages before the first search still go to the general chat.
- **A title, a link, or a DOI now gets that one paper**, with no overview and no offer to compare (section 5.8).
- **Problem 19 is fixed.** The tool call is now real: the model calls `research` or `find_paper`, LitScout checks the call, runs it once, and shows it in the terminal and on the web page (sections 5.2 and 5.4).
- **Problem 11 is half fixed.** "Great, find me five more papers." and "can you find more papers on this?" now search the last topic again and no longer search for the sentence itself. A repeat search still returns the same papers.
- **The web page shows the context window** and warns when it fills up (section 12).
- **Problems 2 and 10 are fixed.** `classify_intent` in `main_chat.py` was rewritten (section 5.2). A spoken-style question typed first in the terminal is searched: all 12 sample questions, with no model call. After a search, a question about the papers stays with the papers, and a question on a new subject starts a search. On 100 test messages that the code had never been tuned on, 91 went the right way, against 60 with the earlier code (section 9.9, problem 10).
- **Problem 9 now matters more.** Greetings and questions about LitScout reach the small-talk reply more often than before, and that reply is still wrong.
- **The README has a new setup and usage guide,** and its course text from Phase 2 is gone. Problem 17 is partly fixed; section 9.7 says what is still missing.
- **`main_adjust.py` was deleted.** It was an older copy of `main.py` that nothing used. Problem 18 is smaller: two copies of the search remain, not three.
- **Problem 3 was worse for one commit.** Commit `fc3e263` set `MIN_RELEVANCE` to 1, so papers graded 1 of 100 were ranked. One search with that value showed two such papers among its three. The working file is back at 10, which was not committed when this was written.
- **The web page has a new layout** (section 5.4): two panes that fill the window, the input box inside the chat pane, and a list of the latest papers that stays at the top of the chat. The second half of problem 20 is smaller: the ranked papers are now named in the chat pane.
- **The tool call always shows a cleaned question** (section 5.2, step 4). When the question in the model's tool call cannot be used, the model is asked once more, and LitScout's own cleanup is the last resort. Before, the user's words were then searched with their filler words.
- **The web page shows a search as it runs** (section 5.4): the step, the cleaned-up question, the keywords, and the counts, in a few lines of small print. The library keeps a folded record of each search.
- Everything else in this section is unchanged. Section 10 lists what was run for these changes.

| Rubric row | Points | "Full points when" |
|---|---|---|
| Phase 2 still works | 2 | "The Phase 2 features still work, even if the way users provide input might have changed." |
| ollama.chat() | 1 | "ollama.chat() is used wherever the user interacts with the LLM." |
| New features work | 3 | "Every new feature works as described in the README": 3 points for "more than 95% reliability", 2 points for "more than 75% reliability", 1 point when "some new feature(s) work" |
| Scope | 1 | "The project clearly goes beyond Phase 2." |
| README | 1 | "README with explainer video should make the repo self-explanatory if made public" |
| Explainer Video | 2 | "In 5 minutes or less, it clearly demonstrates every new feature in action." |

### 9.1 Summary

| Rubric row | Points | Where the code stands | What puts the points at risk |
|---|---|---|---|
| Phase 2 still works | 2 | **Works for most questions** in file mode and in the web page's Search mode. 6 of 7 searches ranked 5 papers, and the three answers for recommended papers were all right. The seventh search, on a medical question, ranked 2 papers. | Problems 1 to 6: a request file with an abstract fails; a question typed first in the terminal is usually not searched; a weak paper can appear with a reason against it; a title-only paper is never checked; citation checks exist only in file mode; some questions end with fewer than 5 papers. |
| ollama.chat() | 1 | **Met** in the terminal conversation and in the web page. | The README tells the grader to run `main.py`, which never calls `ollama.chat()` (problem 17). |
| New features work | 3 | **Mixed.** Comparison and the overview work every time they were tried. The terminal conversation and its follow-up answers are unreliable. The web chat cannot answer follow-up questions and can list papers that did not come from arXiv. | Problems 7 to 15. The rubric counts "every new feature ... as described in the README", so the weakest feature the README describes sets the score. |
| Scope | 1 | **Met.** | None. |
| README | 1 | **Not met yet.** No video thumbnail, commands that fail, course text from Phase 2, and most new features not shown. | Problems 16 and 17. |
| Explainer Video | 2 | **Not in the repository.** | It has to be recorded, uploaded, and linked. |

### 9.2 Each feature against the rubric

The table counts what was tried on December 11, 2026. The counts are small. They can show that something fails, but they cannot prove "more than 95%".

| Feature | Rubric row | What was run | Result |
|---|---|---|---|
| Search and rank | Phase 2 still works | 7 searches on 5 questions, through the terminal, file mode, the web page, and `main.py` | 6 searches ranked 5 papers, each with a link built from arXiv's own ID. The medical question from `TEST3.json` ranked 2 papers after 6 minutes (problem 6). One paper, shown in both runs of the quantum question, had a "Why read it" that argued against it (problem 3). |
| Check recommended papers | Phase 2 still works | One request with a paper that fits, one that does not, and a broken DOI, through `main_chat.py` and through `main.py`; the 17 entries of `data/verifier_test.json` | `REAL_FITS`, `REAL_NOT_FIT` with a reason, and `BROKEN` were all right in both programs. The verifier was right on all 14 entries that have a DOI or nothing, and wrong on the 3 that have only a title (problem 4). |
| Requests from a file | Phase 2 still works | 5 requests in 4 files through `main_chat.py` | 4 produced a report. The one whose recommended paper carried an `abstract` failed (problem 1). |
| Topic overview | New features work, Scope | 8 reports: 6 from searches and 2 from supplied papers | Present in all 7 that were checked for it, with 1 to 4 claims, each followed by a real abstract sentence. It often draws on only one or two of the papers. |
| Compare papers | New features work, Scope | 15 comparisons on each of two topics, plus 4 typed requests in the terminal and the web page | 30 of 30 tables, and no cell without a quote. The 4 typed requests worked. One other phrasing did not: "compare the first and second paper" (problem 14). |
| Terminal conversation: choosing what to do | New features work, `ollama.chat()` | 12 sample questions as the first message and again after a greeting; 25 messages after a search | First message: 1 of 12 started a search. After a greeting: 10 of 12. After a search: 16 of 25 went the right way (problems 2 and 10). Both problems were fixed later; section 9.5 has the new counts. |
| Follow-up questions in the terminal | New features work | 10 questions after one search | One named paper: the right paper 5 times in 5. Open questions across the papers: 0 of 4 fully right. One request for two papers answered only one (problem 12). |
| Small talk in the terminal | New features work | `hi`, `thanks!` twice, `ok great` | 0 of 4 got a short friendly reply (problem 9). |
| Web page: search and library | New features work | One search and one upload, run with Streamlit's own test tool (no browser) | Both worked. The library showed the ranked papers, the overview, and a download button. The chat reply named only one of the papers (problem 20). |
| Web page: chat after a search | New features work | 3 follow-up questions, 2 comparisons, 2 small-talk messages, 1 request to find papers | Comparisons and small talk worked. All 3 follow-up questions failed (problem 7). The request to find papers got three papers from the model's memory, with no search (problem 8). |
| Supplied papers | New features work | One file with `top_papers`, one web upload, 4 papers each | Both ran and put the unrelated paper last. No paper got a summary (problem 13). |

### 9.3 Phase 2 still works (2 points)

**What works.** The core path is healthy for most questions. Six of the seven searches ranked five papers that are about the question. Every link is built from the ID in arXiv's reply, and every quote is copied from an abstract by the code.

| Search | How it was started | Search rounds | Papers screened | Papers ranked | Time |
|---|---|---|---|---|---|
| How quantum computers deal with errors | Terminal conversation | 1 | 8 | 5 | About 95 seconds of working time (the laptop slept during this run) |
| The same question again ("find me some papers") | Terminal conversation | 1 | 8 | 5 | 119 seconds |
| Whether machine learning can predict wildfire spread | Web page, Search mode | 1 | 16 | 5 | 137 seconds |
| Self-driving cars in snow, with 3 recommended papers | File mode, `main_chat.py` | 2 | 12 | 5 | About 3 minutes |
| How Netflix or Spotify decide what to recommend | File mode, `main_chat.py` | 4, then the second chance | 102 | 5 | About 5 minutes 20 seconds |
| How to prevent heart attack | File mode, `main_chat.py` | 5, then the second chance | 87 | **2** | 6 minutes |
| Self-driving cars in snow, with 3 recommended papers | `main.py` | 3 | 15 | 5 | 2 minutes 9 seconds |

For the request with three recommended papers, both programs printed:

- `10.48550/arXiv.2008.05402 — REAL_FITS`, with arXiv's title, and the paper ranked first.
- `10.48550/arXiv.1706.03762 — REAL_NOT_FIT`, with the reason "It proposes a new simple network architecture, the Transformer, based solely on attention mechanisms."
- `10.48550/arXiv.2101.99999 — BROKEN`, "The DOI is broken: no paper exists." The title the researcher typed ("A paper my advisor told me about") was not shown.

**What can fail.** Each of these is a way a grader could see a Phase 2 feature not work.

- **A request file whose recommended paper includes an abstract** fails outright in `main_chat.py` (problem 1). `main.py` has no such rule: it sends every item of `papers` to the citation check.
- **A spoken-style question typed as the first message of the terminal conversation** is usually answered from the model's memory and not searched (problem 2). File mode and the web page's Search mode do not have this problem, because they call `run` directly. Fixed later on December 11: all 12 sample questions are now searched when typed first.
- **A weak paper** can be shown with a "Why read it" that says it does not address the question (problem 3). The rubric for Phase 2 asked that each paper "fits the question".
- **A recommended paper given by title only** is always reported `UNCHECKED` (problem 4).
- **Citation checks are reachable only through a request file** (problem 5). A grader who uses the web page cannot test them.
- **A question on a topic arXiv covers thinly can end with fewer than five papers.** "how to prevent heart attack", from the team's own `TEST3.json`, ranked 2 papers after 6 minutes, with the warning "Found 2 relevant paper(s), fewer than 5." (problem 6).

**How the two judges behave.** A paper must pass `screen` and then get a grade of 10 or more from `grade_papers` (1 or more in commit `fc3e263`; the numbers in this paragraph were measured with 10). The two often disagree. In the five different searches run through `research_pipeline.py`, the screener accepted 139 papers, and the grader then gave 121 of them a grade of 0 or 1. On the 40 test papers of `python3 score.py screener`, the screener was right on 29, and 9 of its 11 mistakes were papers it accepted that it should have rejected. So today the grader does most of the filtering. The papers that were ranked looked relevant in every run. But the disagreement is why the Netflix question needed 102 screenings and more than 5 minutes, and why the heart-attack question ended with 2 papers after 87 screenings (problem 6).

### 9.4 `ollama.chat()` (1 point)

The assignment says: "the project must use ollama.chat() wherever the user interacts with the LLM. You are free to use ollama.generate() for internal LLM tasks, such as routing, translation or processing other subparts of the task."

| Where the user's words go | Call that handles them | State |
|---|---|---|
| Terminal: deciding what kind of message it is | Text rules first; `ollama.chat()` when no rule matches | Met |
| Terminal: answering a follow-up, and small talk | `ollama.chat()` | Met |
| Terminal and web page: starting a search | `ollama.chat()` with the `research` tool; LitScout checks the call and runs it | Met |
| Terminal and web page: comparison | `ollama.chat()` | Met |
| Web page: general chat | `ollama.chat()` | Met |
| Web page: the reply after a search | `ollama.chat()`, through `answer_from_memory` | Met |
| Inside a search: clean the question, make queries, screen, grade, extract, summarize, explain, write the overview | `ollama.generate()` | Allowed: these are internal tasks |
| File mode (`main_chat.py requests.json`) | No `ollama.chat()`. The report is put together by code from the internal steps. | One request in, one report out. There is no conversation here. |
| `main.py` | `ollama.generate()` only | Not met, if a grader runs `main.py` as the program. The README named `main.py` at commit `10c3b3b` (problem 17). Its new guide does not. |

The row is met for both conversations. The risk was only in what the README told the grader to run, and the README's guide now names only `main_chat.py` and `web_app.py`.

### 9.5 New features work (3 points)

**Compare papers: works.** `compare 1, 3` gave a table every time: all 10 pairs and 5 sets of three on the quantum papers (15 of 15, 5 to 10 seconds each), and the same 15 on an earlier topic at commit `995cb20` (the file has not changed since). No cell was left without a quote. "what's the difference between paper 2 and paper 4?" worked. `compare 1 and 9` and `compare 2` gave "Choose two or three different paper ranks from 1 to 5." In the web page, `compare 1, 3` and `compare 1, 2` (on uploaded papers) worked. "Suggested first read" appeared in 3 of the 15 tables.

**Topic overview: works, but it is short.** It was present in every report checked. The claims were faithful to the sentences they cite; several were near copies of one sentence. Coverage is thin: 3 claims from papers 1 and 2 only (quantum), 4 claims from papers 1 and 2 (snow), 4 claims from four papers (Netflix), 3 claims from one paper (heart attack), and 1 claim from one paper (wildfire, and the upload).

**Terminal conversation: choosing what to do is unreliable.**

| Situation | Messages | Went the right way |
|---|---|---|
| A spoken-style sample question as the very first message | 12 | 1 |
| The same questions after `hi` | 12 | 10 |
| A clean question as the first message ("How do ...?", "Can AI ...?") | 6 | 4 |
| After a search: follow-ups, new topics, small talk | 25 | 16 |

After a search, the 9 misses were: 4 requests about the saved papers that started a new search, 3 new topics treated as follow-ups, and 2 questions about the assistant treated as follow-ups. What works every time: "find me papers about ..." starts a search, and a message that names a paper by number with "explain" or "summarize" is a follow-up.

**After the fix for problems 2 and 10, later on December 11.** Section 5.2 describes the new rules. Section 9.9 describes the sets of test messages under problem 10.

| Messages | Earlier code | New code |
|---|---|---|
| The 12 sample questions, each as the very first message | 1 | 12 |
| Independent set 2: 40 first messages | 24 | 35 |
| Independent set 2: 60 messages after a search | 36 | 56 |

In independent set 2, all 28 research questions typed first were searched, and 19 of 20 requests for a new search started one. Of the 28 follow-up questions, 27 were answered from the papers. The other one, "wait what even is a logical qubit", started a search, which the set marks as also reasonable. The other misses were small talk and questions about LitScout itself.

**Follow-up questions in the terminal: reliable only for one named paper.** After the quantum search:

| Message | What the reply did | Right? |
|---|---|---|
| explain paper 3 in plain words | Explained paper 3 under the heading "Essay 3:" and its title. It said the authors "detect and fix" the errors; the abstract says detect and localize. | Right paper; one word too strong |
| what method does paper 1 use? | Named the two methods in the abstract | Yes |
| what data does paper 2 use? | A general summary of paper 2. The abstract names no data, and the reply did not say so. | Right paper; question not answered |
| what is the title of paper 4? | The heading written by the code gave the right title. The model then added a second title line of its own. | Yes, with noise |
| explain paper 9 | "The requested paper is unavailable. Available ranks: 1, 2, 3, 4, 5." | Yes |
| summarize papers 4 and 5 | Only paper 4. The reply said "as requested_ranks is [4]". | No |
| which of these papers would be easiest for a beginner to start with? | Chose paper 1 for reasons found in no abstract ("written in a clear and concise manner"). Paper 5 is the introduction. | No |
| what do these papers have in common? | Answered a different question: which paper is "most relevant" | No |
| which paper is most relevant to my question, and why? | Chose paper 4 with a reason from its abstract, but called the paper at rank 3 "Paper 5" | Partly |
| do any of these papers report experiments on real hardware? | Named paper 4 and IBM quantum computers, which is right, inside text copied from its previous answer, with the same wrong paper number | Partly |

**Small talk in the terminal: wrong every time.** `hi` got "There's no topic, requested ranks, papers, or question provided." `thanks!` and `ok great` each got a long lecture on quantum error correction from the model's memory, which took 8 to 26 seconds.

**Web page: search and library work; the chat after a search does not.**

- Typing a question before choosing a mode gets "Please type **Chat** or **Search** to choose a mode." The question has to be typed again.
- A search took 137 seconds and filled the library with five papers, the overview, and a download button. "New conversation" cleared everything.
- The chat reply after each search described one paper only. The five titles, links, and reasons are in the library, inside boxes that are closed until clicked.
- After the search, "explain paper 2 in plain words" got "I don't have any information about a specific paper. This conversation just started". "which of these papers uses satellite data?" and "what is the title of paper 1?" got the same kind of reply. The general chat is never given the papers.
- "find me papers about coral reef bleaching", typed in Chat mode, got three papers with authors, years, and journals, written from the model's memory. No search ran. Only the exact words `Search Article` start one.
- `compare 1, 3` worked. `thanks!` got "You're welcome!", and "hi, what can you do?" got a short description.

**Supplied papers: works, with two gaps.** Four papers (three on the topic and one unrelated) were ranked in a sensible order in 77 to 78 seconds, in file mode and through the upload. None got a summary: all four warnings read "summary failed ... The sentence number S1 is not in the paper text." The unrelated paper, graded 1, was still listed at rank 4, with a "Why read it" that says it is "completely unrelated".

**What this means for the score.** The rubric gives 3 points only if every new feature the README describes works more than 95% of the time. Today the README promises "follow-up questions" in the web page, and those failed 3 times in 3. Two routes lead to full points: fix the failing features (problems 7 to 13), or describe and demonstrate only the features that work every time.

### 9.6 Scope (1 point)

The rubric says the project must clearly go beyond Phase 2, and that "ollama.chat() on its own or the inclusion of the explainer video does not count." It adds that new class concepts "like harness or tool calls" are welcome but not required.

Beyond Phase 2, the code now has:

- A conversation that remembers the last search (terminal and web page).
- Answers to follow-up questions from the saved abstracts.
- A comparison table whose every cell is checked against the abstract it quotes.
- An overview across the papers whose every claim is checked against the sentences it cites.
- A web page with a library of the papers found and a report to download.
- Ranking of papers the user supplies.
- A tool call (`research`) at the start of every search in the terminal conversation and the web page. The model calls the function; LitScout checks the call, runs it, and shows it.
- A display of the model's context window, with a warning before the conversation is cut off.

This row is met.

### 9.7 README (1 point)

| The assignment asks for | The README today |
|---|---|
| "Rewrite the README to showcase all the capabilities of your completed project." | The web page's Chat and Search modes and the JSON upload are described. The terminal conversation is never given as a way to run the program. Follow-up questions and comparison get one sentence and no example of what to type. The topic overview and the report download appear only in the function list. There is no sample of the output. |
| "The README must be self-contained" | The first half is. The second half is course text carried over from the Phase 2 README: "Project goals and evaluation", "Team repository workflow", and "Rubric" (the 28-point Phase 2 rubric). The setup steps speak to "the professor". |
| "Do not include a section describing what was added in Phase 3." | Met. There is no such section. |
| "Place a clickable thumbnail near the top of the README that links to the demo video." | Missing. |
| Commands that work as written | Three do not. (1) Fixed: `requirements.txt` now lists Streamlit (commit `a253d98`). (2) `python main.py data/my_cases/example.json` names a file that does not exist; the run ends with "No such file or directory". (3) The README says the evaluator runs `main.py`. That is the Phase 2 program: no conversation, no overview, no `ollama.chat()`. (4) The commands use `python` and `py`. On a Mac with Python from python.org there is no `python` command, only `python3`; that is the case on the test computer. |
| Statements that match the code | One does not. `analyze_supplied` is said to screen papers: it grades them but does not screen them. ("After a search, results remain available in the conversation for follow-up questions" was not true of the web page at commit `10c3b3b`. It is true since problem 7 was fixed.) |

The README also has a "Function guide" that lists every function. That is allowed in a README. The limit on code walk-throughs applies to the video.

This row is not met yet. The table above is what stands in the way (problem 17).

**Changed later on December 11.** The table above describes the README at commit `10c3b3b`. Since then:

- The three sections of course text ("Project goals and evaluation", "Team repository workflow", and "Rubric") were removed, and the setup steps no longer speak to "the professor".
- A guide replaces the old setup and JSON sections: a quick start, setup in four steps, the three ways to use LitScout (web page, terminal, request file), what to type for a follow-up question, a comparison, a one-paper lookup, and an upload, a sample report with each part explained, and a troubleshooting table. It names `main_chat.py`, and no longer `main.py` or the file that does not exist.
- Every command and example in the guide was run on a Mac (section 10). The Windows forms, which start with `py`, were not run.
- Two example files were added for the guide to point to: `examples/request.json` and `examples/papers.json`.
- Still missing: the clickable video thumbnail near the top.
- Still out of date: the "Function guide". It does not list `find_paper`, `plan_tool_call`, `run_tool_call`, or the context-window functions, and it says `analyze_supplied` screens papers.
- The guide and the files it depends on (`web_app.py`, `main_chat.py`, `llm/arxiv_api.py`, and `examples/`) were committed together in commit `809ad33`.

### 9.8 Explainer Video (2 points)

There is no video in the repository and no link to one in the README. The assignment asks for:

- 5 minutes or less, for "a potential user", with no walk through the code.
- "every new feature in action", plus "its core Phase 2 functionality".
- A clickable thumbnail near the top of the README. A file over 10 MB goes on YouTube (it can be unlisted) with a thumbnail image that links to it. A file under 10 MB is dragged into the README in GitHub's editor.

What the measurements mean for the recording:

- **A search takes 1.5 to 6 minutes** (section 9.3). Two live searches would fill the video. Start a search, then cut or speed up the wait.
- **The core Phase 2 feature "check recommended papers" can only be shown in file mode** (problem 5). The web page and the terminal conversation have no place to enter a DOI.
- **Show the features that work every time.** Comparison (`compare 1, 3`) and the overview are safe. A follow-up that names one paper is safe ("explain paper 2 in plain words"), in the terminal and, since problem 7 was fixed, in the web page. A lookup of one paper by title, link, or DOI is quick to show: about 15 seconds. Open questions and small talk in the terminal are not safe (section 9.5).
- **A spoken-style question can be typed first in the terminal.** Problem 2 is fixed: the question is searched, and the tool call is printed. Greetings and "who are you?" are still not safe to show in the terminal (problem 9).

### 9.9 Known problems

The numbers are this file's own. They are in order of how directly each problem can cost points. Every "Seen" line comes from a run on December 11, 2026. A fix marked "not tried" is a suggestion that has not been run.

#### Problems that can cost points on "Phase 2 still works"

**1. File mode fails when a recommended paper comes with its abstract.**

- **Where:** `main` in `main_chat.py`.
- **Seen:** a request with `"papers": [{"doi": "10.48550/arXiv.1706.03762", "title": "Attention Is All You Need", "abstract": "We study whales."}]` printed "Case 1 failed: Paper 1 requires content and URL." No search ran and nothing was checked.
- **Why:** when every item of `papers` is an object with text, the request is treated as supplied papers, which need a link. But the request format allows an `abstract` on a recommended paper, and `data/verifier_test.json` has two such entries.
- **Fix (not tried):** treat a request as supplied papers only when it has `top_papers`.

**2. In the terminal, a spoken-style question typed first is usually not searched.**

- **Where:** `classify_intent` in `main_chat.py`.
- **Seen:** as the very first message, 1 of 12 sample questions (the 10 in `test2.json` and 2 from `TEST3.json`) started a search. The README's own example, "umm so like, how do self-driving cars, you know, see the road when it snows?", got a reply that began "It appears that the user is asking about the challenges of self-driving cars" and went on from the model's memory. After `hi`, 10 of 12 started a search.
- **Why:** rule 5 needs the message to start with a question word, and spoken questions start with "umm" or "so". Rule 5 also backs off when the message has the word "you", and the filler "you know" has it. The model is then asked, and with no earlier messages it usually answers `GENERAL_CHAT`.
- **Fix:** before the first search there is nothing to follow up on. Treat every message as a new search unless it is a greeting or asks about the assistant ("who are you", "what can you do"), with no model call. Do not test for the bare word "you". Tried in memory, with no file changed: 12 of 12 sample questions started a search, and 8 of 8 other first messages (greetings, questions about the assistant, clean questions) went the right way.
- **Fixed, later on December 11:** rule 5 of `classify_intent` (section 5.2). Before the first search, a message that names a subject is a search. The model is asked only when the message has a word that can point at LitScout itself, and "you know" is not such a word. Seen after the fix: all 12 sample questions started a search as the first message, with no model call. In the terminal, "umm so like, how do self-driving cars, you know, see the road when it snows?" typed first printed `[LitScout] Tool call: research(question="how do self-driving cars see the road when it snows")` and ranked 5 papers. In the two independent sets described under problem 10, all 56 research questions and topics typed first started a search. With the earlier code, 31 of the 56 did.
- **What the fix does not do:** a first message that is not a research question, but names something, is still searched. "tell me a joke", "what's the weather like today?", and "never mind, wrong window. bye!" all go to a search, with no model call. A question about LitScout is searched when the model takes it for a research question: "how recent are the papers you can find?" was.

**3. A weak paper can be shown with a reason against reading it.**

- **Where:** `run` in `research_pipeline.py` (`MIN_RELEVANCE`, which was 10 when this was seen, and the stop at 5).
- **Seen:** rank 5 in both runs of the quantum search, grade 29, "Why read it: ... it does not directly address the research question of how quantum computers deal with errors."
- **Why:** screening stops the moment 5 papers fit, so there is never a sixth paper to take its place, and any grade of 10 or more is kept.
- **Fix (not tried):** finish screening the round, then keep the best 5 and drop grades below 50 when at least 5 remain. A smaller change: when the grade is below 50, show the screener's reason, which is always a reason for including the paper.
- **Worse, later on December 11:** commit `fc3e263` changed `MIN_RELEVANCE` from 10 to 1. Now only a grade of 0 is dropped, and 1 is the grade the grader gives most papers it finds unrelated. Seen in one search after the change, on the README's question about self-driving cars in snow: 3 papers were ranked, with grades 90, 1, and 1. For the two graded 1, "Why read it" says the paper "does not specifically address" or "does not address" the research question. Earlier the same day, with the value at 10, the same question ranked 5 papers in each run, and those two papers were left out ("Excluded 2510.16500: relevance grade 1/100"). The working file was then set back to 10, which was not committed when this was written.

**4. A recommended paper given by title only is always `UNCHECKED`.**

- **Where:** `title_search` in `llm/arxiv_api.py`, line 506; `check_citation` in `llm/verifier.py`.
- **Seen:** `python3 llm/verifier.py`: the 3 entries with only a title all gave "The paper could not be checked. name 'start' is not defined". The other 14 entries were right.
- **Why:** `title_search` passes `start=start`, but it has no `start`. `check_citation` catches every error and reports `unchecked`, so the mistake looks like a network problem.
- **Fixed, later on December 11:** `start=start` was removed from the last line of `title_search`. `{"title": "Attention Is All You Need"}` now gives `real` with the DOI `10.48550/arXiv.1706.03762`. The one-paper lookup (section 5.8) depends on this.
- **Still to do (not tried):** catch only `ConnectionError` and `ValueError` in `check_citation`, so the next mistake of this kind is seen (problem 22).

**5. Recommended papers can be checked only through a request file.**

- **Where:** `chat` in `main_chat.py`; `_run_search` in `web_app.py`. Both start the search with the question only, and pass no papers.
- **Seen:** by reading the code. Neither the terminal conversation nor the web page has a place to enter a DOI.
- **Fix (not tried):** add a text box for DOIs to the web sidebar and pass its lines to `run(question, entries)`. Or say plainly in the README that citation checks need a request file, and show the command.
- **Changed later on December 11:** a DOI, a link, or a title sent in a conversation is now looked up on arXiv (section 5.8), so the user learns whether the paper exists. It is still not checked against a research question, and it does not join a ranking.

**6. Some questions take 5 to 6 minutes, and one ended with 2 papers.**

- **Where:** `screen` in `llm/screener.py`, `grade_papers` in `llm/rank.py`, and the loop in `run`.
- **Seen:** for "how to prevent heart attack", 87 papers were screened in 5 rounds. The screener accepted 75, and the grader gave 73 of those a grade of 1. The run ended after 6 minutes with 2 papers. For the Netflix question, 102 papers were screened in 4 rounds. The screener accepted 35, and the grader gave 33 of those a grade of 0 or 1. Three papers the screener had rejected were graded 90 in the second chance and made the final five. That search also ended early with "Could not generate new search queries ... The follow-up repeated the previous search queries."
- **Why:** a paper must pass both judges, and they disagree on most papers. The screener accepts papers that only share a topic word (29 of 40 right on `python3 score.py screener`), and the grader then gives them 1.
- **Fix (a design choice, not tried):** let one judge decide. Keeping a paper on its grade alone (50 or more) would remove the disagreement and one model call per paper. Measure it on `test2.json` and `TEST3.json` before and after. Until then, say in the README that a question outside arXiv's subjects may return fewer than five papers.

#### Problems that can cost points on "New features work"

**7. The web chat does not know the papers.**

- **Where:** `_handle_input` and `_general_chat` in `web_app.py`.
- **Seen:** after a search, 3 of 3 follow-up questions failed: "I don't have any information about a specific paper. This conversation just started".
- **Why:** in Chat mode every message that is not a comparison goes to `_general_chat`, which sends only its own short history. The papers are held by `agent.latest_report`.
- **Fixed, later on December 11:** in Chat mode, once a search has found papers, every message that is not small talk, a comparison, or a request to search goes to `agent.answer_from_memory(question, "FOLLOW_UP")`. Seen in a live session after the fix: "explain paper 2 in plain words" explained paper 2 under "Essay 2:" and its title, and "what is the title of paper 1?" gave the title. Before the fix both got "I don't have any information".
- **What the fix does not change:** the quality of answers to open questions (problem 12). "which of these papers uses radar?" named paper 2 and left out paper 1, which is a radar dataset.

**8. The web chat can list papers that did not come from arXiv.**

- **Where:** `_general_chat` in `web_app.py`.
- **Seen:** "find me papers about coral reef bleaching" in Chat mode got three papers with authors, years, and journal names. No search ran, and nothing checked that the papers exist.
- **Why:** only the exact words `Search Article` start a search. Everything else is answered by the model, and its system prompt does not forbid naming papers.
- **Partly fixed, later on December 11:** in Chat mode, a message that asks to find papers ("find me papers about ..."), or that has a DOI or an arXiv link, now gets the fixed reply `SEARCH_GUIDE`, and the model is not asked. Seen after the fix: the same message got "I can search arXiv for that. Type **Search Article** first."
- **Still to do (not tried):** a request worded another way, sent before the first search, still reaches the general chat. Add to `CHAT_SYSTEM_PROMPT` that the chat must never name a paper, author, or title that was not given to it.

**9. Small talk in the terminal gets the wrong kind of reply.**

- **Where:** `chat` in `main_chat.py`, which sends `GENERAL_CHAT` to `answer_from_memory`.
- **Seen:** 4 of 4. `hi`: "There's no topic, requested ranks, papers, or question provided." `thanks!`: a lecture on quantum error correction with claims found in no abstract.
- **Why:** small talk gets the prompt about abstracts, a JSON object with empty fields, and the earlier replies.
- **Fix:** give small talk its own short `ollama.chat()` call, with no papers and no earlier messages. Tried in memory at commit `995cb20`: 4 of 4 replies were short and friendly. The web page's `_general_chat` already works this way.
- **More messages take this path since problems 2 and 10 were fixed.** A question about LitScout typed before the first search used to start a search. It now gets the small-talk reply. Seen in the terminal, later on December 11: "how long does a search usually take?" got "Unfortunately, the provided information does not offer a clear answer ... The "requested_ranks" field is empty, which means that Python has not selected any specific papers". After a search, "who are you?" got "It seems like we've taken a step back!" and a lecture on self-driving cars, and "thanks!" got "You're welcome!" followed by a lecture on CRISPR.

**10. After a search, the terminal sends 9 of 25 messages the wrong way.**

- **Where:** `classify_intent` in `main_chat.py`.
- **Seen:** four requests about the saved papers started a new search: "give me a summary of the second paper", "recommend which paper I should read first", "give me the link to paper 2", "show me the papers again". Three new topics were treated as follow-ups: "now tell me about protein folding", "how does CRISPR gene editing work?", "My professor asked me to study data chunking." Two questions about the assistant were treated as follow-ups.
- **Why:** rule 2 matches "give", "show", or "recommend" followed by "paper", and it is checked before rule 3. For a new topic no rule matches, and the model's short prompt has no examples. `SYSTEM_PROMPT` has examples for exactly these cases, but it is never sent.
- **Fix:** (a) check rule 3 before rule 2. (b) In rule 2, keep "find", "search", "retrieve", and "look for" as they are, but for "show", "give", "recommend", "suggest", and "provide" require a topic after the noun ("papers about ..."). (c) Add a rule that sends questions about the assistant to `GENERAL_CHAT`. (d) When the model is asked, send `SYSTEM_PROMPT`. Tried in memory together with the fix for problem 2, with no file changed: 22 of the same 25 messages went the right way. The 3 misses were "which of these papers is the most recent?", "recommend which paper I should read first", and "which paper should I read first?"; the model sent each to a new search. A rule for "which paper" and "these papers" when a report exists would cover them (not tried).
- **Fixed, later on December 11:** `classify_intent` was rewritten (section 5.2). A paper named by rank is checked before the looser request patterns. "Show", "give", and "recommend" no longer start a search on their own. Words that point at the papers on screen ("these papers", "which paper", "any of them") make a follow-up. A plain question goes to the model step, where a search starts only when the model and the code agree that the subject is new. A request to change topic that names no new one ("let's change the topic") gets "What research topic would you like me to search for?", and no search runs.
- **`SYSTEM_PROMPT` was not the fix.** Part (d) above was to send it. On 67 messages that no pattern decided, it answered `NEW_RESEARCH` 66 times: 24 of the 25 questions about the papers would have started a new search. The 22 of 25 above came from too small a set.
- **How the fix was measured.** Three sets of messages were used. Every message is labeled with the route a person would expect, and a few also with a second route that would be reasonable.
  - **The working set:** 220 messages written while the fix was being made: 44 first messages and 176 messages sent after a search. The rules were tuned on these, so this set only shows that the known cases work.
  - **Independent set 1 and independent set 2:** 100 messages each, written by a separate AI session (Claude) that was told what the three routes mean and was not shown the code. Each set has 40 first messages (28 research questions or topics, and 12 that are small talk or questions about LitScout) and 60 messages sent after a search (28 follow-up questions, 20 requests for a new search, and 12 small talk). About a third of the research questions are in spoken style. Both sets were written to include hard cases.
  - Set 1 was run once on the first version of the fix, the one in commit `6b19388`. Its misses were then used to improve the code. Set 2 was run once on the second version. Nothing had been tuned on set 2, so its result is the one to trust.

  | Messages | Earlier code | First version of the fix | Second version of the fix |
  |---|---|---|---|
  | Working set: 44 first messages | 25 | 44 | 44 |
  | Working set: 70 messages after a search | 44 | 70 | 70 |
  | Independent set 1: 40 first messages | 26 | 31 | 39, after tuning on this set |
  | Independent set 1: 60 messages after a search | 33 | 51 | 57, after tuning on this set |
  | Independent set 2: 40 first messages | 24 | | **35** |
  | Independent set 2: 60 messages after a search | 36 | | **56** |

  Independent set 2 by kind of message:

  | Kind of message | Earlier code | Second version of the fix |
  |---|---|---|
  | Research question or topic typed first | 15 of 28 | 28 of 28 |
  | Small talk or a question about LitScout typed first | 9 of 12 | 7 of 12 |
  | Follow-up question after a search | 27 of 28 | 28 of 28 |
  | Request for a new search after a search | 6 of 20 | 19 of 20 |
  | Small talk after a search | 3 of 12 | 9 of 12 |

  A message counts as right when it went the expected way, or a second way that the set marks as also reasonable. With the second version that happened 3 times in set 2: one question about a term ("wait what even is a logical qubit") started a search, and one question and one remark were answered from the papers.

- **The 9 misses on independent set 2.**
  - Typed first and searched, though they are not research questions: "heyyy whats up", "can you help me with my literature review?", "do you actually read the whole paper or just the abstract", and "never mind, wrong window. bye!".
  - Typed first: "how do i ask you to find papers?" got "What research topic would you like me to search for?", which is not small talk but is a fair reply.
  - After a search, "can you find papers in other languages too or just english" started a search.
  - After a search, "sorry, give me a sec, still reading through these" and "do you remember these papers if i close the terminal?" were answered from the papers.
  - After a search, "none of these really fit, i meant more ... error correction for quantum networks" was answered from the papers, and no new search ran.
- **Two word lists were extended after that run.** Stretched spellings ("heyyy") and words about the user's own task or about papers in general ("literature review", "abstract") no longer count as a subject. The first three misses above now go to small talk, and set 2 gives 38 of 40 first messages. That last number is not independent: those three messages had been seen.
- **One message changed later.** When `_without_fillers` was rewritten for the tool call (section 5.2, step 4), all three sets were run again. Set 2 then gave 38 of 40 first messages and 55 of 60 after a search. The message that changed is "oh and, um, another thing, can AI write code that's, like, actually secure, or does it just, you know, add more bugs". Asked for the subject of the cleaned message, the model answered `NONE`, so the message is now answered from the papers. Nothing was tuned on it.
- **What the fix does not do.**
  - A request for a new search that is worded as a complaint or a comparison is answered from the papers: "none of these really fit, I meant ...", "same thing but for floods". "Find papers about ..." always works.
  - A question about what LitScout can do, worded like a request, starts a search: "can you find papers in other languages too or just english".
  - A question on the current topic that uses a word the papers do not use starts a new search. After the quantum search, "how does a surface code work?" did.
  - Small talk after a search that is more than a greeting, thanks, or a short reaction is often answered from the papers.
  - The web page does not use `classify_intent`. Its Chat mode has its own, simpler rules (section 5.4).

**11. Asking for more papers does not give more papers.**

- **Where:** `chat` in `main_chat.py`.
- **Seen:** "Great, find me five more papers." and "can you find more papers on this?" were searched as if the sentence were the topic. "find me some papers" repeated the last search and returned the same five papers.
- **Half fixed, later on December 11:** a message that names no subject now searches the last topic again (`_search_text` in `main_chat.py`). The first two messages above were checked: each now plans `research(question="How do quantum computers deal with errors?")` after a search on that question.
- **Still to do (not tried):** pass the IDs already shown to `run` so a repeat search leaves them out. Today it returns the same papers.

**12. Follow-up answers are reliable only for one named paper.**

- **Where:** `requested_ranks` and `answer_from_memory` in `main_chat.py`.
- **Seen:** the table in 9.5. "summarize papers 4 and 5" covered only paper 4. Replies showed internal names, such as "as requested_ranks is [4]". One answer was copied from the answer before it.
- **Fix (not tried):** read every number after "papers". Give the model the papers as plain text, not as a JSON object with field names. For open questions, do not send the earlier answers.

**13. Supplied papers get no summary, and unrelated papers stay in the ranking.**

- **Where:** `analyze_supplied` in `main_chat.py`; `check_points` in `llm/summarizer.py`.
- **Seen:** all 4 supplied papers: "summary failed ... The sentence number S1 is not in the paper text." A paper graded 1 was listed at rank 4.
- **Why:** supplied text has no `[S1]` labels, and the summarizer checks its answer against them. Supplied papers are graded but never screened.
- **Fix (not tried):** number the sentences first with `number_sentences` from `llm/arxiv_api.py`. Leave out, or clearly mark, papers graded below 50.

**14. Comparison requests are read too loosely and too strictly.**

- **Where:** `is_comparison_request` in `llm/paper_comparison.py`; `requested_ranks` in `main_chat.py`.
- **Seen:** "compare the first and second paper" was answered with an explanation of paper 2 alone. A message that is only one number ("5", "2020") counts as a comparison request (checked by calling the function).
- **Fix (not tried):** accept "first" to "fifth" in comparison requests. Require the word "compare" or at least two numbers.

**15. A topic that is not a question fails the question cleaner.**

- **Where:** `clarify_question` in `llm/clarifier.py`.
- **Seen:** "I want to change my research topic to robotics" searches for "robotics". `clarify_question("robotics")` failed all 3 tries with "clarified_question must be 5 to 40 words and end with a question mark." The run then goes on with the bare word and a warning.
- **Fix (not tried):** when the topic is not a question, turn it into one before cleaning it ("What research exists on robotics?").

#### Problems with setup and the README

**16. `requirements.txt` does not list Streamlit.**

- **Seen:** the file had one line, `ollama>=0.6`. The README's install step is `pip install -r requirements.txt`, and its next step starts Streamlit.
- **Fixed** in commit `a253d98`: the file now also lists `streamlit>=1.27`.

**17. The README does not yet do what the assignment asks.**

- **Seen:** the table in 9.7.
- **Fix:** add the video thumbnail near the top. Name one program and give commands that work (`python3 main_chat.py`, `python3 main_chat.py requests.json`, `python3 -m streamlit run web_app.py`). Show what to type for a follow-up and a comparison, and a sample of the output. Remove "Project goals and evaluation", "Team repository workflow", and "Rubric". Describe only features that work.
- **Partly fixed, later on December 11:** everything in the line above is done except the video thumbnail (section 9.7). The "Function guide" in the README is still behind the code.

#### Problems that make the code harder to explain

**18. There are two copies of the search.**

- **Where:** `research_pipeline.py` and `main.py`. The table in section 8 lists how they differ.
- **Smaller, later on December 11:** there were three copies. The third, `main_adjust.py`, was deleted.
- **Seen:** on the same request, `python3 main.py` and `python3 main_chat.py` agreed on four of their five papers. `main.py` took 3 search rounds, `main_chat.py` took 2, and only `main_chat.py` printed an overview.
- **Fix (a team decision):** keep one. Either delete `main.py`, or make it a two-line file that calls `main_chat.main()`.

**19. The `research` tool call changes nothing.**

- **Where:** `chat` in `main_chat.py`.
- **Seen:** in 10 of 10 new searches the model called the tool. For "Thanks! Now find me papers about wildfire spread prediction." it passed "wildfire spread prediction", but the program searched for the whole sentence.
- **Fixed, later on December 11:** `plan_tool_call` and `run_tool_call` in `main_chat.py` (section 5.2). The function the model names is looked up in `self.tools` and run with the model's question when that question is a faithful copy of the user's words. The call is shown to the user. The report is not sent back to the model, for the reason given in section 5.2.

**20. The web page drops a question typed before a mode is chosen, and its reply after a search names one paper.**

- **Where:** `_handle_input` and `_run_search` in `web_app.py`.
- **Seen:** a research question typed first got "Please type **Chat** or **Search** to choose a mode." After both searches the chat reply described a single paper; the five papers were only in the library.
- **Fix (not tried):** treat a first message that is neither word as the research question. Start the reply after a search with the five titles and links.
- **Smaller, later on December 11:** after a search, the list "Papers you can ask about" at the top of the chat pane names every ranked paper by number, with a link. The chat reply itself still describes one paper, and a question typed before a mode is chosen is still dropped.

**21. Leftover code and notes that no longer match.**

- Never used: `SYSTEM_PROMPT` (no call sends it; sending it was tried, see problem 10), `needs_research`, and `research_history` in `main_chat.py`; `_read_user_papers`, `_run_and_print`, and the import `argparse` in `research_pipeline.py` (and `inspect`, once `_call_verifier` is one line); `rank_papers` and `grade_multiple_aspects` in `llm/rank.py`.
- `_call_verifier` tries four function names and guesses the arguments. It can be `check_citation(entry)`.
- `llm/arxiv_api.py` says "Test it: python3 llm/arxiv_api.py", but the file has no test block, and that command prints nothing. Its notes say 2000 papers per request (the code uses 30), and its timeout message says 30 seconds (the code waits 15).
- `explain_problem` in `llm/arxiv_api.py` and the top of `llm/verifier.py` point to PLAN.md, which has been removed. Section 11 of this file now holds the Mac setup steps.
- `web_app.py` says "Run with: py -m streamlit run web_app.py", which is the Windows command.

**22. `unchecked` means two different things.**

- **Where:** `check_citation` in `llm/verifier.py`; `_verify_and_screen` in `research_pipeline.py`.
- **Seen:** by reading the code. `unchecked` is used when arXiv cannot be reached, when any other error happens (problem 4), and when a real paper cannot be screened.
- **Fix (not tried):** keep `unchecked` for "arXiv could not be reached". When screening fails, keep the status `real` and say so in `message`.

**23. Smaller things.**

- The question cleaner calls clear questions unclear. Reports printed "Clarification note: Removed filler words such as 'hmm', 'so', 'how', 'like', and 'uh' to clarify the question."
- `extract` failed for one paper in one run: "Details failed for 2008.05402 (Extract failed after 3 attempts)". The message does not give the cause. `extract` is also the only step with no temperature set.
- The model is loaded again whenever the context size changes between calls (section 7), about 1 second each time on the test computer.
- The same paper is called "paper" in most replies and "Essay" in the heading that `answer_from_memory` writes.

## 10. How this review was done

**Read.** Every `.py` file in the repository, `README.md`, `requirements.txt`, and the JSON files.

**Ran.** On December 11, 2026, at commit `10c3b3b`, on an Apple M1 Pro with 16 GB of memory: macOS 27.0.1, Python 3.15.0, Ollama 0.40.19 with `llama3.2`, the `ollama` Python package 0.6.5, and Streamlit 1.68.0.

| What | How | Result |
|---|---|---|
| Unit tests | `python3 -m unittest -v test_paper_comparison test_topic_explainer` | 24 of 24 passed |
| Terminal conversation | A script that calls `LitScout.chat` the way `main()` does: a greeting, one search, 10 follow-up questions, 3 small-talk messages, 5 typed comparison requests, 15 more comparisons, and a repeat search | Sections 9.3 and 9.5 |
| Choosing what to do | `classify_intent` on 25 messages after a search, 10 before any search, the 12 sample questions as a first message and again after a greeting, and 6 clean questions | Section 9.5 |
| The topic of a new search | 11 messages through `LitScout.chat`, with the search replaced by a stand-in that records the topic it was given | Problems 11, 15, and 19 |
| File mode | `python3 main_chat.py` on 4 files: the README's question with three recommended papers plus a question with none; four supplied papers under `top_papers`; one recommended paper with an abstract; and "how to prevent heart attack" | Sections 9.2 and 9.3 |
| Web page | Streamlit's own test tool (`streamlit.testing.v1.AppTest`) ran the real `web_app.py` without a browser and typed into its chat box: the mode choice, one search, 3 follow-up questions, a comparison, small talk, a request to find papers, "New conversation", a JSON upload, and a second comparison | Section 9.5 |
| Phase 2 program | `python3 main.py` on the README's question with three recommended papers | Section 9.3 |
| Changed routing rules | The fixes for problems 2 and 10, written in a test script with no file changed, on the same 25 messages, the 12 sample questions, and 8 other first messages | 22 of 25, 12 of 12, and 8 of 8 |
| Citation checker | `python3 llm/verifier.py` | 14 of 17 right (problem 4) |
| Screener score | `python3 score.py screener` | 29 of 40 |
| Scoring script, one paper per tool | `python3 score.py <tool> 1` for `details`, `summarizer`, `search`, and `explainer` | 4 of 4 passed |

**Ran later on December 11, for the tool call and the context window.**

| What | How | Result |
|---|---|---|
| The model's tool calls | `plan_tool_call` with the real model on 24 messages: the 12 sample questions and 12 others | The model called the tool 23 times. 15 of its questions were faithful copies and were searched. For the other 9 messages the user's own words were searched. |
| Shortened questions | `clarify_question` on 10 pairs: a question as the model shortened it, and the user's own words | For 4 of the 10, the shortened form changed the meaning or failed, and the user's own words gave a sound question ("prevent heart attack", "least action", "wildfire spread prediction", "Hamiltonian mechanics") |
| A closing reply from the model | The tool's result sent back to the model, 8 tries, then 16 more with the reply cut at the first line break | 8 of 8 contained made-up paper records. With the cut, 3 of 16 were a usable sentence, and 3 gave a wrong number of papers. |
| Unit tests | `python3 -m unittest -v test_paper_comparison test_topic_explainer test_tool_call test_context_window` | 43 of 43 passed |
| Terminal conversation, live | `python3 main_chat.py` with `hi`, the README's question, and `compare 1, 2` | The line `[LitScout] Tool call: research(question="how do self-driving cars see the road when it snows")` was printed, 5 papers were ranked, "You asked:" showed the user's own words, and the comparison gave a table |
| Web page, live | Streamlit's test tool on the real `web_app.py`: Search, the README's question, a greeting, and two long pasted texts | The reply began with the "Tool call:" line, the library showed it as a caption, and the sidebar read "6,259 of 16,384 tokens (38%)". After the second pasted text it read "4,064 of 4,096 tokens (99%)" and the "full" message appeared. |
| Web page, with a fake model | The same test tool, with fixed replies and token counts | The warning appeared at 83% of the window, the "full" message at 97%, and "New conversation" cleared both |
| Ollama at the limit | Six tests with a code word in the first message (section 12.4) | Section 12.4 |
| Token counts | One call of each kind, with the counts Ollama returned (section 12.5) | Section 12.5 |

**Ran later on December 11, for the one-paper lookup and the web chat.**

| What | How | Result |
|---|---|---|
| Which tool the model picks | The model offered `research` and `find_paper`, on 24 messages: 12 that name one paper and 12 questions or topics | 22 of 24 as expected. It called `research` for a title typed in lowercase letters and for one title that reads like a topic. It never called `find_paper` for a question or a topic. |
| Which tool runs | `plan_tool_call` with the real model and arXiv, on 15 messages | 15 of 15: `find_paper` for titles, links, and DOIs, including the lowercase title; `research` for questions and topics |
| Lookups in the terminal, live | `find the paper Attention is All You Need`, a follow-up, `compare 1, 2`, a DOI that does not exist, a DOI of another publisher, a title that is not on arXiv | The paper came back in 13 seconds with no overview and no comparison hint. The follow-up explained it, and `compare 1, 2` replied that two papers are needed. The last three gave the messages in section 5.8, and the earlier paper stayed available. |
| Web page, live | Streamlit's test tool on the real `web_app.py`: Search, "Attention is All You Need", four chat messages, a DOI that does not exist, then a question about self-driving cars in snow and four chat messages | The title gave the one paper in 14 seconds. The question gave 5 ranked papers, the overview, and the comparison hint. In chat, "explain paper 2 in plain words" and "what is the title of paper 1?" were answered from the papers, "thanks!" and "who are you?" went to the general chat, and "find me papers about coral reef bleaching" got the fixed reply. |
| Citation checker | `python3 llm/verifier.py` | 17 of 17 right (it was 14 of 17) |
| Unit tests | The four test files | 55 of 55 passed |

**Ran later on December 11, for the routing (problems 2 and 10).** Section 9.9 describes the three sets of test messages under problem 10. Each message was sent the way `LitScout.chat` sends it: the comparison check, then the named-paper check, then `classify_intent`.

| What | How | Result |
|---|---|---|
| The earlier routing, measured again | `classify_intent` as it was, on the working set and on both independent sets | 25 of 44 first messages and 44 of 70 after a search; 26 of 40 and 33 of 60; 24 of 40 and 36 of 60 |
| Three ways of asking the model | The earlier short prompt, `SYSTEM_PROMPT`, and a prompt with the choices `SAME`, `NEW`, and `CHAT`, each on 67 after-search messages that no pattern decided | 25, 29, and 49 right. The short prompt answered `FOLLOW_UP` 67 times. `SYSTEM_PROMPT` answered `NEW_RESEARCH` 66 times. |
| Is a message about LitScout itself? | `ABOUT_LITSCOUT_PROMPT` on 37 questions and remarks about LitScout, on 30 research questions written with words such as "you" or "search", and on 131 other research messages | 31 of 37 answered `TOOL`. 30 of 30 and 130 of 131 answered `TOPIC`. The one wrong answer was for "what makes a good password?", which has no word that points at LitScout, so the model is never asked about it. |
| First version of the fix | Independent set 1, run once | 31 of 40 first messages and 51 of 60 after a search |
| Second version of the fix | Independent set 2, run once, before any of its messages had been seen | 35 of 40 and 56 of 60 |
| The code after those changes | The working set, and both independent sets again after the changes their misses led to | Working set: 44 of 44 first messages, and 70 of 70, 46 of 46, and 59 of 60 in its three batches of messages after a search. Independent set 1: 39 of 40 and 57 of 60. Independent set 2: 38 of 40 and 56 of 60. |
| Unit tests | The five test files | 96 of 96 passed |
| Terminal conversation, live | `python3 main_chat.py` with 8 messages: the README's spoken question typed first, three questions about the papers, "who are you?", "how does CRISPR gene editing work?", "thanks!", and "let's change the topic" | All 8 went the right way. The spoken question and the CRISPR question each printed a `research` tool call and ran a search (5 papers and 2 papers). "let's change the topic" got "What research topic would you like me to search for?". The replies to "who are you?" and "thanks!" were wrong in the way problem 9 describes. |
| First messages that are not research questions, live | `python3 main_chat.py` with "how long does a search usually take?", "hi", "can you help me with my literature review?", and "heyyy whats up" | No search started. All four replies were of the kind problem 9 describes. |
| Web page, with a fake model | The 13 checks of the earlier run, again | 13 of 13 |
| Commit `6b19388` on its own | A clean copy of that commit, with the model and the search replaced, and "transformers for time series forecasting" as the first message | "NameError: name 'start' is not defined". The commit does not have the fix to `llm/arxiv_api.py`. |

**Ran later on December 11, for the README's guide.** Each row is something the guide tells the reader to do.

| What | How | Result |
|---|---|---|
| Install and setup checks | `python3 -m pip install --dry-run -r requirements.txt`, `ollama list`, `ollama run llama3.2 "Say hello in five words."`, and the arXiv check with `fetch_paper` | All worked. The model printed a greeting, and the arXiv check printed "Attention Is All You Need" as its last line. |
| Starting the web page | `python3 -m streamlit run web_app.py`, with no browser and on another port | The terminal printed "Local URL", and the server answered |
| The request file example | `python3 main_chat.py examples/request.json` | 122 seconds. `REAL_FITS`, `REAL_NOT_FIT`, and `BROKEN` for the three recommended papers, then 5 ranked papers and the overview. |
| The paper file example | Streamlit's test tool on the real `web_app.py`: upload `examples/papers.json`, `Search`, "how do quantum computers deal with errors?", "explain paper 1 in plain words", `compare 1, 2` | 4 papers ranked in 90 seconds, with the unrelated paper last. One "summary failed" warning for each paper (problem 13). The follow-up and the comparison worked. |
| The terminal's table of things to type | `python3 main_chat.py` with the 7 lines of that table: a question about robots, "explain paper 2 in plain words", `compare 1, 3`, "find papers about wildfire spread prediction", "find the paper Attention is All You Need", `reset`, `quit` | 488 seconds in all. Both searches ranked 5 papers, the follow-up began with "Essay 2:", the comparison gave a table, and the lookup gave "Found on arXiv: Attention Is All You Need". |
| A paper's link pasted in the terminal | `https://arxiv.org/abs/1706.03762`, then "what problem does it solve?" | 27 seconds for both. The paper was found, and the question was answered from it. |
| Ollama not running | The program pointed at a closed port, with one question | A report with no papers after 2 seconds. Its warnings say "Failed to connect to Ollama. Please check that Ollama is downloaded, running and accessible." |

**Ran later on December 11, after the test files moved into `tests/`.**

| What | How | Result |
|---|---|---|
| All unit tests | `python3 -m unittest`, from the project folder | 96 of 96 passed, and none was skipped |
| Each test file on its own | `python3 -m unittest tests.test_routing`, and the same for the other four | 41, 24, 7, 10, and 14 tests passed |

The earlier rows in this section that name a test file show the command as it was run then, when the test files were in the project folder.

**Ran later on December 11, for the web page's layout.** The page was opened in Google Chrome without a window, driven by a script (Playwright). To skip the wait for a search, a small wrapper filled the page's state with a saved report and a long chat, and then ran the real `web_app.py`.

| What | How | Result |
|---|---|---|
| The page before the change | A 1440 by 900 window, with a finished search and 11 chat messages | The page was 4,825 pixels tall. At the newest message the Research library was out of view, and the right half of the window was empty. |
| Pane sizes | Windows of 1920 by 1200, 1440 by 900, 1280 by 720, and 1024 by 768 | Both panes were as tall as the window allowed and level with each other, and the page did not scroll. In the 1280 by 720 window the messages kept 279 pixels with the list of papers open. |
| A narrow window | 430 by 900 | The library pane sat under the chat pane, and the page scrolled |
| Light and dark | The same page with the browser set to each | Both rendered with Streamlit's own colors. The layout sets no color. |
| A whole search | `Search`, then a question, with the search itself replaced by an 8-second stand-in and the model calls real | The input box stayed inside the chat pane. The "Tool call: research" box showed under the question while the search ran. Afterward the list "Papers you can ask about (5)" was at the top of the chat pane, and the library showed "Research 1". |
| Chatting | The list folded away, then "thanks!", then the list opened, then "what is the title of paper 4?", with the library scrolled down first | The messages moved to the newest message each time. The list stayed folded or open as it was left. The library stayed at the same scroll position. The page did not scroll. |
| One paper, and no papers | The state after a one-paper lookup; a new conversation | A list with the one paper; no list |
| Unit tests | `python3 -m unittest`, from the project folder | 103 of 103 passed |
| The earlier web checks | The 13 checks with a fake model, from the run for the one-paper lookup | 13 of 13 |
| A search after `MIN_RELEVANCE` became 1 | `run` from `research_pipeline.py` on the README's question about self-driving cars in snow | 72 seconds and 3 ranked papers, with grades 90, 1, and 1 (problem 3) |

**Ran later on December 11, for the cleaned question and the live view of a search.**

| What | How | Result |
|---|---|---|
| The user's example | `_model_tool_call` on "so, uh, how can a bunch of phones, like, train an AI model together without, um, sharing people's private data?" | The tool call held "how can a bunch of phones train an AI model together without sharing people": cut at the apostrophe, so not a faithful copy |
| Three ways to get a cleaned question from the model | 35 spoken questions: the tool call as it is, the tool call with typographic apostrophes, and a plain second request | Faithful copies: 15, 19, and 30 of 35 |
| The whole of `plan_tool_call` | The same 35 questions, with the real model | The question came from the tool call 15 times, from the second request 15 times, and from LitScout's own cleanup 5 times. All 35 were faithful copies with no filler word left. |
| `_without_fillers` | The 10 questions of `test2.json` and 40 other messages | Every sample question came out clean. "apps like netflix", "do you know anything about ...", and "what kind of data" kept their words. |
| Routing after the change to `_without_fillers` | All 432 routing messages again (problem 10) | The same number went the right way as before. One message of the working set got better ("hmm ok"), and one of independent set 2 got worse: a new topic that opens with "oh and, um, another thing" is now answered from the papers. Independent set 2 is at 38 of 40 and 55 of 60. |
| The live view, on a real search's messages | The 66 progress messages of an earlier real search, fed to `SearchProgress` one by one | At most four lines at every moment. The summary read "Search rounds: 2 · papers screened: 15 · papers ranked: 5". |
| The live view in the browser | The same messages replayed in the page, a quarter of a second apart | The status box was 252 to 275 pixels tall with the tool call and all four lines. No page error. |
| The live view and the record, with a real search | The real page in Chrome, driven by a script, with the real model and the real arXiv: `Search`, then the user's example question | The tool call read `research(question="How can a bunch of phones train an AI model together without sharing people's private data?")`, and the reply gave the note "The model cleaned the question in a second request, because its tool call changed other words." The status box changed 100 times in 4 search rounds, and it always held the same four items: the step, "Searching for:", "Keywords:", and the counts. In a window 1,440 pixels wide it was about 275 pixels tall, and about 300 in the first round, where the four keyword sets took two lines. The search screened 76 papers and ranked 5. "How this search ran" then showed the searched question, all 8 keyword sets, and "Search rounds: 4 · papers screened: 76 · papers ranked: 5". No page error. The reply came after 7 minutes 16 seconds, but a second search was using the model at the same time, so this is not how long a search takes on its own. |
| Paper titles with Markdown characters | Seven titles replayed in the page: `$c^+$GAN: Complementary Fashion Item Recommendation`, which the real search had met, and six made-up ones | Before the fix the page showed `*very*` in italics, `__federated__` in bold, and `$c^+$` as a formula. With `plain_text`, six of the seven titles are shown exactly as they are. The seventh still changes: Streamlit turns `:smile:` into an emoji and takes `:red[` as a color mark. The box kept its height for all seven. |
| Unit tests | `python3 -m unittest`, from the project folder | 117 of 117 passed |

**Not run.** The README's Windows commands. The web page by hand, or in Safari or Firefox. An older Streamlit than 1.68. `main_adjust.py`, which has since been deleted. The full `score.py` sets for the four tools other than the screener. All 10 requests of `test2.json` in file mode (two of its questions were used). The README's install steps on a clean computer.

**Limits of the numbers.**

- The counts are small: 3 to 30 tries per feature. They are enough to show that something fails. They are not enough to prove "more than 95% reliability".
- The model's answers can differ on another computer or another version of Ollama.
- The laptop went to sleep for 16 minutes during the first terminal search. The time given for that search is working time, taken from Ollama's log. The later runs were not interrupted.
- arXiv answered throughout. One request timed out and worked on the second try. Earlier the same day, at commit `995cb20`, arXiv turned this network away (error 429) for a while, and searches then found few papers; that can happen again.
- Three results come from that earlier commit, in files that have not changed since: the second set of 15 comparisons, and the try-outs of the fixes for problems 4 and 9.
- The two independent sets of routing messages were written to include hard cases. More than half of their small-talk messages are questions about LitScout itself, which ordinary use has fewer of. Each set has 100 messages: enough to compare two versions of the code, and not enough to prove "more than 95%".

## 11. Mac setup for arXiv

`explain_problem` in `llm/arxiv_api.py` tells the user to see "Mac setup for arXiv" in PLAN.md. PLAN.md has been removed, so the steps are kept here.

Python installed from python.org on a Mac cannot make secure connections until its certificates are installed. Until then, every request to arXiv fails with "certificate verify failed". Python installed with Homebrew or Anaconda does not need this step. arXiv needs no account, key, or password.

1. Find your Python version: `python3 --version` (for example, `Python 3.15.0`).
2. Install the certificates. In Terminal, with your own version number in place of `3.15`:

   ```bash
   "/Applications/Python 3.15/Install Certificates.command"
   ```

   Or double-click `Install Certificates.command` in Finder, under Applications, in the Python 3.x folder.
3. Check that it worked. From the project folder, run:

   ```bash
   python3 -c "from llm.arxiv_api import fetch_paper; print(fetch_paper('1706.03762')['title'])"
   ```

   The last line printed should be `Attention Is All You Need`.

If step 3 fails:

| The error says | Cause | Fix |
|---|---|---|
| `certificate verify failed` | Step 2 was not done for the Python that is running | Do step 2. If it still fails, the version in step 1 is different from the folder you used. |
| `nodename nor servname provided` or `Network is unreachable` | No internet connection | Reconnect, or switch networks |
| `timed out` or `HTTP Error 503` | arXiv is slow or busy | Wait a minute and try again |
| `too many requests` or `HTTP Error 429` | arXiv counts requests per network address and is turning this one away | Wait a few minutes before running again; each run while blocked keeps the block going. If it happens every time, the network may be shared with many people (university Wi-Fi, a VPN, iCloud Private Relay). Turn off the VPN or Private Relay, or try another network, such as a phone hotspot. |

## 12. Context window

This section explains what a context window is, how to see how full it is, what Ollama does when it is full, and what LitScout does about it. The facts come from Ollama's documentation (linked at the end) and from tests on the test computer on December 11, 2026.

### 12.1 What it is

A model reads and writes text as tokens. A token is a word or a piece of a word. In the test runs, 216 words of an abstract were 264 tokens, and a full LitScout report of 1,715 words was about 2,400 tokens.

The context window is the most tokens the model can hold in one call. It has to fit everything the model is sent (the system message, earlier messages, the papers, the new question) and everything it writes back. Ollama calls its size `num_ctx`.

### 12.2 The numbers for llama3.2

| What | Value | Where it comes from |
|---|---|---|
| The most llama3.2 can use | 131,072 tokens | `ollama show llama3.2` prints "context length 131072" |
| What Ollama gives a call that sets no `num_ctx` | "4k" with less than 24 GiB of video memory, "32k" with 24 to 48 GiB, "256k" with 48 GiB or more | Ollama's "Context length" page. Its FAQ says 4096. On the test computer `ollama ps` shows 4096. |
| What LitScout asks for | 4,096 for the general chat in the web page; 8,192 for the overview; 12,288 for a comparison; 16,384 for an answer from the papers; no setting, so Ollama's default, for the search steps and the tool call | The `num_ctx` in each call (section 7) |

Two costs come with a bigger window:

- **Memory.** Ollama's documentation says: "Setting a larger context length will increase the amount of memory required to run a model."
- **Reloads.** Ollama loads the model again each time a call asks for a different window size. That took about 1 second each time on the test computer.

Ways to change the window, from the documentation:

- `num_ctx` in the `options` of a call. This is what LitScout does.
- The `OLLAMA_CONTEXT_LENGTH` environment variable when the Ollama server starts.
- `/set parameter num_ctx 8192` inside `ollama run`.
- The context-length slider in the Ollama app's settings.

### 12.3 How to see it

| What you want to know | How |
|---|---|
| The most the model can use | `ollama show llama3.2`. In Python: `ollama.show("llama3.2").modelinfo["llama.context_length"]` |
| The window of the model that is loaded right now | `ollama ps`, in the CONTEXT column. In Python: `ollama.ps().models[0].context_length` |
| How many tokens one call used | Two numbers that come back with every reply: `prompt_eval_count`, the tokens the model read, and `eval_count`, the tokens it wrote. Their sum is what the call used of its window. |

LitScout uses the third way. `context_usage(response, limit, label)` in `main_chat.py` reads the two counts from a reply and pairs them with the `num_ctx` the call was made with.

### 12.4 What Ollama does when the window is full

The Ollama pages read for this review do not say. These results were measured on the test computer (Ollama 0.40.19). Each test put a code word in the first message and asked for it in the last.

| Test | Result |
|---|---|
| A conversation that fits: 612 tokens in a window of 2,048 | The model gave the code word. |
| A conversation about twice the size of the window | No error, and the reply looked normal (`done_reason` was "stop"). Ollama reported 1,940 tokens read: it had cut the oldest messages to make the rest fit. The model could no longer give the code word. |
| The same, with a system message | The system message was kept. The oldest of the other messages were cut. |
| One message longer than the window: about 1,400 tokens in a window of 1,024 | Ollama's log said "truncating input prompt limit=514 prompt=1419". Only 514 tokens were read, and the start of the message was lost. |
| A reply that grows past the window of 1,024 | The reply kept going, to 1,323 tokens. Ollama's log said "context shift" with "n_discard = 509": it dropped the older half of the text and kept writing. |
| The same prompt sent twice | The same count both times. |

So Ollama does not tell the program that it cut anything. There is no error, and the reply looks like any other. The signs are the token counts and a warning line in Ollama's own log file.

### 12.5 How much of the window LitScout's calls use

Measured on one search (five papers on quantum error correction, the longest abstract 224 words) and one web session.

| Call | Tokens read | Tokens written | Window | Share used |
|---|---|---|---|---|
| The tool call for a new search | 295 | 26 | 4,096 | 8% |
| `classify_intent`: is the message about LitScout? | 421 | 3 | 4,096 | 10% |
| `classify_intent`: the current topic or a new one? | 420 | 2 | 4,096 | 10% |
| `classify_intent`: which subject does the message name? | 254 | 6 | 4,096 | 6% |
| `clarify_question` | 764 | 82 | 4,096 | 21% |
| `build_queries` | 409 | 28 | 4,096 | 11% |
| `screen` | 907 | 61 | 4,096 | 24% |
| `grade_papers` | 562 | 43 | 4,096 | 15% |
| `extract` | 1,386 | 135 | 4,096 | 37% |
| `summarize` | 1,795 | 101 | 4,096 | 46% |
| `explain` | 433 | 44 | 4,096 | 12% |
| `explain_topic`, the claims for 5 papers | 2,490 | 236 | 8,192 | 33% |
| `compare_papers`, 3 papers | 2,324 | 375 | 12,288 | 22% |
| `answer_from_memory`, one named paper | 1,268 | 200 | 16,384 | 9% |
| `answer_from_memory`, a question about all 5 papers, no earlier messages | 5,402 | 456 | 16,384 | 36% |
| The reply after a search in the web page | 6,089 | 170 | 16,384 | 38% |
| The first general-chat message in the web page | 100 | 58 | 4,096 | 4% |

What this shows:

- **The search steps have room for an arXiv abstract.** The fullest is `summarize`, because its prompt carries four long examples.
- **The call that can fill up is `answer_from_memory` when no paper is named.** The five papers alone are about 5,200 tokens. Then up to 7 earlier messages are added, and a full report in the history is about 2,400 tokens. After several searches and comparisons in one terminal conversation, the 16,384 tokens can run out.
- **The general chat fills up with long messages.** In the live web session, two pasted texts of about 1,900 tokens each took the chat to 4,064 of 4,096 tokens.
- **Supplied papers are not limited to an abstract.** From the counts above, `summarize` has room for about 2,000 words of paper text. A longer supplied text would be cut by Ollama, as in the fourth test of 12.4. This was not tried.

### 12.6 What LitScout does about it

1. **It sets the window for each kind of call.** Calls that carry papers get more: 8,192, 12,288, or 16,384 tokens. The general chat in the web page is set to 4,096 in every call, so the limit shown to the user is the limit the model really has.
2. **It keeps prompts small.** The general chat sends the system message and the last 12 messages. `answer_from_memory` sends at most 7 earlier messages, and only the named papers when the user names a rank. Most search steps, the tool call, and the three routing calls cap the length of the reply.
3. **It counts.** After every general-chat reply and every answer from the papers, `context_usage` records the tokens read, the tokens written, and the limit.
4. **It shows the count in the web page.** The sidebar has a "Context window" bar, for example "660 of 4,096 tokens (16%)", with a line that says which call it was and how many tokens were read and written. Before the first reply it says how many tokens the general chat can hold.
5. **It warns before the conversation is cut off.** `context_warning` gives two levels.
   - **Almost full**, when a call used 80% or more of its window: "The context window is almost full. When it is full, the oldest messages are cut off and LitScout forgets them. Please start a new conversation soon."
   - **Full**, when the tokens used reach the limit, or the tokens read reach 90% of it: "The context window is full. The oldest messages are being cut off, so LitScout no longer sees the start of this conversation. Please start a new conversation." The 90% comes from the second test in 12.4: after Ollama cut old messages, the tokens read were still 95% of the window.
   - The web page shows the warning under the chat and adds "Click **New conversation** in the sidebar." The terminal prints it after the reply and adds "Type reset to start one."
6. **A new conversation clears everything.** The "New conversation" button (web page) and `reset` (terminal) start a new `LitScout`, with an empty history and no reading.

Seen in the live web session: after a search the bar read "6,259 of 16,384 tokens (38%)". After one pasted text it read "2,127 of 4,096 tokens (52%)" with no warning. After a second it read "4,064 of 4,096 tokens (99%)", and the page showed the "full" message.

### 12.7 What this does not do

- **The bar shows the last call only**, either a general-chat reply or an answer from the papers. Comparisons and search steps are not shown.
- **"Full" is worked out from the counts.** If Ollama cuts one very large old message, the tokens read can fall well below 90% of the window, and the page would show "almost full" or nothing. This was not tried.
- **The general chat forgets by message count too.** It keeps the last 12 messages, so a thirteenth pushes the oldest out even when the window has room.
- **Nothing shortens or sums up old messages.** A new conversation is the only remedy offered.
- **The general chat has no cap on the length of a reply.**
- **Ways to handle the limit that are not used:** ask for a bigger window (llama3.2 allows up to 131,072 tokens, at a cost in memory), cut old messages by token count and not by message count, or replace old messages with a short summary.

Sources:

- [Context length - Ollama documentation](https://docs.ollama.com/context-length)
- [FAQ - Ollama documentation](https://docs.ollama.com/faq)
- [Usage - Ollama API documentation](https://docs.ollama.com/api/usage)
- [List running models - Ollama API documentation](https://docs.ollama.com/api/ps)
- [Chat - Ollama API documentation](https://docs.ollama.com/api/chat)
