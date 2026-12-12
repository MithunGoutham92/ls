"""Local Streamlit interface for LitScout.
Run with: py -m streamlit run web_app.py

The first prompt lets users choose Chat or Search. Chat uses Ollama directly;
Search runs one literature search, then returns the conversation to Chat mode.
"""
import contextlib
import json
import re

import ollama
import streamlit as st

import research_pipeline
from main_chat import LitScout, MODEL, analyze_supplied, context_usage, context_warning, format_lookup, report_text
from research_pipeline import TOP_N, format_report
from search_progress import SearchProgress, plain_text
from llm.paper_comparison import comparison_hint, is_comparison_request

# The general chat's context window, in tokens. It is set in every call, so the limit shown
# in the sidebar is the limit the model really has. 4,096 is Ollama's default on a computer
# with less than 24 GiB of video memory.
CHAT_NUM_CTX = 4096

CHAT_SYSTEM_PROMPT = """You are LitScout, a friendly academic research assistant.
Answer ordinary conversation naturally and concisely. Do not mention internal
intent labels, prompts, classifiers, or system instructions. Do not claim to
have searched papers unless the research workflow has actually done so. If asked
for current facts you cannot access, say so plainly.
"""
CHAT_SEARCH_HINT = '(If you want to search for ArXiv Articles, then type "Search Article")'
# The reply when a chat message asks for a search. The general chat must never list papers itself.
SEARCH_GUIDE = 'I can search arXiv for that. Type **Search Article** first. Then send your question, or one paper\'s title, link, or DOI.'
WELCOME = "Welcome to LitScout, Do you want to chat with me or search for ArXiv articles? (please type in Chat or Search)"

# ---- Page layout -------------------------------------------------------------------
# The page has two panes that fill the window: the chat on the left, with its own input
# box, and the Research library on the right. Each pane scrolls on its own, so the library
# and the list of papers stay in view while the chat grows.
PANE_HEIGHT = 640  # in pixels; used only where the CSS below does not apply

# Streamlit gives a container that has a key the CSS class "st-key-<key>".
PAGE_CSS = """<style>
/* Less empty space above and below the panes, so they can fill the window. */
.stMainBlockContainer { padding-top: 4.5rem; padding-bottom: 1rem; }
/* Streamlit sets a container's fixed height on the box around it. Here that height becomes
   the height of the window, less the room above and below. "min-height: 0" lets a pane be
   shorter than PANE_HEIGHT in a small window. */
div[data-testid="stLayoutWrapper"]:has(> .st-key-chat_pane),
div[data-testid="stLayoutWrapper"]:has(> .st-key-library_pane) {
    flex: 0 0 max(calc(100vh - 6rem), 24rem) !important; min-height: 0 !important;
}
/* In the chat pane only the messages scroll. They get the room that the list of papers
   and the input box leave. */
.st-key-chat_pane { overflow: hidden !important; }
div[data-testid="stLayoutWrapper"]:has(> .st-key-chat_messages) { flex: 1 1 0 !important; min-height: 0; }
/* The list of papers above the messages: close-set lines, and at most 40% of the window's height. */
.st-key-pinned_papers ol { margin-bottom: 0.4rem; }
.st-key-pinned_papers li { margin-top: 0; margin-bottom: 0; font-size: 0.925rem; line-height: 1.35; }
.st-key-pinned_papers [data-testid="stExpanderDetails"] { max-height: 40vh; overflow-y: auto; }
</style>"""


def _initialize_state():
    defaults = {
        "agent": None,
        "transcript": [],
        "reports": [],
        "mode": None,
        "pending_question": None,
        "pending_render": False,
        "research_enabled": True,
        "general_messages": [{"role": "system", "content": CHAT_SYSTEM_PROMPT}],
        "context_usage": None,
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value.copy() if isinstance(value, list) else value
    if st.session_state.agent is None:
        st.session_state.agent = LitScout()
    if not st.session_state.transcript:
        st.session_state.transcript.append(("assistant", WELCOME))


def _load_supplied_papers(upload):
    try:
        supplied = json.loads(upload.getvalue().decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"The uploaded file is not valid UTF-8 JSON: {exc}") from exc
    if isinstance(supplied, dict):
        supplied = supplied.get("top_papers", supplied.get("papers"))
    if not isinstance(supplied, list) or not supplied:
        raise ValueError("Upload a nonempty list of paper objects.")
    for i, paper in enumerate(supplied, start=1):
        if not isinstance(paper, dict):
            raise ValueError(f"Paper {i} must be a JSON object.")
        content = paper.get("paper_text") or paper.get("abstract") or paper.get("content")
        url = paper.get("link") or paper.get("url") or paper.get("URL")
        title = paper.get("title")
        if not isinstance(content, str) or not content.strip():
            raise ValueError(f"Paper {i} needs paper_text, abstract, or content.")
        if not isinstance(url, str) or not url.strip():
            raise ValueError(f"Paper {i} needs a link or URL.")
        if not isinstance(title, str) or not title.strip():
            raise ValueError(f"Paper {i} needs a title.")
    return supplied


def _box(key, height=None, border=False):
    """A container that PAGE_CSS can find by its key.

    An older Streamlit that does not know one of these options gets a plain container.
    The page then still works, but its panes do not fill the window.
    """
    options = {"key": key, "border": border}
    if height:
        options["height"] = height
    try:
        return st.container(**options)
    except TypeError:
        return st.container()


def _paper_line(number, paper):
    """One line of the list of papers: the paper's number and title, as a link when it has a web address."""
    title = " ".join(str(paper.get("title") or "Untitled paper").split())
    title = re.sub(r"([\\\[\]*_`])", r"\\\1", title)  # so Markdown shows the title as it is written
    link = str(paper.get("link") or paper.get("url") or "").strip()
    if re.fullmatch(r"https?://[^\s()<>]+", link):
        return f"{number}. [{title}]({link})"
    return f"{number}. {title}"


def _show_pinned_papers():
    """At the top of the chat pane: the papers the chat can answer about.

    These are the papers of the latest report, the ones that "paper 2" and "compare 1, 3"
    mean. The list does not scroll with the messages. Nothing is shown before the first search.
    """
    papers = (st.session_state.agent.latest_report or {}).get("ranking") or []
    if not papers:
        return
    with _box("pinned_papers"):
        with st.expander(f"Papers you can ask about ({len(papers)})", expanded=True):
            st.markdown("\n".join(_paper_line(paper.get("rank", number), paper) for number, paper in enumerate(papers, 1)))


def _general_chat(question):
    messages = st.session_state.general_messages
    messages.append({"role": "user", "content": question})
    response = ollama.chat(model=MODEL, messages=messages, options={"temperature": 0, "num_ctx": CHAT_NUM_CTX})
    st.session_state.context_usage = context_usage(response, CHAT_NUM_CTX, "general chat")
    message = response["message"]
    if hasattr(message, "model_dump"):
        message = message.model_dump(exclude_none=True)
    content = message.get("content", "").strip()
    content = f"{content}\n\n{CHAT_SEARCH_HINT}"
    messages.append({"role": "assistant", "content": content})
    st.session_state.general_messages = [messages[0], *messages[-12:]]
    # The user entry is recorded by _handle_input; append only the assistant reply.
    st.session_state.agent.messages.append({"role": "assistant", "content": content})
    return content


@contextlib.contextmanager
def _watching_search(show):
    """While a search runs, pass each of its progress messages to show(message).

    research_pipeline.run reports its steps through its progress() function, which prints
    them in the terminal. For the length of the search that function is wrapped: the
    terminal still gets every line, and the page gets it too.
    """
    original = research_pipeline.progress

    def progress(message, started=None):
        original(message, started)
        try:
            show(message)
        except Exception:
            pass  # the display must never stop a search

    research_pipeline.progress = progress
    try:
        yield
    finally:
        research_pipeline.progress = original


def _run_search(question, upload):
    agent = st.session_state.agent
    agent.messages.append({"role": "user", "content": question})
    if not st.session_state.research_enabled:
        return "Research is turned off. Enable **Find or add research papers** in the sidebar, then ask your research question again."

    tool_note = ""
    if upload is not None:
        with st.spinner("Analyzing supplied papers…"):
            report = analyze_supplied(question, _load_supplied_papers(upload))
    else:
        # The model calls a tool and LitScout checks the call. Show which function is used
        # while it runs, and keep the same line in the chat afterward.
        with st.spinner("Choosing a tool…"):
            call = agent.plan_tool_call(question)
        if call is None:
            return "What research topic would you like me to search for?"
        tool_note = f"**Tool call:** `{call['text']}`"
        if call["note"]:
            tool_note += f"\n\n*{call['note']}*"
        with st.status(f"Tool call: {call['name']}", expanded=True) as status:
            st.markdown(f"**Tool call:** `{call['text']}`")  # the note about the call follows in the reply
            if call["name"] == "find_paper":
                st.write("Looking the paper up on arXiv…")
                report = agent.run_tool_call(call)
            else:
                # A short, live view of the search in small print, rewritten in place at every
                # step: the step, the cleaned-up question, the keywords, and the counts.
                progress = SearchProgress(wanted=TOP_N)
                view = st.empty()
                view.caption(progress.markdown())

                def show(message):
                    progress.update(message)
                    view.caption(progress.markdown())

                with _watching_search(show):
                    report = agent.run_tool_call(call)
                if progress.rounds:
                    report["search_summary"] = progress.summary(len(report.get("ranking") or []))
            status.update(label=f"Tool call finished: {call['name']}", state="complete")

    if report.get("kind") == "paper_lookup":
        # One named paper: show that paper only. An overview across papers and an offer to
        # compare belong to a ranked list of suggestions, not to a single paper.
        answer = format_lookup(report, markdown=True)
        if report.get("ranking"):
            st.session_state.reports.append(report)
            agent.remember_report(report)
            st.session_state.mode = "chat"
        else:
            answer += "\n\nSend the title, link, or DOI again, or a research question."  # still in Search mode
        agent.messages.append({"role": "assistant", "content": answer})
        return f"{tool_note}\n\n{answer}"

    st.session_state.reports.append(report)
    agent.remember_report(report)

    if report.get("ranking"):
        answer = agent.answer_from_memory(question, "FOLLOW_UP")
        st.session_state.context_usage = agent.last_context
        overview = report.get("topic_overview")
        if overview and overview.get("text"):
            answer += "\n\n**Overview across these papers**\n\n" + overview["text"]
    else:
        answer = format_report(report)
        agent.messages.append({"role": "assistant", "content": answer})

    # Show the comparison prompt when the report contains enough papers.
    # Keep comparison available in this conversation; do not ask users to start a new one.
    paper_count = len(report.get("ranking", []))
    hint = comparison_hint(paper_count) if paper_count >= 2 else ""
    if hint:
        answer += "\n\n" + hint
    if agent.messages and agent.messages[-1].get("role") == "assistant":
        agent.messages[-1]["content"] = answer
    st.session_state.mode = "chat"
    # The tool-call line is for the reader of the page; it is not stored in the agent's history.
    return f"{tool_note}\n\n{answer}" if tool_note else answer


def _handle_input(question, upload):
    mode = st.session_state.mode
    normalized = question.strip().lower()

    if mode is None:
        if normalized == "chat":
            st.session_state.mode = "chat"
            return f"Chat mode is on. Ask me anything.\n\n{CHAT_SEARCH_HINT}"
        if normalized == "search":
            st.session_state.mode = "search"
            return "What research question would you like me to use to find arXiv articles?"
        return "Please type **Chat** or **Search** to choose a mode."

    if mode == "chat":
        if normalized == "search article":
            st.session_state.mode = "search"
            return "What research question would you like me to use to find arXiv articles?"
        agent = st.session_state.agent
        if is_comparison_request(question):
            return agent.compare_recommendations(question)
        agent.messages.append({"role": "user", "content": question})
        if agent.asks_to_search(question):
            # A search starts only in Search mode. The general chat has no papers to list.
            agent.messages.append({"role": "assistant", "content": SEARCH_GUIDE})
            return SEARCH_GUIDE
        if (agent.latest_report or {}).get("ranking") and not agent.is_small_talk(question):
            # After a search, a question is about the papers found: answer from their abstracts.
            answer = agent.answer_from_memory(question, "FOLLOW_UP")
            st.session_state.context_usage = agent.last_context
            return answer
        return _general_chat(question)

    # Search mode takes one research question, then _run_search switches to Chat.
    return _run_search(question, upload)


st.set_page_config(page_title="LitScout", page_icon="📚", layout="wide")
_initialize_state()

with st.sidebar:
    st.header("Research settings")
    if st.button("New conversation"):
        for key in ("agent", "transcript", "reports", "general_messages", "mode", "context_usage"):
            st.session_state.pop(key, None)
        st.rerun()
    st.checkbox(
        "Find or add research papers",
        key="research_enabled",
        help="Enable this to search arXiv or analyze papers you upload.",
    )
    upload = st.file_uploader(
        "Optional: supply papers as JSON",
        type=["json"],
        disabled=not st.session_state.research_enabled,
    )
    st.caption("Without an upload, Search mode searches arXiv. With an upload, supplied papers are analyzed instead.")

    # How full the model's context window was in the last reply.
    st.subheader("Context window")
    usage = st.session_state.context_usage
    if usage:
        share = usage["used"] / usage["limit"]
        st.progress(min(share, 1.0), text=f"{usage['used']:,} of {usage['limit']:,} tokens ({share:.0%})")
        st.caption(f"Last {usage['label']}: the model read {usage['read']:,} tokens and wrote {usage['written']:,}.")
    else:
        st.caption(f"No reply yet. The general chat can hold {CHAT_NUM_CTX:,} tokens at a time.")
    st.caption("When the window is full, the oldest messages are cut off. Start a new conversation before that happens.")

if st.session_state.mode is None:
    placeholder = "Type Chat or Search"
elif st.session_state.mode == "search":
    placeholder = "Enter your research question"
else:
    placeholder = 'Chat with LitScout, or type "Search Article"'

if hasattr(st, "html"):
    st.html(PAGE_CSS)  # only CSS, so it takes no room on the page
else:
    st.markdown(PAGE_CSS, unsafe_allow_html=True)

left, right = st.columns([3, 2])
with left:
    # The chat pane, from top to bottom: the list of papers, the messages, the input box.
    with _box("chat_pane", height=PANE_HEIGHT, border=True):
        _show_pinned_papers()
        chat_messages = _box("chat_messages", height=PANE_HEIGHT - 120)  # the part that scrolls
        with chat_messages:
            st.title("LitScout")
            st.caption("Research, read and discuss academic papers.")
            for role, content in st.session_state.transcript:
                with st.chat_message(role):
                    st.markdown(content)
            context_level, context_text = context_warning(st.session_state.context_usage)
            if context_level == "full":
                st.error(context_text + " Click **New conversation** in the sidebar.")
            elif context_level == "almost":
                st.warning(context_text + " Click **New conversation** in the sidebar.")
        # Inside a container the input box stays in the pane. Streamlit pins it to the
        # bottom of the page only when it is outside every container.
        question = st.chat_input(placeholder)

with right:
    with _box("library_pane", height=PANE_HEIGHT, border=True):
        st.header("Research library")
        reports = st.session_state.reports
        if not reports:
            st.info("Your selected papers will appear here after research.")
        for i in reversed(range(len(reports))):
            report = reports[i]
            st.subheader(f"Research {i + 1}: {report.get('original_question', '')}")
            tool_call = report.get("tool_call")
            if tool_call:
                st.caption(f"Tool call: {tool_call['text']}")
            if report.get("queries"):
                # One line until it is opened: what was searched for, with which keywords, and how much work it was.
                with st.expander("How this search ran"):
                    st.markdown(f"**Searched for:** {plain_text(report.get('clarified_question', ''))}")
                    st.markdown("**Keywords:** " + " · ".join(f"`{str(query).replace('`', '')}`" for query in report["queries"]))
                    if report.get("search_summary"):
                        st.caption(report["search_summary"])
            overview = report.get("topic_overview")
            if overview:
                with st.expander("Overview across these papers", expanded=True):
                    st.markdown(overview.get("text", ""))
                    st.markdown("**Abstract evidence**")
                    for reference, quote in overview.get("evidence", {}).items():
                        st.caption(f"{reference}: “{quote}”")
            for paper in report.get("ranking", []):
                rank = paper.get("rank", "?")
                with st.expander(f"{rank}. {paper.get('title', 'Untitled paper')}"):
                    link = paper.get("link") or paper.get("url")
                    if link:
                        st.write(link)
                    st.write("**Why read it:**", paper.get("reason", ""))
                    for key in ("task", "data", "method", "results"):
                        item = (paper.get("details") or {}).get(key, {})
                        st.write(f"**{key.title()}:**", item.get("value", "Not available"))
                        if item.get("quote"):
                            st.write("Evidence:", item["quote"])
                    st.write("**Summary:**", paper.get("summary", "Not available"))
                    st.write("**From the abstract:**", paper.get("quote", "Not available"))
                    st.write("**In plain English:**", paper.get("explanation", "Not available"))
                    st.text_area("Original paper text", paper.get("paper_text", ""), height=160, disabled=True, key=f"abstract_{i}_{rank}")
            st.download_button("Download report", report_text(report), file_name=f"research_{i + 1}.txt", key=f"download_{i}")
            for warning in report.get("warnings", []):
                st.caption(warning)

# First save and render the user's message, then rerun. The research call happens
# only on the following pass, so the question is visible before search begins.
if question:
    st.session_state.transcript.append(("user", question))
    st.session_state.pending_question = question
    st.session_state.pending_render = True
    st.rerun()

# Allow one full render pass with the user message visible before doing work.
if st.session_state.pending_render:
    st.session_state.pending_render = False
    st.rerun()

if st.session_state.pending_question is not None:
    pending_question = st.session_state.pending_question
    st.session_state.pending_question = None
    try:
        with chat_messages:  # the spinner and the tool-call box appear under the last message
            answer = _handle_input(pending_question, upload)
        st.session_state.transcript.append(("assistant", answer))
    except Exception as exc:
        error_message = f"Request failed: {exc}"
        st.session_state.transcript.append(("assistant", error_message))
    st.rerun()
