"""Tests of the web page (web_app.py), run without a browser by Streamlit's own test tool.

The model, the search, and arXiv are replaced by fixed answers, so no test needs Ollama or the internet.
Run from the project folder with: python3 -m unittest -v tests.test_web_app
"""

import os
import unittest
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

import research_pipeline

# The project folder, one level above this tests folder. web_app.py is there.
PROJECT_FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAPERS_LABEL = "Papers you can ask about"
ATTENTION = {"arxiv_id": "1706.03762", "title": "Attention Is All You Need", "abstract": "One. Two. Three.",
             "link": "https://arxiv.org/abs/1706.03762", "paper_text": "[S1] One.\n[S2] Two.\n[S3] Three."}


def fake_chat(**request):
    """What the fake model returns: a tool call when it is given tools, a marked reply otherwise."""
    if request.get("tools"):
        call = {"function": {"name": "research", "arguments": {"question": request["messages"][-1]["content"]}}}
        return {"message": {"content": "", "tool_calls": [call]}}
    kind = "ANSWER FROM THE PAPERS" if "supplied abstracts" in request["messages"][0]["content"] else "GENERAL CHAT"
    return {"message": {"role": "assistant", "content": f"[{kind}] a reply."}, "prompt_eval_count": 500, "eval_count": 50}


def fake_run(question, user_entries=None):
    """A search that finds two papers. The first title has characters that mean something in Markdown.
    The second paper's link is not a web address. It reports its steps the way the real search does."""
    for message in ("Step 1/8: clarifying the question (waiting for Ollama)...", f"Clarification finished: {question}",
                    "Search queries ready: a query", "Step 4/8: searching arXiv...", "Search round 1/5", "Search queries: ['a query']",
                    "Found 2 candidate papers.", "Screening 1/2: Paper [1] with *stars*", "Included 0000.00001. Total: 1",
                    "Screening 2/2: Second paper", "Included 0000.00002. Total: 2", "Search completed. Found 2 relevant papers."):
        research_pipeline.progress(message)
    papers = [
        {"arxiv_id": "0000.00001", "title": "Paper [1] with *stars*", "link": "https://arxiv.org/abs/0000.00001",
         "paper_text": "[S1] One.\n[S2] Two.", "source": "search", "grade": 90, "reason": "It fits.", "rank": 1},
        {"arxiv_id": "0000.00002", "title": "Second paper", "link": "javascript:alert(1)",
         "paper_text": "[S1] One.\n[S2] Two.", "source": "search", "grade": 80, "reason": "It fits.", "rank": 2},
    ]
    return {"original_question": question, "clarified_question": question, "is_clear": True, "note": "", "queries": ["a query"],
            "citation_checks": [], "ranking": papers, "warnings": [],
            "topic_overview": {"text": "A claim. [#1 S1]", "claims": [], "evidence": {"#1 S1": "One."}}}


class WebPageTests(unittest.TestCase):
    def setUp(self):
        fakes = [
            patch("ollama.chat", side_effect=fake_chat),
            patch("ollama.generate", return_value={"response": "{}"}),
            patch("research_pipeline.run", side_effect=fake_run),
            patch("research_pipeline.progress"),  # keeps the search's progress lines out of the test output
            patch("research_pipeline.extract", return_value={"task": {"value": "A task", "quote": "One."}}),
            patch("research_pipeline.summarize", return_value="- A point. [S1]"),
            patch("research_pipeline.explain", return_value={"explanation": "A plain explanation.", "quote": "One."}),
            patch("llm.arxiv_api.fetch_paper", side_effect=lambda arxiv_id: dict(ATTENTION) if arxiv_id == "1706.03762" else None),
            patch("llm.arxiv_api.search_by_title", side_effect=lambda title, max_results=5: [dict(ATTENTION)] if "attention" in title.lower() else []),
        ]
        for fake in fakes:
            fake.start()
            self.addCleanup(fake.stop)
        self.page = AppTest.from_file(os.path.join(PROJECT_FOLDER, "web_app.py"), default_timeout=60)
        self.page.run()

    def say(self, text):
        """Type one message into the chat. Returns LitScout's reply."""
        self.page.chat_input[0].set_value(text).run()
        self.assertFalse(self.page.exception, [error.value for error in self.page.exception])
        return self.page.session_state["transcript"][-1][1]

    def paper_lists(self):
        """The lists of papers at the top of the chat pane: there is one, or none."""
        return [box for box in self.page.expander if box.label.startswith(PAPERS_LABEL)]

    def test_start_page(self):
        self.assertFalse(self.page.exception)
        self.assertEqual([title.value for title in self.page.title], ["LitScout"])
        self.assertEqual(self.page.chat_input[0].placeholder, "Type Chat or Search")
        self.assertIn("Welcome to LitScout", self.page.session_state["transcript"][0][1])
        self.assertEqual(self.page.info[0].value, "Your selected papers will appear here after research.")
        self.assertEqual(self.paper_lists(), [])

    def test_search_lists_the_papers_at_the_top_of_the_chat(self):
        self.say("Search")
        reply = self.say("how do robots walk?")
        self.assertIn('`research(question="how do robots walk?")`', reply)
        lists = self.paper_lists()
        self.assertEqual([box.label for box in lists], [f"{PAPERS_LABEL} (2)"])
        # The title is shown as written, and only a web address becomes a link.
        self.assertEqual(lists[0].markdown[0].value,
                         "1. [Paper \\[1\\] with \\*stars\\*](https://arxiv.org/abs/0000.00001)\n2. Second paper")
        self.assertEqual(self.page.chat_input[0].placeholder, 'Chat with LitScout, or type "Search Article"')

    def test_search_keeps_a_record_of_how_it_ran(self):
        quiet_progress = research_pipeline.progress
        self.say("Search")
        self.say("how do robots walk?")
        report = self.page.session_state["reports"][0]
        self.assertEqual(report["search_summary"], "Search rounds: 1 · papers screened: 2 · papers ranked: 2")
        record = [box for box in self.page.expander if box.label == "How this search ran"]
        self.assertEqual(len(record), 1)
        self.assertEqual([text.value for text in record[0].markdown], ["**Searched for:** how do robots walk?", "**Keywords:** `a query`"])
        self.assertEqual(record[0].caption[0].value, report["search_summary"])
        # The page watched the search's progress messages, and then put the search's own function back.
        self.assertEqual(quiet_progress.call_count, 12)
        self.assertIs(research_pipeline.progress, quiet_progress)

    def test_question_about_a_listed_paper_is_answered_from_the_papers(self):
        self.say("Search")
        self.say("how do robots walk?")
        reply = self.say("explain paper 2 in plain words")
        self.assertTrue(reply.startswith("Essay 2: Second paper"), reply)
        self.assertIn("ANSWER FROM THE PAPERS", reply)
        self.assertEqual(len(self.paper_lists()), 1)  # the list is still there

    def test_lookup_lists_the_one_paper(self):
        self.say("Search")
        reply = self.say("Attention Is All You Need")
        self.assertIn("**Found on arXiv:** Attention Is All You Need", reply)
        lists = self.paper_lists()
        self.assertEqual([box.label for box in lists], [f"{PAPERS_LABEL} (1)"])
        self.assertEqual(lists[0].markdown[0].value, "1. [Attention Is All You Need](https://arxiv.org/abs/1706.03762)")
        self.assertEqual([box for box in self.page.expander if box.label == "How this search ran"], [])  # a lookup is not a search

    def test_list_shows_the_latest_search_only(self):
        self.say("Search")
        self.say("how do robots walk?")
        self.say("Search Article")
        self.say("Attention Is All You Need")
        self.assertEqual([box.label for box in self.paper_lists()], [f"{PAPERS_LABEL} (1)"])
        self.assertEqual(len(self.page.session_state["reports"]), 2)  # the library keeps both

    def test_new_conversation_removes_the_list(self):
        self.say("Search")
        self.say("how do robots walk?")
        self.page.sidebar.button[0].click().run()
        self.assertEqual(self.paper_lists(), [])
        self.assertEqual(self.page.session_state["reports"], [])


class OlderStreamlitTests(unittest.TestCase):
    def test_page_still_works_when_containers_take_no_options(self):
        real_container = st.container

        def container_without_options(*args, **options):
            if options:
                raise TypeError("container() got an unexpected keyword argument")
            return real_container(*args)

        with patch("streamlit.container", side_effect=container_without_options), patch("ollama.chat", side_effect=fake_chat):
            page = AppTest.from_file(os.path.join(PROJECT_FOLDER, "web_app.py"), default_timeout=60)
            page.run()
            self.assertFalse(page.exception, [error.value for error in page.exception])
            page.chat_input[0].set_value("Chat").run()
            self.assertFalse(page.exception, [error.value for error in page.exception])
            self.assertIn("Chat mode is on.", page.session_state["transcript"][-1][1])


if __name__ == "__main__":
    unittest.main()
