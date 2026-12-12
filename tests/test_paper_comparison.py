"""Local comparison regression harness. Run from the project folder with python3 -m unittest -v tests.test_paper_comparison."""

import json
import re
import unittest
from unittest.mock import patch

from llm.paper_comparison import DIMENSIONS
from main_chat import LitScout

TITLES = [
    "From physical principles to classical Hamiltonian mechanics",
    "The applications of the partial Hamiltonian approach to mechanics and other areas",
    "Jacobi Geometry and Hamiltonian Mechanics: the Unit-Free Approach",
    "Noether conservation laws in classical mechanics",
    "Symmetries and periodic orbits in simple hybrid Routhian systems",
]
NORMAL_SENTENCE_IDS = ("S1", "S2", "S3", "S4")
REFERENCE_AT_END = re.compile(r"\(#(\d+) (S\d+)\)$")


def four_row_reuse(markdown):
    """Find (paper rank, sentence ID) pairs cited in all four comparison rows."""
    rows = {}
    for line in markdown.splitlines():
        if not line.startswith("| "):
            continue
        fields = re.split(r"(?<!\\)\|", line)[1:-1]
        heading, *cells = (field.strip() for field in fields)
        if heading in DIMENSIONS.values():
            rows[heading] = cells

    if set(rows) != set(DIMENSIONS.values()):
        raise ValueError("Expected all four comparison rows")
    if len({len(row) for row in rows.values()}) != 1:
        raise ValueError("Comparison rows have different column counts")

    repeated = []
    for column in zip(*rows.values()):
        citations = [REFERENCE_AT_END.search(cell) for cell in column]
        if all(citations):
            references = {citation.groups() for citation in citations}
            if len(references) == 1:
                rank, label = references.pop()
                repeated.append((int(rank), label))
    return repeated


class PaperComparisonTests(unittest.TestCase):
    def setUp(self):
        self.agent = LitScout()
        self.ranking = [
            {
                "title": title,
                "paper_text": "\n".join(
                    f"[{label}] Paper {rank} provides evidence for {dimension}."
                    for label, dimension in zip(NORMAL_SENTENCE_IDS, DIMENSIONS)
                ),
            }
            for rank, title in enumerate(TITLES, 1)
        ]
        self.agent.remember_report({
            "original_question": "What are the applications of Hamiltonian mechanics?",
            "ranking": self.ranking,
        })

    def run_comparison(self, question, *, ranks=(2, 4), paper4_ids=NORMAL_SENTENCE_IDS,
                       response_overrides=None):
        def model_reply(*, messages, **_):
            papers = json.loads(messages[-1]["content"])["papers"]
            self.assertEqual([paper["rank"] for paper in papers], list(ranks))
            self.assertEqual([paper["title"] for paper in papers], [TITLES[rank - 1] for rank in ranks])
            answer = {}
            for paper in papers:
                rank = paper["rank"]
                ids = paper4_ids if rank == 4 else NORMAL_SENTENCE_IDS
                self.assertEqual(
                    paper["abstract_sentences"]["S1"],
                    f"Paper {rank} provides evidence for task.",
                )
                answer[str(rank)] = {
                    dimension: {"excerpt": paper["abstract_sentences"][label], "evidence": label}
                    for dimension, label in zip(DIMENSIONS, ids)
                }
            for (rank, dimension), value in (response_overrides or {}).items():
                answer[str(rank)][dimension] = value
            return {"message": {"content": json.dumps({"papers": answer, "start_with": None})}}

        with (
            patch("llm.paper_comparison.ollama.chat", side_effect=model_reply) as chat,
            patch.object(self.agent, "classify_intent", side_effect=AssertionError("Used generic chat")),
            patch.object(self.agent, "research", side_effect=AssertionError("Started a new search")),
        ):
            output = self.agent.chat(question)
        chat.assert_called_once()
        headings = ["Dimension", *(f"#{rank} {TITLES[rank - 1]}" for rank in ranks)]
        self.assertIn("| " + " | ".join(headings) + " |", output)
        return output

    def test_rank_2_and_4_for_short_and_conversational_requests(self):
        for question in ("compare 2, 4", "Good job, now compare Essay 2 and Essay 4"):
            with self.subTest(question=question):
                self.run_comparison(question)

    def test_detects_reuse_in_all_four_rows(self):
        output = self.run_comparison("compare 2, 4", paper4_ids=("S1", "S1", "S1", "S1"))
        self.assertEqual(four_row_reuse(output), [(4, "S1")])

    def test_distinguishes_partial_reuse_and_labels_from_different_papers(self):
        for labels in (NORMAL_SENTENCE_IDS, ("S1", "S1", "S1", "S4")):
            with self.subTest(labels=labels):
                output = self.run_comparison("compare 2, 4", paper4_ids=labels)
                self.assertEqual(four_row_reuse(output), [])


    def test_three_papers_keep_requested_order(self):
        self.run_comparison("compare 5, 2, 4", ranks=(5, 2, 4))

    def test_invalid_selections_do_not_call_model(self):
        questions = ("compare 2, 9", "compare 0, 4", "compare 2, 2",
                     "compare 2", "compare 1, 2, 3, 4")
        with patch("llm.paper_comparison.ollama.chat") as chat:
            for question in questions:
                with self.subTest(question=question):
                    self.assertIn("Choose two or three different paper ranks", self.agent.chat(question))
        chat.assert_not_called()

    def test_requires_two_papers_in_latest_report(self):
        with patch("llm.paper_comparison.ollama.chat") as chat:
            self.assertIn("Find at least two", LitScout().chat("compare 2, 4"))
            self.agent.remember_report({"ranking": self.ranking[:1]})
            self.assertIn("Find at least two", self.agent.chat("compare 2, 4"))
        chat.assert_not_called()

    def test_general_topic_comparison_uses_normal_chat(self):
        question = "Compare Hamiltonian and Lagrangian mechanics"
        with (
            patch.object(self.agent, "classify_intent", return_value="FOLLOW_UP") as classify,
            patch.object(self.agent, "answer_from_memory", return_value="General reply") as reply,
        ):
            self.assertEqual(self.agent.chat(question), "General reply")
        classify.assert_called_once_with(question)
        reply.assert_called_once_with(question, "FOLLOW_UP")

    def test_reassigns_wrong_label_to_matching_source_sentence(self):
        excerpt = "Paper 4 provides evidence for results."
        output = self.run_comparison("compare 2, 4", response_overrides={
            (4, "results"): {"excerpt": excerpt, "evidence": "S1"},
        })
        results_row = next(line for line in output.splitlines() if line.startswith("| Reported finding"))
        self.assertIn(f"“{excerpt}” (#4 S4)", results_row)
        self.assertNotIn("#4 S1", results_row)

    def test_cross_paper_excerpt_is_not_cited_as_selected_paper(self):
        wrong_excerpt = "Paper 2 provides evidence for method."
        output = self.run_comparison("compare 2, 4", response_overrides={
            (4, "method"): {"excerpt": wrong_excerpt, "evidence": "S99"},
        })
        method_row = next(line for line in output.splitlines() if line.startswith("| Method"))
        self.assertIn(f"“{wrong_excerpt}” (#2 S2)", method_row)
        self.assertIn("No verified excerpt for this field", method_row)
        self.assertNotIn("#4 S99", output)

    def test_invalid_model_response_shows_readable_error(self):
        with patch("llm.paper_comparison.ollama.chat", return_value={"message": {"content": "Invalid JSON"}}):
            self.assertIn("couldn't generate a comparison", self.agent.chat("compare 2, 4"))


if __name__ == "__main__":
    unittest.main()
