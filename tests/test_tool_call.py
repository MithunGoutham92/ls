"""Tool-call tests, with the model and the search replaced by fixed answers.

Run from the project folder with: python3 -m unittest -v tests.test_tool_call
"""

import unittest
from unittest.mock import patch

from main_chat import LitScout, TOOL_SCHEMAS


def report_for(question):
    """A small report, shaped like the one research_pipeline.run returns."""
    papers = [
        {"arxiv_id": f"0000.0000{rank}", "title": f"Paper {rank}", "link": f"https://arxiv.org/abs/0000.0000{rank}",
         "paper_text": "[S1] One.\n[S2] Two.\n[S3] Three.", "source": "search", "grade": 90, "reason": "It fits.", "rank": rank}
        for rank in (1, 2)
    ]
    return {"original_question": question, "clarified_question": question, "is_clear": True, "note": "",
            "queries": ["a query"], "citation_checks": [], "ranking": papers, "warnings": [], "topic_overview": None}


def tool_reply(*questions, name="research"):
    """What the model returns when it calls a tool once for each question."""
    calls = [{"function": {"name": name, "arguments": {"question": question}}} for question in questions]
    return {"message": {"content": "", "tool_calls": calls}}


TEXT_REPLY = {"message": {"content": "Self-driving cars use cameras and lidar."}}
SPOKEN = "umm so like, how do self-driving cars, you know, see the road when it snows?"
CLEAN = "how do self-driving cars see the road when it snows?"


class ToolCallTests(unittest.TestCase):
    def setUp(self):
        self.agent = LitScout()
        self.searched = []

        def research(question):
            self.searched.append(question)
            return report_for(question)

        self.agent.tools["research"] = research

    def chat(self, message, model_reply):
        """Send one message that is routed to a new search. Returns (reply, the fake model)."""
        with (
            patch("main_chat.ollama.chat", return_value=model_reply) as model,
            patch.object(self.agent, "classify_intent", return_value="NEW_RESEARCH"),
            patch("builtins.print"),
        ):
            return self.agent.chat(message), model

    def test_model_is_given_the_tool_and_a_reply_cap(self):
        _, model = self.chat(SPOKEN, tool_reply(CLEAN))
        model.assert_called_once()
        request = model.call_args.kwargs
        self.assertEqual(request["tools"], TOOL_SCHEMAS)
        self.assertEqual(request["messages"][-1], {"role": "user", "content": SPOKEN})
        self.assertIn("num_predict", request["options"])

    def test_model_question_is_searched_when_it_only_drops_filler_words(self):
        reply, _ = self.chat(SPOKEN, tool_reply(CLEAN))
        self.assertEqual(self.searched, [CLEAN])
        call = self.agent.last_tool_call
        self.assertEqual((call["name"], call["called_by_model"], call["note"]), ("research", True, ""))
        self.assertEqual(call["text"], f'research(question="{CLEAN}")')
        self.assertIn(f"You asked: {SPOKEN}", reply)

    def test_shortened_question_is_replaced_by_the_users_words(self):
        self.chat("how to prevent heart attack", tool_reply("prevent heart attack"))
        self.assertEqual(self.searched, ["how to prevent heart attack"])
        self.assertTrue(self.agent.last_tool_call["called_by_model"])
        self.assertIn("user's own words", self.agent.last_tool_call["note"])

    def test_question_with_added_words_is_replaced_by_the_users_words(self):
        asked = "how do AI tools turn a text description into an image?"
        self.chat(asked, tool_reply("How do AI tools like Deep Dream turn a text description into an image?"))
        self.assertEqual(self.searched, [asked])

    def test_no_tool_call_still_runs_one_search(self):
        self.chat(SPOKEN, TEXT_REPLY)
        self.assertEqual(self.searched, [CLEAN])  # LitScout removed the filler words itself
        call = self.agent.last_tool_call
        self.assertFalse(call["called_by_model"])
        self.assertIn("did not call", call["note"])

    def test_call_to_an_unknown_tool_is_not_run(self):
        self.chat(SPOKEN, tool_reply(CLEAN, name="delete_everything"))
        self.assertEqual(self.searched, [CLEAN])
        self.assertEqual(self.agent.last_tool_call["name"], "research")
        self.assertFalse(self.agent.last_tool_call["called_by_model"])

    def test_only_the_first_call_runs(self):
        self.chat(SPOKEN, tool_reply(CLEAN, "how do robots walk?"))
        self.assertEqual(self.searched, [CLEAN])

    def test_model_version_that_is_cut_short_is_replaced_by_the_cleaned_question(self):
        # Seen with llama3.2: it stopped at the apostrophe in "people's".
        asked = "so, uh, how can a bunch of phones, like, train an AI model together without, um, sharing people's private data?"
        cleaned = "how can a bunch of phones train an AI model together without sharing people's private data?"
        reply, _ = self.chat(asked, tool_reply("how can a bunch of phones train an AI model together without sharing people"))
        self.assertEqual(self.searched, [cleaned])
        call = self.agent.last_tool_call
        self.assertEqual(call["text"], f'research(question="{cleaned}")')
        self.assertIn("removed the filler words itself", call["note"])
        self.assertIn(f"You asked: {asked}", reply)  # the report still shows what the user typed

    def test_model_is_asked_again_when_its_tool_call_cut_the_question_short(self):
        asked = "so, uh, how can a bunch of phones, like, train an AI model together without, um, sharing people's private data?"
        cleaned = "How can a bunch of phones train an AI model together without sharing people's private data?"
        replies = [tool_reply("how can a bunch of phones train an AI model together without sharing people"),
                   {"message": {"content": cleaned}}]
        with (
            patch("main_chat.ollama.chat", side_effect=replies) as model,
            patch.object(self.agent, "classify_intent", return_value="NEW_RESEARCH"),
            patch("builtins.print"),
        ):
            self.agent.chat(asked)
        self.assertEqual(model.call_count, 2)
        self.assertNotIn("tools", model.call_args_list[1].kwargs)  # the second request is a plain one
        self.assertEqual(model.call_args_list[1].kwargs["messages"][-1], {"role": "user", "content": asked})
        self.assertEqual(self.searched, [cleaned])  # the model's own cleaned question
        self.assertIn("second request", self.agent.last_tool_call["note"])
        self.assertTrue(self.agent.last_tool_call["called_by_model"])

    def test_model_is_not_asked_again_when_there_is_nothing_to_clean(self):
        _, model = self.chat("how to prevent heart attack", tool_reply("prevent heart attack"))
        self.assertEqual(model.call_count, 1)
        self.assertEqual(self.searched, ["how to prevent heart attack"])

    def test_ollama_failure_still_searches_the_cleaned_question(self):
        with (
            patch("main_chat.ollama.chat", side_effect=ConnectionError("Ollama is not running")),
            patch.object(self.agent, "classify_intent", return_value="NEW_RESEARCH"),
            patch("builtins.print"),
        ):
            self.agent.chat(SPOKEN)
        self.assertEqual(self.searched, [CLEAN])

    def test_more_papers_searches_the_last_topic_again(self):
        topic = "How do quantum computers deal with errors?"
        self.agent.last_research_question = topic
        reply, model = self.chat("Great, find me five more papers.", tool_reply(topic))
        self.assertEqual(model.call_args.kwargs["messages"][-1]["content"], topic)
        self.assertEqual(self.searched, [topic])
        self.assertTrue(self.agent.last_tool_call["reused_topic"])
        self.assertIn(f"You asked: {topic}", reply)

    def test_message_with_no_topic_asks_for_one(self):
        reply, model = self.chat("Great, find me five more papers.", tool_reply("five more papers"))
        self.assertEqual(reply, "What research topic would you like me to search for?")
        model.assert_not_called()
        self.assertEqual(self.searched, [])

    def test_report_and_history_record_the_call(self):
        self.chat(SPOKEN, tool_reply(CLEAN))
        report = self.agent.latest_report
        self.assertEqual(report["search_question"], CLEAN)
        self.assertEqual(report["original_question"], SPOKEN)
        self.assertEqual(report["tool_call"]["text"], f'research(question="{CLEAN}")')
        self.assertEqual(self.agent.last_research_question, CLEAN)
        self.assertEqual([message["role"] for message in self.agent.messages[1:]], ["user", "assistant", "tool", "assistant"])
        self.assertEqual(self.agent.messages[2]["tool_calls"][0]["function"], {"name": "research", "arguments": {"question": CLEAN}})
        self.assertEqual(self.agent.messages[3]["tool_name"], "research")
        # The tool call and its result are records only: later answers do not read them.
        self.assertEqual([message["role"] for message in self.agent._history()], ["user", "assistant"])

    def test_faithful_copy_check(self):
        same = self.agent._is_faithful_copy
        self.assertTrue(same(CLEAN, SPOKEN))
        self.assertTrue(same("AI can actually help doctors find cancer", "okay so, uh, can AI actually, like, help doctors find cancer?"))
        self.assertFalse(same("self-driving cars", SPOKEN))
        self.assertFalse(same("how can phones train a model without sharing people", "how can phones train a model without sharing people's private data?"))
        self.assertFalse(same("", SPOKEN))
        self.assertFalse(same(None, SPOKEN))


PAPER = {"arxiv_id": "1706.03762", "title": "Attention Is All You Need", "abstract": "One. Two. Three.",
         "link": "https://arxiv.org/abs/1706.03762", "paper_text": "[S1] One.\n[S2] Two.\n[S3] Three."}
OTHER = {"arxiv_id": "2102.00001", "title": "Not All Attention Is All You Need", "abstract": "A. B. C.",
         "link": "https://arxiv.org/abs/2102.00001", "paper_text": "[S1] A.\n[S2] B.\n[S3] C."}


class FindPaperTests(unittest.TestCase):
    """A message that names one paper is looked up, not searched as a topic."""

    def setUp(self):
        self.agent = LitScout()
        self.searched = []

        def research(question):
            self.searched.append(question)
            return report_for(question)

        self.agent.tools["research"] = research

    def chat(self, message, model_reply, *, by_id=None, by_title=()):
        """Send one message with arXiv and the model replaced. Returns (reply, title lookups, ID lookups)."""
        with (
            patch("main_chat.ollama.chat", return_value=model_reply),
            patch("main_chat.fetch_paper", return_value=by_id) as fetch,
            patch("main_chat.search_by_title", return_value=list(by_title)) as titles,
            patch("main_chat.extract", return_value={"task": {"value": "A task", "quote": "One."}}),
            patch("main_chat.summarize", return_value="- A point. [S1]"),
            patch("main_chat.explain", return_value={"explanation": "A plain explanation.", "quote": "One."}),
            patch.object(self.agent, "classify_intent", return_value="NEW_RESEARCH"),
            patch("builtins.print"),
        ):
            return self.agent.chat(message), titles, fetch

    def assert_one_paper_reply(self, reply):
        self.assertIn("Found on arXiv: Attention Is All You Need", reply)
        self.assertIn("https://arxiv.org/abs/1706.03762", reply)
        self.assertNotIn("OVERVIEW", reply.upper())
        self.assertNotIn("compare", reply.lower())
        self.assertEqual(self.searched, [])

    def test_doi_is_looked_up_even_when_the_model_calls_research(self):
        reply, _, fetch = self.chat("10.48550/arXiv.1706.03762", tool_reply("10.48550/arXiv.1706.03762"), by_id=PAPER)
        fetch.assert_called_once_with("1706.03762")
        self.assert_one_paper_reply(reply)
        call = self.agent.last_tool_call
        self.assertEqual(call["text"], 'find_paper(reference="10.48550/arXiv.1706.03762")')
        self.assertFalse(call["called_by_model"])
        self.assertIn("names one paper", call["note"])

    def test_link_inside_a_sentence_is_looked_up(self):
        find = {"message": {"content": "", "tool_calls": [{"function": {"name": "find_paper", "arguments": {"reference": "https://arxiv.org/abs/1706.03762"}}}]}}
        reply, _, fetch = self.chat("can you look up https://arxiv.org/abs/1706.03762v5?", find, by_id=PAPER)
        fetch.assert_called_once_with("1706.03762")
        self.assert_one_paper_reply(reply)
        self.assertTrue(self.agent.last_tool_call["called_by_model"])

    def test_bare_title_is_looked_up_when_arxiv_has_exactly_that_title(self):
        reply, titles, _ = self.chat("attention is all you need", tool_reply("attention is all you need"), by_title=[OTHER, PAPER])
        titles.assert_called()
        self.assert_one_paper_reply(reply)
        report = self.agent.latest_report
        self.assertEqual((report["kind"], len(report["ranking"]), report["topic_overview"]), ("paper_lookup", 1, None))
        self.assertEqual(report["original_question"], "attention is all you need")
        self.assertEqual(self.agent.last_research_question, "Attention Is All You Need")

    def test_title_like_text_with_no_exact_title_is_searched_as_a_topic(self):
        text = "wildfire spread prediction with machine learning"
        reply, titles, _ = self.chat(text, tool_reply(text), by_title=[OTHER])
        titles.assert_called_once()
        self.assertEqual(self.searched, [text])
        self.assertIn("Would you like to compare recommended papers?", reply)

    def test_question_is_never_checked_as_a_title(self):
        _, titles, fetch = self.chat(SPOKEN, tool_reply(CLEAN))
        titles.assert_not_called()
        fetch.assert_not_called()
        self.assertEqual(self.searched, [CLEAN])

    def test_named_title_that_is_not_on_arxiv_lists_the_closest_and_keeps_earlier_papers(self):
        earlier = report_for("an earlier question")
        self.agent.remember_report(earlier)
        reply, _, _ = self.chat('paper titled "Attention is all you need for vision"', tool_reply("x"), by_title=[OTHER])
        self.assertIn("No arXiv paper has exactly this title.", reply)
        self.assertIn("- Not All Attention Is All You Need (https://arxiv.org/abs/2102.00001)", reply)
        self.assertIs(self.agent.latest_report, earlier)
        self.assertEqual(self.searched, [])

    def test_doi_of_another_publisher_is_not_searched(self):
        reply, titles, fetch = self.chat("doi:10.1109/5.771073", tool_reply("doi:10.1109/5.771073"))
        self.assertIn("This is not an arXiv DOI", reply)
        fetch.assert_not_called()
        titles.assert_not_called()

    def test_message_that_names_a_paper_skips_the_intent_step(self):
        with (
            patch("main_chat.ollama.chat", return_value=tool_reply("x")),
            patch("main_chat.fetch_paper", return_value=None),
            patch.object(self.agent, "classify_intent", side_effect=AssertionError("asked for the intent")),
            patch("builtins.print"),
        ):
            reply = self.agent.chat("arXiv:2101.99999")
        self.assertIn("No paper exists on arXiv with this DOI, link, or ID.", reply)

    def test_what_counts_as_naming_one_paper(self):
        named = self.agent._named_paper
        self.assertEqual(named("find the paper Attention is All You Need"), "Attention is All You Need")
        self.assertEqual(named('paper titled "Adam: A Method for Stochastic Optimization"'), "Adam: A Method for Stochastic Optimization")
        self.assertEqual(named("see arXiv:2010.09076, please"), "arXiv:2010.09076")
        self.assertIsNone(named("Attention is All You Need"))  # a bare title is checked against arXiv instead
        self.assertIsNone(named("find the paper about radar in snow"))
        self.assertIsNone(named('what does "attention sink" mean in language models?'))
        self.assertIsNone(named("explain paper 2 in plain words"))

    def test_web_layout_of_a_lookup(self):
        from main_chat import format_lookup
        self.chat("10.48550/arXiv.1706.03762", tool_reply("x"), by_id=PAPER)
        text = format_lookup(self.agent.latest_report, markdown=True)
        self.assertTrue(text.startswith("**Found on arXiv:** Attention Is All You Need\n\nhttps://arxiv.org/abs/1706.03762"))
        self.assertIn("**In plain English:** A plain explanation.", text)
        self.assertNotIn("Overview", text)


class WebChatRoutingTests(unittest.TestCase):
    """The two checks the web page uses to decide who answers a chat message."""

    def setUp(self):
        self.agent = LitScout()

    def test_small_talk(self):
        for message in ("thanks!", "hi", "ok", "who are you?", "what can you do?"):
            self.assertTrue(self.agent.is_small_talk(message), message)
        for message in ("explain paper 2 in plain words", "can you explain the first paper?", "which of these uses radar?"):
            self.assertFalse(self.agent.is_small_talk(message), message)

    def test_asking_for_a_search(self):
        for message in ("find me papers about coral reef bleaching", "can you find more papers on this?",
                        "show me articles about robots", "10.48550/arXiv.1706.03762", "look at https://arxiv.org/abs/1706.03762"):
            self.assertTrue(self.agent.asks_to_search(message), message)
        for message in ("give me a summary of the second paper", "show me the papers again", "find the paper that uses radar",
                        "which paper should I read first?", 'what does "attention sink" mean?', "thanks!"):
            self.assertFalse(self.agent.asks_to_search(message), message)


if __name__ == "__main__":
    unittest.main()
