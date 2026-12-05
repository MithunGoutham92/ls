"""Domain-independent regressions for generic scope words and partial matches."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from llm.screener import screen, _SCREEN_CACHE, _review_scope, _paper_profile


def scope(obj='requested system', outcome='', intervention='', kind='none'):
    return dict(required_object=obj,required_outcome=outcome,required_intervention=intervention,
                object_aliases=[],intervention_aliases=[],intervention_kind=kind)


def profile(obj='different component', intervention='a learned model'):
    return json.dumps(dict(objective='Study '+obj,research_object=obj,outcomes='tasks',
        contribution='A model of '+obj,intervention_or_setting=intervention,paper_kind='method',
        sentence_roles={'S1':'study'}))


class ScopeRegressionTests(unittest.TestCase):
    def setUp(self):
        _SCREEN_CACHE.clear()
        _review_scope.cache_clear()
        _paper_profile.cache_clear()

    def tearDown(self):
        self.setUp()

    @patch('llm.screener.ollama.generate')
    def test_modal_and_generic_outcome_are_not_scientific_requirements(self, generate):
        value=scope(outcome='tasks',intervention='can',kind='causal')
        generate.return_value=SimpleNamespace(response=json.dumps(value))
        result=json.loads(_review_scope('How can the requested system support tasks?', ''))
        self.assertEqual(result['required_intervention'],'')
        self.assertEqual(result['required_outcome'],'')
        self.assertEqual(result['intervention_kind'],'none')

    @patch('llm.screener._paper_profile', return_value=profile())
    @patch('llm.screener._review_scope', return_value=json.dumps(scope(outcome='tasks')))
    def test_generic_outcome_cannot_replace_required_subject(self, review, facts):
        result=screen('We model a different component for tasks.', 'How can the requested system support tasks?', '')
        self.assertEqual(result['decision'],'exclude')

    @patch('llm.screener._paper_profile', return_value=profile('system response', 'causal factor'))
    @patch('llm.screener._review_scope', return_value=json.dumps(scope('causal factor')))
    def test_subject_can_be_grounded_in_actual_intervention_facts(self, review, facts):
        result=screen('We estimate the system response to a causal factor.',
                      'How does a causal factor change the system response?', '')
        self.assertEqual(result['decision'],'include')

    @patch('llm.screener.ollama.generate')
    def test_compound_subject_does_not_accept_only_its_generic_head_as_alias(self, generate):
        value=scope()
        value['object_aliases']=['system']
        generate.return_value=SimpleNamespace(response=json.dumps(value))
        result=json.loads(_review_scope('How does the requested system work?', ''))
        self.assertEqual(result['object_aliases'],[])


if __name__=='__main__':
    unittest.main()
