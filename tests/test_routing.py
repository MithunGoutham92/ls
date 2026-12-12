"""Tests for how the terminal conversation routes one message (LitScout.classify_intent).

No test needs Ollama or arXiv: the model's answers are fixed in each test.
Run from the project folder with: python3 -m unittest -v tests.test_routing
"""

import json
import os
import unittest
from unittest.mock import patch

from main_chat import ABOUT_LITSCOUT_PROMPT, SAME_TOPIC_PROMPT, SUBJECT_PROMPT, LitScout

# The project folder, one level above this tests folder. test2.json and TEST3.json are there.
PROJECT_FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPOKEN = "umm so like, how do self-driving cars, you know, see the road when it snows?"
TOPIC = "how do quantum computers deal with errors?"


def says(*answers):
    """What the fake model returns, one answer for each call, in order."""
    return [{"message": {"content": answer}} for answer in answers]


def report():
    """A small report on quantum error correction, shaped like the one research_pipeline.run returns."""
    papers = [
        {"rank": 1, "title": "Continuous-time quantum error correction", "link": "https://arxiv.org/abs/0000.00001",
         "paper_text": "[S1] We correct errors on qubits with continuous measurement.\n[S2] Noise is suppressed by a stabilizer code."},
        {"rank": 2, "title": "Detecting crosstalk errors in quantum information processors", "link": "https://arxiv.org/abs/0000.00002",
         "paper_text": "[S1] Crosstalk between qubits causes errors.\n[S2] We give a protocol that detects it on real hardware."},
    ]
    return {"original_question": TOPIC, "clarified_question": TOPIC, "search_question": TOPIC, "is_clear": True,
            "ranking": papers, "warnings": [], "topic_overview": None}


def sample_questions():
    """The questions of test2.json and TEST3.json, when the files are there."""
    questions = []
    for name in ("test2.json", "TEST3.json"):
        path = os.path.join(PROJECT_FOLDER, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as file:
                questions += [case["question"] for case in json.load(file)]
    return list(dict.fromkeys(questions))


class RoutingTestCase(unittest.TestCase):
    def route(self, agent, message, answers=()):
        """Route one message. Returns (label, the fake model). The model gives the answers in order."""
        with patch("main_chat.ollama.chat", side_effect=says(*answers)) as model:
            label = agent.classify_intent(message)
        self.assertEqual(model.call_count, len(answers), f"model calls for {message!r}")
        return label, model

    def assert_routes(self, agent, label, messages):
        """Each message gets this label from a pattern alone: the model is not asked."""
        for message in messages:
            self.assertEqual(self.route(agent, message)[0], label, message)

    @staticmethod
    def prompts(model):
        """The system prompt of each call the fake model received."""
        return [call.kwargs["messages"][0]["content"] for call in model.call_args_list]


class BeforeTheFirstSearchTests(RoutingTestCase):
    """Nothing has been searched yet, so there is nothing to follow up on."""

    def setUp(self):
        self.agent = LitScout()

    def test_spoken_question_starts_a_search_without_the_model(self):
        self.assert_routes(self.agent, "NEW_RESEARCH", [SPOKEN])

    def test_every_sample_question_starts_a_search_without_the_model(self):
        questions = sample_questions()
        if not questions:
            self.skipTest("test2.json and TEST3.json are not in the project folder")
        self.assert_routes(self.agent, "NEW_RESEARCH", questions)

    def test_topics_statements_and_requests_start_a_search(self):
        self.assert_routes(self.agent, "NEW_RESEARCH", [
            "quantum error correction", "how to prevent heart attack", "tell me more about least action",
            "I'm writing a thesis on coral reef bleaching", "my professor asked me to study data chunking",
            "explain how diffusion models generate images", "find me papers about quantum error correction",
            "hi, can you find papers on graph neural networks for drug discovery?", "find me some papers",
        ])

    def test_small_talk_is_general_chat(self):
        self.assert_routes(self.agent, "GENERAL_CHAT", [
            "hi", "hello!", "hey there", "thanks", "cool, thanks", "good afternoon", "ok great",
            "who are you?", "what can you do?", "who made you?", "what is your name?", "how are you doing today?", "are you a bot?",
        ])

    def test_message_that_names_no_subject_is_general_chat(self):
        self.assert_routes(self.agent, "GENERAL_CHAT", ["how does this work?", "help", "what is this?", "how do I use this?", "can you help me?"])

    def test_words_about_the_users_task_or_about_papers_name_no_subject(self):
        self.assert_routes(self.agent, "GENERAL_CHAT", ["can you help me with my literature review?",
                                                        "do you actually read the whole paper or just the abstract"])
        self.assert_routes(self.agent, "NEW_RESEARCH", ["I need a literature review on peer review bias", "my thesis is on abstract algebra"])

    def test_stretched_and_apostrophe_less_spellings(self):
        self.assert_routes(self.agent, "GENERAL_CHAT", ["heyyy whats up", "hiii", "thankssss", "im new here"])
        self.assert_routes(self.agent, "NEW_RESEARCH", ["sooo how do vaccines work"])

    def test_question_about_litscout_is_general_chat_when_the_model_says_tool(self):
        label, model = self.route(self.agent, "how long does a search usually take?", ["TOOL"])
        self.assertEqual(label, "GENERAL_CHAT")
        self.assertEqual(self.prompts(model), [ABOUT_LITSCOUT_PROMPT])

    def test_research_question_with_the_word_you_is_searched_when_the_model_says_topic(self):
        label, model = self.route(self.agent, "how do you train a neural network with little data?", ["TOPIC"])
        self.assertEqual(label, "NEW_RESEARCH")
        self.assertEqual(self.prompts(model), [ABOUT_LITSCOUT_PROMPT])

    def test_the_filler_you_know_does_not_make_a_message_about_litscout(self):
        self.assert_routes(self.agent, "NEW_RESEARCH", ["so, how do apps like netflix, you know, decide what to recommend?"])

    def test_search_still_starts_when_ollama_cannot_be_reached(self):
        with patch("main_chat.ollama.chat", side_effect=ConnectionError("Ollama is not running")):
            self.assertEqual(self.agent.classify_intent("how do you train a neural network with little data?"), "NEW_RESEARCH")

    def test_dont_search_is_general_chat(self):
        self.assert_routes(self.agent, "GENERAL_CHAT", ["don't search yet, I only have a question about deadlines"])

    def test_rank_with_no_papers_is_a_follow_up(self):
        self.assert_routes(self.agent, "FOLLOW_UP", ["explain paper 2"])

    def test_report_with_no_papers_counts_as_nothing_searched(self):
        self.agent.remember_report(dict(report(), ranking=[]))
        self.assert_routes(self.agent, "NEW_RESEARCH", ["how does CRISPR gene editing work?"])


class AfterASearchTests(RoutingTestCase):
    """Two papers on quantum error correction are on screen."""

    def setUp(self):
        self.agent = LitScout()
        self.agent.remember_report(report())

    def test_asking_for_a_search_in_so_many_words(self):
        self.assert_routes(self.agent, "NEW_RESEARCH", [
            "Great, find me five more papers.", "Thanks! Now find me papers about wildfire spread prediction.",
            "I want to change my research topic to robotics", "let's switch topics: how do recommendation systems handle cold start?",
            "search for papers on graph neural networks", "can you find more papers on this?", "find me the latest papers on diffusion models",
            "these are great. can you find similar papers about photonic quantum computers?",
        ])

    def test_asking_for_more_or_other_papers(self):
        self.assert_routes(self.agent, "NEW_RESEARCH", [
            "any other papers?", "are there more studies like these?", "show me different ones, these are too technical",
            "do you have anything newer?",
        ])

    def test_starting_with_search_or_naming_papers_on_a_topic(self):
        self.assert_routes(self.agent, "NEW_RESEARCH", [
            "search for quantum annealing", "ok, now look up graph neural networks", "can you search for protein folding?",
            "show me some papers on topological qubits", "I also need literature on federated learning",
        ])

    def test_paper_named_by_rank_is_a_follow_up(self):
        self.assert_routes(self.agent, "FOLLOW_UP", [
            "explain paper 2 in plain words", "give me a summary of the second paper", "give me the link to paper 2",
            "show me paper 1", "what does the last paper conclude?", "summarize papers 1 and 2", "why is number 1 at the top?",
            "can you look up whether the dataset in number 2 is free to download",
        ])

    def test_words_that_point_at_the_papers_are_a_follow_up(self):
        self.assert_routes(self.agent, "FOLLOW_UP", [
            "show me the papers again", "recommend which paper I should read first", "which of these papers is the most recent?",
            "could you give me a one-sentence summary of each paper?", "are any of them from the last five years?",
            "tell me more about the first one", "list the papers by year", "where can I find the papers you listed?",
            "what do the authors conclude?", "how is the first one different from the other papers?", "is that approach used in practice?",
        ])

    def test_dont_search_is_a_follow_up(self):
        self.assert_routes(self.agent, "FOLLOW_UP", ["don't search, just tell me which paper is best for a beginner",
                                                    "without searching again, what is a stabilizer code?"])

    def test_small_talk_is_general_chat(self):
        self.assert_routes(self.agent, "GENERAL_CHAT", ["thanks!", "ok", "ok great", "cool, thanks", "that makes sense", "who are you?", "what can you do?"])

    def test_same_topic_is_a_follow_up_after_one_model_call(self):
        label, model = self.route(self.agent, "why is that important?", ["SAME"])
        self.assertEqual(label, "FOLLOW_UP")
        self.assertEqual(self.prompts(model), [SAME_TOPIC_PROMPT])
        asked = model.call_args.kwargs["messages"][1]["content"]
        self.assertIn(f"Current topic: {TOPIC}", asked)
        self.assertIn("1. Continuous-time quantum error correction", asked)
        self.assertIn("Message: why is that important?", asked)

    def test_reaction_is_general_chat(self):
        self.assertEqual(self.route(self.agent, "lol nice", ["CHAT"])[0], "GENERAL_CHAT")

    def test_new_subject_starts_a_search(self):
        label, model = self.route(self.agent, "how does CRISPR gene editing work?", ["NEW", "CRISPR gene editing"])
        self.assertEqual(label, "NEW_RESEARCH")
        self.assertEqual(self.prompts(model), [SAME_TOPIC_PROMPT, SUBJECT_PROMPT])

    def test_no_search_when_the_model_cannot_name_a_subject(self):
        self.assertEqual(self.route(self.agent, "what are the main limitations?", ["NEW", "NONE"])[0], "FOLLOW_UP")

    def test_no_search_when_the_papers_already_use_the_subject_words(self):
        self.assertEqual(self.route(self.agent, "what is quantum error correction?", ["NEW", "quantum error correction"])[0], "FOLLOW_UP")
        self.assertEqual(self.route(self.agent, "what's a qubit?", ["NEW", "qubit"])[0], "FOLLOW_UP")

    def test_question_about_litscout_does_not_start_a_search(self):
        label, model = self.route(self.agent, "can you search stuff outside of arxiv too?", ["NEW", "TOOL"])
        self.assertEqual(label, "GENERAL_CHAT")
        self.assertEqual(self.prompts(model), [SAME_TOPIC_PROMPT, ABOUT_LITSCOUT_PROMPT])

    def test_new_subject_with_the_word_you_is_checked_three_times(self):
        label, model = self.route(self.agent, "can you explain how vaccines work?", ["NEW", "TOPIC", "vaccines"])
        self.assertEqual(label, "NEW_RESEARCH")
        self.assertEqual(self.prompts(model), [SAME_TOPIC_PROMPT, ABOUT_LITSCOUT_PROMPT, SUBJECT_PROMPT])

    def test_this_does_not_point_at_litscout_after_a_search(self):
        # "this" means the papers' subject here, so the model is not asked whether the message is about LitScout.
        self.assertEqual(self.route(self.agent, "how long until this is usable?", ["NEW", "NONE"])[0], "FOLLOW_UP")

    def test_model_reads_the_message_without_filler_words(self):
        message = "uh, so, like, can, um, AI models, you know, actually prove math theorems?"
        label, model = self.route(self.agent, message, ["NEW", "AI models prove math theorems"])
        self.assertEqual(label, "NEW_RESEARCH")
        for call in model.call_args_list:
            self.assertIn("can AI models actually prove math theorems?", call.kwargs["messages"][1]["content"])
            self.assertNotIn("um,", call.kwargs["messages"][1]["content"])

    def test_unclear_model_answer_is_a_follow_up(self):
        self.assertEqual(self.route(self.agent, "why is that important?", ["I am not sure."])[0], "FOLLOW_UP")

    def test_follow_up_when_ollama_cannot_be_reached(self):
        with patch("main_chat.ollama.chat", side_effect=ConnectionError("Ollama is not running")):
            self.assertEqual(self.agent.classify_intent("how does CRISPR gene editing work?"), "FOLLOW_UP")

    def test_routing_does_not_change_the_conversation(self):
        before = list(self.agent.messages)
        self.route(self.agent, "how does CRISPR gene editing work?", ["NEW", "CRISPR gene editing"])
        self.assertEqual(self.agent.messages, before)


class HelperTests(unittest.TestCase):
    def setUp(self):
        self.agent = LitScout()
        self.agent.remember_report(report())

    def test_without_fillers(self):
        for spoken, cleaned in (
            (SPOKEN, "how do self-driving cars see the road when it snows?"),
            ("so, uh, how can a bunch of phones, like, train an AI model together without, um, sharing people's private data?",
             "how can a bunch of phones train an AI model together without sharing people's private data?"),
            ("hmm, so how do quantum computers, like, deal with errors? i heard they're, uh, super fragile or whatever",
             "how do quantum computers deal with errors? i heard they're super fragile or whatever"),
            ("okay so, uh, can AI actually, like, help doctors find cancer in, um, medical scans?",
             "can AI actually help doctors find cancer in medical scans?"),
            ("is it, like?", "is it?"),
            ("ummm how does CRISPR work", "how does CRISPR work"),
        ):
            self.assertEqual(LitScout._without_fillers(spoken), cleaned)

    def test_without_fillers_keeps_words_that_are_not_set_off(self):
        for text in ("how does CRISPR work?", "how do apps like netflix decide what to recommend?",
                     "do you know anything about plasma disruptions in tokamaks?", "what kind of data do they use?",
                     "Well logging data analysis", "just-in-time compilation"):
            self.assertEqual(LitScout._without_fillers(text), text)

    def test_new_subject_words(self):
        self.assertEqual(self.agent._new_subject_words("protein folding"), ["protein", "folding"])
        self.assertEqual(self.agent._new_subject_words("error correcting codes for qubits"), [])
        self.assertEqual(self.agent._new_subject_words("what are the limitations of this"), ["limitations"])

    def test_stem(self):
        for word, other in (("errors", "error"), ("predicting", "prediction"), ("wildfires", "wildfire"), ("codes", "code")):
            self.assertEqual(LitScout._stem(word), LitScout._stem(other), word)
        self.assertNotEqual(LitScout._stem("protein"), LitScout._stem("protection"))

    def test_small_talk_needs_a_message_with_no_subject(self):
        for message in ("what can you do about overfitting?", "what do you know about dark matter?",
                        "how are you supposed to evaluate a language model?", "are you sure?"):
            self.assertFalse(self.agent.is_small_talk(message), message)

    def test_change_of_topic_with_no_new_topic_is_not_searched(self):
        self.assertEqual(self.agent._search_text("let's change the topic"), (None, True))
        self.assertEqual(self.agent._search_text("I want to change my research topic to robotics"), ("robotics", False))
        self.assertEqual(self.agent._search_text("find me some papers"), (TOPIC, True))


class ChatTests(unittest.TestCase):
    """The whole of LitScout.chat, with the search replaced by a fixed report."""

    def setUp(self):
        self.agent = LitScout()
        self.searched = []

        def research(question):
            self.searched.append(question)
            return dict(report(), original_question=question)

        self.agent.tools["research"] = research

    def chat(self, message, answers=()):
        with patch("main_chat.ollama.chat", side_effect=says(*answers)), patch("builtins.print"):
            return self.agent.chat(message)

    def test_spoken_question_typed_first_is_searched(self):
        reply = self.chat(SPOKEN, ["The model makes no tool call."])  # the one call is plan_tool_call's
        self.assertEqual(self.searched, ["how do self-driving cars see the road when it snows?"])
        self.assertIn("Continuous-time quantum error correction", reply)

    def test_request_for_papers_that_names_no_topic_asks_for_one(self):
        reply = self.chat("can you help me find papers for my lit review?")
        self.assertEqual(reply, "What research topic would you like me to search for?")
        self.assertEqual(self.searched, [])

    def test_change_of_topic_with_no_new_topic_asks_for_one(self):
        self.agent.remember_report(report())
        reply = self.chat("let's change the topic")
        self.assertEqual(reply, "What research topic would you like me to search for?")
        self.assertEqual(self.searched, [])
        self.assertEqual(len(self.agent.latest_report["ranking"]), 2)  # the papers stay on screen


if __name__ == "__main__":
    unittest.main()
