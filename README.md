# LitScout

LitScout is a literature-review assistant. A researcher can enter a research question—originally spoken and potentially containing speech-to-text filler words—and LitScout searches arXiv, retrieves paper information, screens papers for relevance, ranks the strongest matches, and explains in plain language why they may be worth reading. Researchers can also submit recommended arXiv citations for verification.

LitScout runs its LLM calls locally with Ollama and the `llama3.2` model. This keeps model use consistent across teammates and means the model runs on the user's computer. An internet connection is still required to retrieve papers from arXiv and to install/download the model and project dependencies.

Click the image below, or [watch the demo on YouTube](https://www.youtube.com/watch?v=qTRTC9entlE).

[![Watch the demo](https://img.youtube.com/vi/qTRTC9entlE/maxresdefault.jpg)](https://www.youtube.com/watch?v=qTRTC9entlE)

## Contents

- [What LitScout does](#what-litscout-does)
- [Quick start](#quick-start)
- [Set up LitScout](#set-up-litscout)
- [Use LitScout](#use-litscout): the [web page](#use-the-web-page), the [terminal](#use-the-terminal), or a [request file](#use-a-request-file)
- [Read a report](#read-a-report)
- [Paper file format](#paper-file-format)
- [Troubleshooting](#troubleshooting)
- [Function guide](#function-guide)

## What LitScout does

For each research request, LitScout:

1. Clarifies the spoken research question and builds arXiv search queries.
2. Searches arXiv through its API and retrieves candidate-paper information.
3. Screens and ranks papers against the research question, using their abstracts as evidence.
4. Presents the strongest available matches with titles, arXiv links, relevance reasons, and plain-language explanations.
5. Checks each researcher-supplied citation against arXiv, reports whether it is real and relevant, and avoids inventing papers, links, or findings.

A researcher-supplied paper does not have to appear in the final ranking. If stronger matches are found, the supplied paper may be omitted from the ranked list, but its citation is still checked and the result should explain why it was not included when applicable.

## Quick start

If Python 3.11 or newer and Ollama are already on your computer, five commands take you to the web page. On Windows, type `py` wherever a command says `python3`.

```bash
git clone --branch phase3-paper-comparison https://github.com/jooyeonlee118/ls-baker.git
cd ls-baker
python3 -m pip install -r requirements.txt
ollama pull llama3.2
python3 -m streamlit run web_app.py
```

A page opens in your browser. Type `Search` and press Enter. Then type your research question and press Enter. The answer takes about 2 to 6 minutes.

The rest of this guide goes through the same steps one at a time, and then shows everything LitScout can do.

## Set up LitScout

LitScout runs on your own computer. Nothing is hosted online, so every person who wants to use it does this setup once.

### What you need

- A computer that can run Ollama: macOS, Windows, or Linux.
- Python 3.11 or newer.
- About 2 GB of free disk space for the `llama3.2` model.
- An internet connection. It is needed for the downloads and for every search, because the papers come from arXiv. You do not need an account, a password, or an API key.

LitScout was tested with Python 3.15 on a Mac laptop with 16 GB of memory.

### Step 1. Get the code

The code is in the team's GitHub repository, on the `phase3-paper-comparison` branch:

- Repository: [jooyeonlee118/ls-baker](https://github.com/jooyeonlee118/ls-baker/tree/phase3-paper-comparison)
- Branch: `phase3-paper-comparison`

**With Git.** Open Terminal on a Mac, or PowerShell on Windows, and run:

```bash
git clone --branch phase3-paper-comparison https://github.com/jooyeonlee118/ls-baker.git
cd ls-baker
```

**Without Git.** Open the repository link above, check that the branch shown is `phase3-paper-comparison`, choose **Code → Download ZIP**, and extract the file. Then open a terminal in the extracted folder, which is named `ls-baker-phase3-paper-comparison`.

**To update a copy you already have,** open a terminal in its folder and run:

```bash
git checkout phase3-paper-comparison
git pull origin phase3-paper-comparison
```

If GitHub says the repository is private or access is denied, ask the repository owner for access.

Run every command in the rest of this guide from inside that folder. This guide calls it the project folder.

### Step 2. Install the Python packages

On a Mac or on Linux:

```bash
python3 -m pip install -r requirements.txt
```

On Windows:

```powershell
py -m pip install -r requirements.txt
```

This installs two packages: `ollama`, which talks to the model, and `streamlit`, which runs the web page.

### Step 3. Install Ollama and download the model

1. Download Ollama from [ollama.com](https://ollama.com/) and install it. On a Mac or on Windows, open the Ollama app once. It then keeps running in the background.
2. Download the model LitScout uses. It is about 2 GB, so this can take a while:

   ```bash
   ollama pull llama3.2
   ```

3. Check that the model is there:

   ```bash
   ollama list
   ```

   The list should have a line that starts with `llama3.2`. If the command prints an error and no list, Ollama is not running: open the Ollama app, or run `ollama serve` in a second terminal window and leave it open.

### Step 4. Check the setup

These two commands are optional. They take a few seconds, and they tell you now whether a search will work later.

Check the model:

```bash
ollama run llama3.2 "Say hello in five words."
```

It should print a short greeting.

Check the connection to arXiv (on Windows, type `py` in place of `python3`):

```bash
python3 -c "from llm.arxiv_api import fetch_paper; print(fetch_paper('1706.03762')['title'])"
```

The last line it prints should be `Attention Is All You Need`.

If either check fails, see [Troubleshooting](#troubleshooting).

## Use LitScout

There are three ways to use LitScout. They share the same search.

| Way | Command | Use it when |
|---|---|---|
| [Web page](#use-the-web-page) | `python3 -m streamlit run web_app.py` | You want the easiest way: a chat on the left, and a library of the papers found on the right. |
| [Terminal](#use-the-terminal) | `python3 main_chat.py` | You prefer to type in the command line. |
| [Request file](#use-a-request-file) | `python3 main_chat.py examples/request.json` | You want to check papers that someone recommended to you, or run several questions in one go. |

What you can do in each:

| What you can do | Web page | Terminal | Request file |
|---|---|---|---|
| Search arXiv with a question in your own words and get up to five ranked papers | Yes | Yes | Yes |
| Read an overview of what the papers say, with the abstract sentences behind each claim | Yes | Yes | Yes |
| Ask questions about the papers found | Yes | Yes | No |
| Compare two or three of the papers side by side | Yes | Yes | No |
| Look up one paper by its title, arXiv link, or DOI | Yes | Yes | No |
| Check papers someone recommended: is each one real, and does it fit your question? | No | No | Yes |
| Rank papers you already have, with no search | Yes, by uploading a file | No | Yes, with `top_papers` |
| Download the report as a text file | Yes | No | No |
| Chat without searching | Yes | No | No |

**How long things take.** A search takes about 2 to 6 minutes, because the model runs on your computer and reads every abstract. Looking up one paper takes about 15 seconds. A comparison or an answer about the papers takes from a few seconds to half a minute.

**How to ask.** Type the question the way you would say it. Filler words are fine: LitScout removes them. For example:

```text
umm so like, how do self-driving cars, you know, see the road when it snows?
```

A topic works too, such as `quantum error correction`.

### Use the web page

**1. Start it.** On a Mac or on Linux:

```bash
python3 -m streamlit run web_app.py
```

On Windows:

```powershell
py -m streamlit run web_app.py
```

The terminal prints `Local URL: http://localhost:8501`, and the page opens in your browser. If it does not open, copy that address into the browser yourself.

- The first time you ever run Streamlit, it may ask for your email address in the terminal. Press Enter to skip the question.
- Streamlit may also print a tip about installing "the Watchdog module". You can ignore it.
- Keep the terminal window open while you use the page. It also shows the progress of each search.
- To stop LitScout, press **Ctrl+C** in the terminal.

**2. Look at the page.** Two boxes fill the window, and the settings are in a sidebar.

- **The chat**, in the left box. You type in the input box at the bottom of it.
- **Research library**, in the right box. Every paper LitScout finds is kept here, with its details.
- **Research settings**, in the sidebar: a **New conversation** button, a place to upload your own papers, and a **Context window** bar.

Each box scrolls on its own, so the library stays where you left it while the chat moves on.

**3. Search for papers.**

1. The page asks: "Welcome to LitScout, Do you want to chat with me or search for ArXiv articles? (please type in Chat or Search)". Type `Search` and press Enter.
2. The page asks: "What research question would you like me to use to find arXiv articles?" Type your question and press Enter.
3. Wait 2 to 6 minutes. A box labeled **Tool call: research** shows the search as it runs, in a few short lines: your question without its filler words, the step the search is on, the question in its cleaned-up form, the keywords it is searching arXiv for, and how many papers it has screened and found.
4. Read the answer in the chat. It has a line that starts with **Tool call:**, a short answer written from the papers found, an **Overview across these papers**, and a hint about comparing papers.
5. Look at the top of the chat box. A list called **Papers you can ask about** now shows the ranked papers by number, and it stays there while the chat scrolls. Each title is a link to the paper on arXiv. Click the list's heading to fold it away or open it again.
6. Open the papers in the **Research library** on the right. Click a title to see the paper's arXiv link, why to read it, its task, data, method, and results with the abstract sentence behind each, a three-point summary, an explanation in plain English, and the abstract itself.
7. Click **How this search ran**, under the heading of a search, to see the question that was searched, the keywords, and how many papers were screened.
8. Click **Download report** to save the whole report as a text file.

**4. Ask about the papers.** After a search you can type questions in the chat. The answers are written from the abstracts of the papers found. Questions that name one paper by its number work best. The numbers are the ones in the list at the top of the chat box.

```text
explain paper 2 in plain words
what method does paper 1 use?
```

An answer about one paper starts with "Essay 2:" and that paper's title.

**5. Compare papers.** Type `compare` and two or three paper numbers:

```text
compare 1, 3
```

LitScout answers with a table called "Paper comparison". It has one column for each paper and four rows: research question, method, data or setting, and reported finding. The cells are quotes from each paper's abstract, and the quoted sentences are listed again under the table.

**6. Search again.** Type `Search Article` and press Enter. Then type the next question. Each search is added to the Research library, with the newest on top. The list at the top of the chat box then shows the papers of the newest search, because those are the papers the chat answers about.

**7. Look up one paper.** When the page is waiting for a research question (after `Search` or `Search Article`), you can send one paper instead: its title, its arXiv link, its arXiv ID, or its DOI.

```text
Attention Is All You Need
https://arxiv.org/abs/1706.03762
10.48550/arXiv.1706.03762
```

Send one of these, not all three. LitScout shows that one paper, with its link, an explanation, a summary, and key details. This takes about 15 seconds.

A title must be the paper's exact title; capital letters and punctuation do not matter. If no arXiv paper has exactly that title, LitScout takes what you typed as a topic and runs a normal search. To insist on one paper, type `find the paper` before the title. LitScout then tells you when the paper is not on arXiv, and lists the closest titles it found.

**8. Rank papers you already have.** LitScout can rank your own list of papers against a question, with no arXiv search.

1. In the sidebar, under **Optional: supply papers as JSON**, upload a file. Try `examples/papers.json` from this repository. [Paper file format](#paper-file-format) shows how to write your own.
2. Type `Search` (or `Search Article`), and then your question. For the example file, ask `how do quantum computers deal with errors?`
3. LitScout grades and ranks the papers in the file and explains each one. For the example file this takes about a minute and a half. Supplied papers get no three-point summary: under the list, the page shows a line such as "Paper 1: summary failed" for each paper.

Remove the file from the sidebar when you want to search arXiv again.

**9. Chat.** If you type `Chat` at the start, LitScout talks with you and does not search. It does not know any papers until you run a search. Type `Search Article` when you want one.

**10. Start over.** Click **New conversation** in the sidebar. It clears the chat and the library. Do this too when the page warns that the context window is almost full or full: the model can only keep a limited amount of text in mind, and the **Context window** bar shows how much of that the last reply used.

### Use the terminal

Start the conversation. On a Mac or on Linux:

```bash
python3 main_chat.py
```

On Windows:

```powershell
py main_chat.py
```

LitScout prints:

```text
Starting LitScout...
LitScout | Type quit to exit or reset to clear history.

You:
```

Type a research question after `You:` and press Enter. LitScout prints a line such as `[LitScout] Tool call: research(question="how do self-driving cars see the road when it snows")`, then the progress of the search, and after 2 to 6 minutes the report. [Read a report](#read-a-report) explains its parts.

Then keep typing. What you can type:

| To do this | Type something like |
|---|---|
| Search for papers | `how do robots learn to walk on their own using reinforcement learning?` |
| Ask about one of the papers | `explain paper 2 in plain words` |
| Compare two or three of the papers | `compare 1, 3` |
| Search for a different subject | A new question, or `find papers about wildfire spread prediction` |
| Look up one paper | `find the paper Attention is All You Need`, or paste its arXiv link or DOI |
| Forget everything and start over | `reset` |
| Leave | `quit` |

The terminal is made for research questions. Greetings and small talk get odd replies there. To chat, use the web page.

### Use a request file

A request file holds one or more questions, and for each question the papers that someone recommended to you. This is the way to find out whether a recommended paper is real and whether it fits your question.

**Run the example.** On a Mac or on Linux:

```bash
python3 main_chat.py examples/request.json
```

On Windows:

```powershell
py main_chat.py examples/request.json
```

**The file.** `examples/request.json` looks like this:

```json
[
  {
    "question": "umm so like, how do self-driving cars, you know, see the road when it snows?",
    "papers": [
      "10.48550/arXiv.2008.05402",
      "10.48550/arXiv.1706.03762",
      {
        "doi": "10.48550/arXiv.2101.99999",
        "title": "A paper my advisor told me about"
      }
    ]
  }
]
```

- The file is a list of requests. LitScout runs them one after another and prints one report for each.
- `question` is required.
- `papers` is optional. Leave it out, or write `[]`, to search with no recommended papers.
- Each paper is an arXiv DOI in quotes, or an object with a `doi`, a `title`, or both. A paper with only a `title` is looked up by that exact title.

**The result.** For each request LitScout prints `CASE 1/1`, the progress of the search, and then the report. The report starts with the papers you recommended:

```text
YOUR RECOMMENDED PAPERS
10.48550/arXiv.2008.05402 — REAL_FITS
  DAWN: Vehicle Detection in Adverse Weather Nature Dataset
  https://arxiv.org/abs/2008.05402
  The paper is real and fits the research question.
10.48550/arXiv.1706.03762 — REAL_NOT_FIT
  Attention Is All You Need
  https://arxiv.org/abs/1706.03762
  The paper is real, but it does not fit the question. It proposes a new simple network architecture, the Transformer, based solely on attention mechanisms.
10.48550/arXiv.2101.99999 — BROKEN
  The DOI is broken: no paper exists.
```

| Status | Meaning |
|---|---|
| `REAL_FITS` | The paper is on arXiv and fits your question. It joins the ranking with the papers LitScout finds itself. |
| `REAL_NOT_FIT` | The paper is on arXiv, but it does not fit your question. The reason is given. |
| `BROKEN` | No paper on arXiv has this DOI. |
| `UNCHECKED` | The paper could not be checked, for example because arXiv could not be reached. Try again later. |

The ranked papers follow, as in every report.

**More samples.** `TEST3.json` has 3 requests and `test2.json` has 10. Each request takes 2 to 6 minutes, so `test2.json` can take up to an hour.

**Keep the output.** To save everything LitScout prints to a file, add `> report.txt` to the command:

```bash
python3 main_chat.py examples/request.json > report.txt
```

**Rank your own papers from a file.** A request can carry `top_papers` in place of `papers`: a list of papers with their own text, in the [paper file format](#paper-file-format). LitScout then ranks those papers against the question and does not search arXiv.

## Read a report

Every search ends with a report. The web page shows the same parts in its Research library. This is the report for `examples/request.json`, shortened. Three dots mark where lines were left out.

```text
LitScout

You asked: umm so like, how do self-driving cars, you know, see the road when it snows?
Searching for: How do self-driving cars see the road when it snows?
Clarification note: Removed filler words and polite phrases to clarify the question.
Search queries: road perception snowy conditions; vehicle perception snowy road; snowy road sensing technology; ...

YOUR RECOMMENDED PAPERS
10.48550/arXiv.2008.05402 — REAL_FITS
  DAWN: Vehicle Detection in Adverse Weather Nature Dataset
  https://arxiv.org/abs/2008.05402
  The paper is real and fits the research question.
...

TOP PAPERS FOR YOUR QUESTION

1. DAWN: Vehicle Detection in Adverse Weather Nature Dataset
https://arxiv.org/abs/2008.05402
Why read it: The paper directly addresses the research question of how self-driving cars see the road when it snows by presenting a new dataset (DAWN) ...
Key details:
- Task: Evaluating the performance of computer vision algorithms for scene understanding in adverse weather conditions Evidence: "Recently, self-driving vehicles have been introduced with several automated features ..."
- Data: A new dataset called DAWN consisting of real-world images collected under various adverse weather conditions Evidence: "To this end, we present a new dataset (benchmark) consisting of real-world images collected under various adverse weather conditions called DAWN."
- Method: ...
- Results: Not specified
Summary:
- Self-driving vehicles face challenges in adverse weather conditions such as heavy fog, rain, snow, and sandstorms. [S3]
- The DAWN dataset provides a diverse traffic environment and a rich variety of traffic flow, with 1000 images divided into four sets of weather conditions. [S9]
- ...
From the abstract: "Recently, self-driving vehicles have been introduced with several automated features including lane-keep assistance, queuing assistance in traffic-jam, parking assistance and crash avoidance."
In plain English: Self-driving vehicles have been introduced with several automated features, including lane-keep assistance, queuing assistance in traffic jams, parking assistance, and crash avoidance.

2. All-Weather Object Recognition Using Radar and Infrared Sensing
https://arxiv.org/abs/2010.16285
...

OVERVIEW ACROSS THESE PAPERS
The DAWN dataset provides a diverse traffic environment and a rich variety of traffic flow, with 1000 images divided into four sets of weather conditions. [#1 S9] ...
Abstract evidence:
- [#1 S9] "The DAWN dataset comprises a collection of 1000 images from real-traffic environments, which are divided into four sets of weather conditions: fog, snow, rain and sandstorms."
- ...
```

| Part | What it tells you |
|---|---|
| `You asked` and `Searching for` | Your words, and the cleaned-up question LitScout searched for |
| `Clarification note` | Appears when LitScout found the question unclear as it was typed. It says what was unclear, or what LitScout changed. |
| `Search queries` | The keyword searches it sent to arXiv |
| `YOUR RECOMMENDED PAPERS` | Only in a report from a request file: the check of each paper you recommended. [Use a request file](#use-a-request-file) explains the four results. |
| `TOP PAPERS FOR YOUR QUESTION` | Up to five papers, best first. Each has its title and its arXiv link. |
| `Why read it` | How the paper relates to your question |
| `Key details` | The paper's task, data, method, and results. `Evidence` is the abstract sentence each one comes from. |
| `Summary` | Three points from the abstract. `[S3]` means the third sentence of the abstract. |
| `From the abstract` and `In plain English` | One sentence quoted from the abstract, and an explanation written for "a new student in a research lab" |
| `OVERVIEW ACROSS THESE PAPERS` | Short claims about what the papers say together. `[#1 S9]` means paper 1, sentence 9. The sentences are quoted under `Abstract evidence`. |
| `Warnings` | Anything that went wrong, such as "Found 2 relevant paper(s), fewer than 5." When a warning names one paper, that paper is shown without the part that failed. |

Every title, link, and quote comes from arXiv. The reasons, summaries, and explanations are written by the model from the abstract alone, so read a paper before you rely on what LitScout says about it.

## Paper file format

This is the file you upload on the web page, and the format of `top_papers` in a request file. It is a list of papers. Each paper needs a title, its text, and a link:

```json
[
  {
    "title": "Example paper title",
    "abstract": "Paste the paper's abstract here.",
    "url": "https://arxiv.org/abs/1234.56789"
  }
]
```

- The text can be named `abstract`, `paper_text`, or `content`.
- The link can be named `url`, `link`, or `URL`.
- `examples/papers.json` is a complete file with four papers.

Do not upload a request file here. A request file holds questions; a paper file holds papers.

## Troubleshooting

| What you see | What it means | What to do |
|---|---|---|
| `command not found: python3`, or `'python3' is not recognized` | This computer starts Python with a different word, or Python is not installed. | On Windows, type `py` in place of `python3`. If that fails, try `python`. If that fails too, install Python from [python.org](https://www.python.org/downloads/). |
| `No module named streamlit` or `No module named 'ollama'` | The packages are not installed for the Python you are running. | Do [step 2](#step-2-install-the-python-packages) again. Start it with the same word, `python3` or `py`, that you use to start LitScout. |
| `Error: Invalid value: File does not exist: web_app.py`, or `can't open file ... main_chat.py` | The terminal is not in the project folder. | Type `cd` and the path to the project folder, and run the command again. |
| "Failed to connect to Ollama. Please check that Ollama is downloaded, running and accessible." In the terminal it is in the report's `Warnings`, and the report has no papers. On the web page the chat says "Request failed". | Ollama is not running. | Open the Ollama app, or run `ollama serve` in a second terminal window. Check with `ollama list`, then ask again. |
| `model 'llama3.2' not found` | The model is not downloaded. | Run `ollama pull llama3.2`. |
| `certificate verify failed` when LitScout contacts arXiv | On a Mac, Python from python.org cannot make secure connections until its certificates are installed. | In Finder, open Applications, open the Python folder (for example **Python 3.15**), and double-click **Install Certificates.command**. Then do the arXiv check in [step 4](#step-4-check-the-setup). |
| `too many requests` or `HTTP Error 429` | arXiv is turning your network away for now. It counts requests for each network address. | Wait a few minutes and try again. If it keeps happening, turn off your VPN or try another network. |
| `timed out` or `HTTP Error 503` | arXiv is slow or busy. | Wait a minute and try again. |
| A search runs for several minutes | This is normal. A search takes 2 to 6 minutes. | Watch the terminal: it prints each step. Keep the computer awake until the search is done. |
| "Found 2 relevant paper(s), fewer than 5." | arXiv has few papers that fit the question. It covers physics, mathematics, and computer science far better than, for example, medicine. | Ask a broader question, or word it differently. |
| "Please type **Chat** or **Search** to choose a mode." | The web page is waiting for you to choose. | Type `Search` to look for papers, or `Chat` to talk. Then type your question. |
| "The requested paper is unavailable. Available ranks: 1, 2, 3, 4, 5." | You named a paper number that is not in the list. | Use one of the numbers shown. |
| "Choose two or three different paper ranks from 1 to 5." | A comparison needs two or three papers from the list. | Type, for example, `compare 1, 3`. |
| "The context window is almost full" or "The context window is full" | The conversation is too long for the model to keep in mind. | Click **New conversation** on the web page, or type `reset` in the terminal. |
| "Request failed: Paper 1 needs a title.", or another message about the uploaded file | The file you uploaded is not in the paper file format. | Compare it with `examples/papers.json`. See [Paper file format](#paper-file-format). |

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

