"""Validate structured-output retries without changing the grading harness."""
import json
import unittest
from unittest.mock import patch

from llm.search import build_queries
from llm.summarizer import summarize

PAPER='[S1] We study a system.\n[S2] We compare two methods.\n[S3] One method improves accuracy.'


class SummaryTests(unittest.TestCase):
    @patch('llm.summarizer.ollama.generate')
    def test_invalid_json_and_source_ids_retry_before_valid_output(self, generate):
        valid={'points':[{'text':'A system is studied.','sentence':'S1'},
                         {'text':'Two methods are compared.','sentence':'S2'},
                         {'text':'One method improves accuracy.','sentence':'S3'}]}
        invalid=json.loads(json.dumps(valid))
        invalid['points'][2]['sentence']='S999'
        generate.side_effect=[{'response':'broken JSON'},{'response':json.dumps(invalid)},
                              {'response':json.dumps(valid)}]
        result=summarize(PAPER)
        self.assertEqual(len(result.splitlines()),3)
        self.assertEqual(generate.call_count,3)
        self.assertIn('[S3]',result)


    @patch('llm.summarizer.ollama.generate')
    def test_missing_source_labels_fail_before_model_call(self, generate):
        with self.assertRaises(ValueError):
            summarize('No labelled source.')
        generate.assert_not_called()


class SearchTests(unittest.TestCase):
    @patch('llm.search.ollama.generate')
    def test_duplicate_queries_retry(self, generate):
        generate.side_effect=[{'response':json.dumps({'queries':['graph molecular','graph molecular','graph molecular']})},
                              {'response':json.dumps({'queries':['graph molecular','molecular solubility','graph solubility']})}]
        self.assertEqual(len(build_queries('How do graph models predict molecular solubility?')),3)
        self.assertEqual(generate.call_count,2)

    @patch('llm.search.ollama.generate',return_value={'response':'{}'})
    def test_invalid_query_output_is_bounded(self, generate):
        with self.assertRaises(ValueError):
            build_queries('How do graph models predict molecular solubility?')
        self.assertEqual(generate.call_count,3)


class ExplainerSourceTests(unittest.TestCase):

    @patch('llm.explainer.ollama.generate')
    def test_fabricated_quote_id_is_rejected_after_bounded_retries(self, generate):
        from llm.explainer import explain
        generate.return_value=type('Response',(),{'response':json.dumps(dict(
            explanation='The study compares two methods and finds that one improves accuracy.',quote='S999'))})()
        with self.assertRaises(ValueError):
            explain(PAPER,'a high school student')
        self.assertEqual(generate.call_count,3)


if __name__=='__main__':
    unittest.main()
