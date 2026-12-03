"""Ranking-contract tests. All metadata below is fictional; no network is used."""
import copy
import unittest
from unittest.mock import patch

from llm.screener import rank_papers
from arxiv_api import parse_arxiv_response


def paper(number, title="Battery ageing", abstract="Battery capacity decreases. We measure ageing."):
    return {"title": title, "abstract": abstract,
            "url": f"https://arxiv.org/abs/2401.{number:05d}",
            "authors": ["Fixture Author"]}


def include(*args):
    return {"decision": "include", "reason": "The abstract studies the requested task."}


class RankingTests(unittest.TestCase):
    @patch("llm.screener.screen", side_effect=include)
    def test_actual_api_parser_output_is_accepted(self, screen):
        xml = '''<feed xmlns="http://www.w3.org/2005/Atom"><entry>
          <id>http://arxiv.org/abs/2401.00001v3</id>
          <title>Battery degradation benchmark</title>
          <summary>We measure battery degradation. A benchmark compares methods.</summary>
          <published>2024-01-02T00:00:00Z</published>
          <author><name>Fixture Author</name></author>
        </entry></feed>'''
        records = parse_arxiv_response(xml)
        original = copy.deepcopy(records)
        result = rank_papers(records, "battery degradation")
        self.assertEqual(result["errors"], [])
        ranked = result["ranked_papers"][0]
        self.assertEqual(ranked["url"], "https://arxiv.org/abs/2401.00001v3")
        self.assertEqual(ranked["published"], "2024-01-02T00:00:00Z")
        self.assertEqual(ranked["authors"], ["Fixture Author"])
        self.assertEqual(records, original)

    @patch("llm.screener.screen", side_effect=include)
    def test_preliminary_score_does_not_override_final_order(self, screen):
        broad = dict(paper(1, "Materials", "Battery experiments are described."),
                     relevance_score=1000)
        direct = dict(paper(2, "Battery degradation", "We study battery degradation."),
                      relevance_score=0)
        result = rank_papers([broad, direct], "battery degradation")
        ranked = result["ranked_papers"]
        self.assertEqual([p["arxiv_id"] for p in ranked], ["2401.00002", "2401.00001"])
        self.assertEqual(ranked[0]["relevance_score"], 0)
        self.assertGreater(ranked[0]["ranking_score"], ranked[1]["ranking_score"])

    @patch("llm.screener.screen")
    def test_relevance_filter_precedes_ranking_and_does_not_pad(self, screen):
        candidates = [paper(1, "Materials", "Battery experiments are described. We study materials."),
                      paper(2, "Battery degradation", "Battery degradation is measured. Capacity loss is compared."),
                      paper(3, "Battery degradation battery", "An unrelated paper with misleading keywords.")]
        original = copy.deepcopy(candidates)
        screen.side_effect = [include(), include(),
                              {"decision": "exclude", "reason": "Wrong application."}]
        result = rank_papers(candidates, "battery degradation")
        self.assertEqual([p["arxiv_id"] for p in result["ranked_papers"]],
                         ["2401.00002", "2401.00001"])
        self.assertEqual([p["rank"] for p in result["ranked_papers"]], [1, 2])
        self.assertEqual(len(result["excluded_papers"]), 1)
        self.assertTrue(result["needs_more_papers"])
        self.assertEqual(result["relevant_count"], 2)
        self.assertEqual(candidates, original)
        self.assertIn("[S1]", screen.call_args_list[0].args[0])
        for record in result["ranked_papers"]:
            self.assertEqual(record["authors"], ["Fixture Author"])
            self.assertTrue(all(s in record["abstract"] for s in record["matched_sentences"]))

    @patch("llm.screener.screen", side_effect=include)
    def test_duplicate_versions_do_not_count_toward_five(self, screen):
        first = paper(1)
        first["url"] = "http://www.arxiv.org/pdf/2401.00001v2.pdf"
        second = paper(1)
        second["url"] += "v3"
        result = rank_papers([first, second], "battery ageing")
        self.assertEqual(screen.call_count, 1)
        self.assertEqual(result["relevant_count"], 1)
        self.assertEqual(len(result["duplicates"]), 1)
        self.assertEqual(result["ranked_papers"][0]["url"], "https://arxiv.org/abs/2401.00001v2")
        self.assertTrue(result["needs_more_papers"])

    @patch("llm.screener.screen", side_effect=include)
    def test_top_five_counts_unique_included_papers(self, screen):
        result = rank_papers([paper(i) for i in range(1, 8)], "battery ageing", top_k=5)
        self.assertEqual(len(result["ranked_papers"]), 5)
        self.assertEqual(result["relevant_count"], 7)
        self.assertFalse(result["needs_more_papers"])
        self.assertEqual([p["arxiv_id"] for p in result["ranked_papers"]],
                         [f"2401.{i:05d}" for i in range(1, 6)])

    @patch("llm.screener.screen", side_effect=include)
    def test_invalid_metadata_is_reported_not_counted(self, screen):
        wrong_domain = dict(paper(1), url="https://example.com/abs/2401.00001")
        mismatched = dict(paper(2), arxiv_id="2401.00003")
        result = rank_papers([wrong_domain, mismatched, {}, None, paper(4)], "battery ageing")
        self.assertEqual(len(result["errors"]), 4)
        self.assertEqual(result["relevant_count"], 1)
        self.assertEqual(screen.call_count, 1)

    @patch("llm.screener.screen", side_effect=ValueError("Invalid model answer after 3 attempts"))
    def test_model_failure_is_an_error_not_an_exclusion(self, screen):
        result = rank_papers([paper(1)], "battery ageing")
        self.assertEqual(len(result["errors"]), 1)
        self.assertEqual(result["excluded_papers"], [])
        self.assertEqual(result["ranked_papers"], [])
        self.assertTrue(result["needs_more_papers"])

    @patch("llm.screener.screen", side_effect=ConnectionError("Ollama unavailable"))
    def test_connection_failure_remains_visible(self, screen):
        with self.assertRaises(ConnectionError):
            rank_papers([paper(1)], "battery ageing")

    @patch("llm.screener.screen")
    def test_empty_input_requests_more_candidates(self, screen):
        result = rank_papers([], "battery ageing")
        self.assertTrue(result["needs_more_papers"])
        self.assertEqual(result["ranked_papers"], [])
        screen.assert_not_called()

    @patch("llm.screener.screen", side_effect=include)
    def test_zero_keyword_overlap_does_not_override_screen(self, screen):
        result = rank_papers([paper(1, "Message passing", "We model atom interactions.")],
                             "molecular solubility")
        self.assertEqual(result["relevant_count"], 1)
        self.assertEqual(result["ranked_papers"][0]["ranking_score"], 0)

    @patch("llm.screener.screen", side_effect=include)
    def test_legacy_identifier_and_empty_criteria(self, screen):
        candidate = dict(paper(1), url="https://arxiv.org/pdf/hep-th/9901001v1.pdf")
        result = rank_papers([candidate], "quantum theory")
        self.assertEqual(result["ranked_papers"][0]["arxiv_id"], "hep-th/9901001v1")
        self.assertEqual(screen.call_args.args[2], "")

    def test_invalid_options_fail_before_model_calls(self):
        for kwargs in [{"top_k": 4}, {"top_k": True}, {"min_results": 0},
                       {"min_results": True}, {"criteria": None}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                rank_papers([], "battery ageing", **kwargs)
        with self.assertRaises(ValueError):
            rank_papers([], " ")
        with self.assertRaises(ValueError):
            rank_papers({}, "battery ageing")


if __name__ == "__main__":
    unittest.main()
