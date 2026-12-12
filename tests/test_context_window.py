"""Context-window tests, with the model replaced by fixed answers.

Run from the project folder with: python3 -m unittest -v tests.test_context_window
"""

import unittest
from unittest.mock import patch

from main_chat import ANSWER_NUM_CTX, LitScout, context_usage, context_warning


def usage(read, written, limit=4096):
    return context_usage({"prompt_eval_count": read, "eval_count": written}, limit, "general chat")


class ContextWindowTests(unittest.TestCase):
    def test_usage_adds_what_the_model_read_and_wrote(self):
        self.assertEqual(usage(600, 80), {"label": "general chat", "read": 600, "written": 80, "used": 680, "limit": 4096})

    def test_reply_without_counts_counts_as_zero(self):
        self.assertEqual(context_usage({"message": {"content": "hi"}}, 4096, "general chat")["used"], 0)

    def test_no_warning_while_there_is_room(self):
        self.assertEqual(context_warning(usage(600, 80)), ("", ""))
        self.assertEqual(context_warning(None), ("", ""))

    def test_warning_when_almost_full(self):
        level, text = context_warning(usage(3100, 250))  # 82% of the window
        self.assertEqual(level, "almost")
        self.assertIn("start a new conversation", text)

    def test_full_when_the_prompt_nearly_fills_the_window(self):
        # After Ollama cuts old messages, the prompt it read is still close to the limit.
        level, text = context_warning(usage(3900, 20))
        self.assertEqual(level, "full")
        self.assertIn("cut off", text)

    def test_full_when_the_reply_runs_past_the_window(self):
        self.assertEqual(context_warning(usage(1000, 3200))[0], "full")

    def test_answer_records_how_much_of_its_window_it_used(self):
        agent = LitScout()
        agent.remember_report({"original_question": "q", "ranking": [
            {"rank": 1, "title": "Paper 1", "paper_text": "[S1] One."}]})
        reply = {"message": {"content": "An answer."}, "prompt_eval_count": 5400, "eval_count": 450}
        with patch("main_chat.ollama.chat", return_value=reply) as model:
            agent.answer_from_memory("what do these papers have in common?", "FOLLOW_UP")
        self.assertEqual(model.call_args.kwargs["options"]["num_ctx"], ANSWER_NUM_CTX)
        self.assertEqual(agent.last_context, {"label": "answer from the papers", "read": 5400, "written": 450,
                                              "used": 5850, "limit": ANSWER_NUM_CTX})


if __name__ == "__main__":
    unittest.main()
