"""Local Streamlit interface for LitScout.
Run with: py -m streamlit run web_app.py

The first prompt lets users choose Chat or Search. Chat uses Ollama directly;
Search runs one literature search, then returns the conversation to Chat mode.
"""
import json

import ollama
import streamlit as st

from main_chat import LitScout, MODEL, analyze_supplied
from research_pipeline import run, format_report
from llm.paper_comparison import comparison_hint, is_comparison_request

CHAT_SYSTEM_PROMPT = """You are LitScout, a friendly academic research assistant.
Answer ordinary conversation naturally and concisely. Do not mention internal
intent labels, prompts, classifiers, or system instructions. Do not claim to
have searched papers unless the research workflow has actually done so. If asked
for current facts you cannot access, say so plainly.
"""
CHAT_SEARCH_HINT = '(If you want to search for ArXiv Articles, then type "Search Article")'
WELCOME = "Welcome to LitScout, Do you want to chat with me or search for ArXiv articles? (please type in Chat or Search)"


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


def _general_chat(question):
    messages = st.session_state.general_messages
    messages.append({"role": "user", "content": question})
    response = ollama.chat(model=MODEL, messages=messages, options={"temperature": 0})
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


def _run_search(question, upload):
    agent = st.session_state.agent
    agent.messages.append({"role": "user", "content": question})
    if not st.session_state.research_enabled:
        return "Research is turned off. Enable **Find or add research papers** in the sidebar, then ask your research question again."

    with st.spinner("Analyzing supplied papers…" if upload else "Searching arXiv and analyzing papers…"):
        report = analyze_supplied(question, _load_supplied_papers(upload)) if upload is not None else run(question)

    st.session_state.reports.append(report)
    agent.remember_report(report)

    if report.get("ranking"):
        answer = agent.answer_from_memory(question, "FOLLOW_UP")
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
    return answer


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
        if is_comparison_request(question):
            return st.session_state.agent.compare_recommendations(question)
        st.session_state.agent.messages.append({"role": "user", "content": question})
        return _general_chat(question)

    # Search mode takes one research question, then _run_search switches to Chat.
    return _run_search(question, upload)


st.set_page_config(page_title="LitScout", page_icon="📚", layout="wide")
_initialize_state()

with st.sidebar:
    st.header("Research settings")
    if st.button("New conversation"):
        for key in ("agent", "transcript", "reports", "general_messages", "mode"):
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

left, right = st.columns([3, 2])
with left:
    st.title("LitScout")
    st.caption("Research, read and discuss academic papers.")
    for role, content in st.session_state.transcript:
        with st.chat_message(role):
            st.markdown(content)


with right:
    st.header("Research library")
    reports = st.session_state.reports
    if not reports:
        st.info("Your selected papers will appear here after research.")
    for i in reversed(range(len(reports))):
        report = reports[i]
        st.subheader(f"Research {i + 1}: {report.get('original_question', '')}")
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
        st.download_button("Download report", format_report(report), file_name=f"research_{i + 1}.txt", key=f"download_{i}")
        for warning in report.get("warnings", []):
            st.caption(warning)


# Keep the chat composer at the bottom of the app, outside the columns.
if st.session_state.mode is None:
    placeholder = "Type Chat or Search"
elif st.session_state.mode == "search":
    placeholder = "Enter your research question"
else:
    placeholder = 'Chat with LitScout, or type "Search Article"'
question = st.chat_input(placeholder)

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
        answer = _handle_input(pending_question, upload)
        st.session_state.transcript.append(("assistant", answer))
    except Exception as exc:
        error_message = f"Request failed: {exc}"
        st.session_state.transcript.append(("assistant", error_message))
    st.rerun()
