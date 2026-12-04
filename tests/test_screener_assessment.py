"""Check scope isolation, actual-study evidence and unchanged public contracts."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from llm.screener import (screen, rank_papers, _SCREEN_CACHE, _paper_profile,
                          _review_scope, _has_concept, _clean_question, _setting_matches, ScopeExtractionError)

TEXT = "[S1] Background motivation. [S2] We model the requested system."


def scope(obj="requested system", aliases=None, intervention="", kind="none", outcomes=""):
    return json.dumps(dict(required_object=obj, required_intervention=intervention,
                          required_outcome=outcomes,
                          object_aliases=aliases or [], intervention_aliases=[intervention] if intervention else [],
                          intervention_kind=kind))


def response(obj="requested system", roles=None, contribution="A model of the requested system",
             outcomes="Modelled behavior", kind="method", intervention="A learned model"):
    return SimpleNamespace(response=json.dumps(dict(
        objective="Model " + obj, research_object=obj,
        intervention_or_setting=intervention, outcomes=outcomes, contribution=contribution,
        paper_kind=kind, sentence_roles=roles or {"S1":"background", "S2":"method"})))


class AssessmentTests(unittest.TestCase):
    def setUp(self):
        _SCREEN_CACHE.clear()
        _paper_profile.cache_clear()

    def tearDown(self):
        _SCREEN_CACHE.clear()
        _paper_profile.cache_clear()

    @patch("llm.screener._review_scope", return_value=scope())
    @patch("llm.screener.ollama.generate", return_value=response())
    def test_source_linked_method_support_and_public_contract(self, generate, parsed_scope):
        answer = screen(TEXT, "A unique review question", "")
        self.assertEqual(set(answer), {"decision", "reason"})
        self.assertEqual(answer["decision"], "include")
        self.assertIn("We model the requested system.", answer["reason"])
        self.assertNotIn("A unique review question", generate.call_args.kwargs["prompt"])
        answer["decision"] = "exclude"
        self.assertEqual(screen(TEXT, "A unique review question", "")["decision"], "include")
        self.assertEqual(generate.call_count, 1)

    @patch("llm.screener._review_scope")
    @patch("llm.screener.ollama.generate", return_value=response())
    def test_same_paper_changes_decision_with_scope_without_reextracting_facts(self, generate, parsed_scope):
        parsed_scope.side_effect = [scope(), scope("different component")]
        self.assertEqual(screen(TEXT, "Question A", "")["decision"], "include")
        self.assertEqual(screen(TEXT, "Question B", "")["decision"], "exclude")
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(parsed_scope.call_count, 2)

    @patch("llm.screener._review_scope", return_value=scope())
    @patch("llm.screener.ollama.generate", return_value=response(roles={"S999":"study"}))
    def test_fabricated_source_ids_remain_errors_not_exclusions(self, generate, parsed_scope):
        with self.assertRaises(ValueError): screen(TEXT, "Question", "")
        self.assertEqual(generate.call_count, 3)
        self.assertFalse(_SCREEN_CACHE)

    @patch("llm.screener._review_scope", return_value=scope("working hours", intervention="minimum wage", kind="causal_or_setting"))
    @patch("llm.screener.ollama.generate", return_value=response(
        "working hours", roles={"S1":"study"}, intervention="daily earnings shocks",
        outcomes="working hours", contribution="Evidence on daily earnings shocks", kind="empirical"))
    def test_similar_outcome_does_not_compensate_for_wrong_intervention(self, generate, parsed_scope):
        answer = screen("We estimate working hours in response to daily earnings shocks.", "Policy effects?", "")
        self.assertEqual(answer["decision"], "exclude")
        self.assertIn("minimum wage", answer["reason"])

    @patch("llm.screener._review_scope", return_value=scope("extreme rainfall", aliases=["heavy precipitation"], intervention="machine learning", kind="analytic_approach"))
    @patch("llm.screener.ollama.generate", return_value=response(
        "rainfall fields", roles={"S1":"method", "S2":"evaluation"},
        outcomes="heavy precipitation tails", contribution="Generated precipitation scenarios"))
    def test_generation_can_support_question_without_final_forecast(self, generate, parsed_scope):
        text = "We generate rainfall fields. Generated samples preserve heavy precipitation tails."
        self.assertEqual(screen(text, "Predict extreme rainfall?", "")["decision"], "include")

    @patch("llm.screener._review_scope", return_value=scope("electrolytes"))
    @patch("llm.screener.ollama.generate", return_value=response(
        "cathodes", outcomes="electrode voltage", contribution="Cathode selection"))
    def test_background_keyword_does_not_establish_actual_research_target(self, generate, parsed_scope):
        text = "Electrolytes motivate better batteries. We model cathodes."
        self.assertEqual(screen(text, "Discover electrolytes?", "")["decision"], "exclude")

    @patch("llm.screener._review_scope", return_value=scope())
    @patch("llm.screener.ollama.generate", return_value=response(roles={"S1":"background"}))
    def test_explicit_study_in_first_sentence_is_not_discarded(self, generate, parsed_scope):
        text = "We develop a model for the requested system, reducing the experiments needed."
        self.assertEqual(screen(text, "Question", "")["decision"], "include")

    @patch("llm.screener._review_scope", return_value=scope("wildfire risk", aliases=["fire spread"]))
    @patch("llm.screener.ollama.generate", return_value=response("fire spread", contribution="A learned simulator of fire spread"))
    def test_ranking_reuses_actual_contribution_evidence_without_an_extra_model_call(self, generate, parsed_scope):
        abstract = "Wildfire risk prediction motivates environmental modelling. We build a learned simulator of fire spread."
        result = rank_papers([dict(title="A learned simulator", abstract=abstract,
                                  url="https://arxiv.org/abs/2401.00001")], "How can models predict wildfire risk?")
        self.assertEqual(result["ranked_papers"][0]["matched_sentences"],
                         ["We build a learned simulator of fire spread."])
        self.assertEqual(generate.call_count, 1)
        self.assertTrue(result["needs_more_papers"])

    @patch("llm.screener._review_scope", side_effect=AssertionError("Caller supplied criteria must not be replaced"))
    @patch("llm.screener.ollama.generate", return_value=SimpleNamespace(response='{"decision":"exclude","reason":"An explicit criterion excludes it."}'))
    def test_explicit_caller_criteria_keep_existing_route(self, generate, parsed_scope):
        self.assertEqual(screen(TEXT, "Question", "My explicit criterion")["decision"], "exclude")
        self.assertEqual(generate.call_count, 1)
        parsed_scope.assert_not_called()
        self.assertIn("My explicit criterion", generate.call_args.kwargs["prompt"])



class ScopeTests(unittest.TestCase):
    def setUp(self):
        _review_scope.cache_clear()
        _SCREEN_CACHE.clear()

    def tearDown(self):
        _review_scope.cache_clear()
        _SCREEN_CACHE.clear()

    @staticmethod
    def valid_scope(obj="storms"):
        return dict(required_object=obj, required_intervention="", required_outcome="",
                    object_aliases=[obj], intervention_aliases=[], intervention_kind="none")

    @staticmethod
    def model_response(value):
        return SimpleNamespace(response=json.dumps(value))

    @patch("llm.screener.ollama.generate")
    def test_all_empty_scope_retries_three_times_and_is_not_cached(self, generate):
        empty = self.valid_scope("")
        empty["object_aliases"] = []
        generate.return_value = self.model_response(empty)
        with self.assertRaisesRegex(ValueError, "3 attempts.*required_object"):
            _review_scope("How do models forecast storms?", "")
        self.assertEqual(generate.call_count, 3)
        self.assertEqual(_review_scope.cache_info().currsize, 0)
        schema = generate.call_args.kwargs["format"]
        self.assertIn("required_object", schema["required"])
        self.assertEqual(schema["properties"]["required_object"]["minLength"], 1)
        self.assertNotIn("", schema["properties"]["required_object"]["enum"])
        self.assertIn("", schema["properties"]["required_intervention"]["enum"])
        self.assertIn("", schema["properties"]["required_outcome"]["enum"])

    @patch("llm.screener.ollama.generate")
    def test_whitespace_and_missing_object_are_rejected(self, generate):
        for invalid in ("  \t", ",", None):
            with self.subTest(required_object=invalid):
                generate.reset_mock()
                value = self.valid_scope()
                if invalid is None:
                    del value["required_object"]
                else:
                    value["required_object"] = invalid
                generate.return_value = self.model_response(value)
                with self.assertRaises(ValueError):
                    _review_scope("How do models forecast storms , safely?", "")
                self.assertEqual(generate.call_count, 3)
                self.assertEqual(_review_scope.cache_info().currsize, 0)

    @patch("llm.screener.ollama.generate")
    def test_empty_then_incomplete_scope_retry_before_accepting_valid_object(self, generate):
        empty = self.valid_scope("")
        empty["object_aliases"] = []
        incomplete = self.valid_scope()
        del incomplete["required_outcome"]
        generate.side_effect = list(map(self.model_response,
                                        [empty, incomplete, self.valid_scope()]))
        answer = json.loads(_review_scope("How do models forecast storms?", ""))
        self.assertEqual(answer["required_object"], "storms")
        self.assertEqual(answer["required_intervention"], "")
        self.assertEqual(answer["required_outcome"], "")
        self.assertEqual(generate.call_count, 3)
        self.assertEqual(_review_scope.cache_info().currsize, 1)
        self.assertIn("previous scope was empty, incomplete, or invalid",
                      generate.call_args.kwargs["prompt"])

    @patch("llm.screener.ollama.generate")
    def test_filler_and_action_only_objects_cannot_survive_normalization(self, generate):
        for question, invalid in (("Umm how do models forecast storms?", "Umm"),
                                  ("How can discovery of storms improve?", "discovery")):
            with self.subTest(required_object=invalid):
                _review_scope.cache_clear()
                generate.reset_mock()
                generate.side_effect = list(map(self.model_response,
                                                [self.valid_scope(invalid), self.valid_scope()]))
                answer = json.loads(_review_scope(question, ""))
                self.assertEqual(answer["required_object"], "storms")
                self.assertEqual(generate.call_count, 2)
                if invalid == "discovery":
                    self.assertIn("only filler, question or research-action words remained",
                                  generate.call_args.kwargs["prompt"])
                else:
                    self.assertNotIn("Umm", generate.call_args.kwargs["format"]["properties"]["required_object"]["enum"])

    @patch("llm.screener._paper_profile")
    @patch("llm.screener.ollama.generate")
    def test_failed_scope_raises_before_screening_not_a_silent_exclusion(self, generate, profile):
        empty = self.valid_scope("")
        empty["object_aliases"] = []
        generate.return_value = self.model_response(empty)
        with self.assertRaisesRegex(ValueError, "Scope extraction failed"):
            screen(TEXT, "How do models forecast storms?", "")
        profile.assert_not_called()
        self.assertFalse(_SCREEN_CACHE)
        self.assertEqual(generate.call_count, 3)

    @patch("llm.screener.ollama.generate")
    def test_scope_can_recover_on_next_call_after_three_failures(self, generate):
        empty = self.valid_scope("")
        empty["object_aliases"] = []
        generate.side_effect = list(map(self.model_response, [empty] * 3 + [self.valid_scope()]))
        with self.assertRaises(ValueError):
            _review_scope("How do models forecast storms?", "")
        answer = json.loads(_review_scope("How do models forecast storms?", ""))
        self.assertEqual(answer["required_object"], "storms")
        self.assertEqual(generate.call_count, 4)

    @patch("llm.screener.ollama.generate")
    def test_scope_is_parsed_without_paper_and_cached_per_question(self, generate):
        parsed = dict(required_object="workers", required_intervention="minimum wage",
                      required_outcome="", object_aliases=["workers"],
                      intervention_aliases=["minimum wage", "wage floor"], intervention_kind="causal_or_setting")
        generate.return_value = SimpleNamespace(response=json.dumps(parsed))
        question = "How does minimum wage affect workers?"
        self.assertEqual(json.loads(_review_scope(question, "")), parsed)
        self.assertEqual(json.loads(_review_scope(question, "")), parsed)
        self.assertEqual(generate.call_count, 1)
        self.assertNotIn("paper_text", generate.call_args.kwargs["prompt"])

    @patch("llm.screener.ollama.generate")
    def test_scope_cannot_invent_an_unrequested_condition(self, generate):
        generate.return_value = SimpleNamespace(response=json.dumps(dict(
            required_object="Canada", required_intervention="", required_outcome="",
            object_aliases=["Canada"], intervention_aliases=[], intervention_kind="none")))
        with self.assertRaises(ValueError): _review_scope("How do models forecast storms?", "")
        self.assertEqual(generate.call_count, 3)

    @patch("llm.screener.ollama.generate")
    def test_declared_causal_intervention_cannot_be_empty(self, generate):
        invalid = self.valid_scope()
        invalid["intervention_kind"] = "causal"
        generate.return_value = self.model_response(invalid)
        with self.assertRaises(ScopeExtractionError):
            _review_scope("How do models forecast storms?", "")
        self.assertEqual(generate.call_count, 3)
        self.assertEqual(_review_scope.cache_info().currsize, 0)

    @patch("llm.screener.ollama.generate")
    def test_optional_requirements_cannot_be_punctuation(self, generate):
        invalid = self.valid_scope()
        invalid["required_outcome"] = ","
        generate.return_value = self.model_response(invalid)
        with self.assertRaises(ScopeExtractionError):
            _review_scope("How do models forecast storms , safely?", "")
        self.assertEqual(generate.call_count, 3)

    def test_concept_grounding_handles_plural_hyphen_and_short_modifiers(self):
        self.assertTrue(_has_concept("low-paid restaurant workers", "low paid workers"))
        self.assertTrue(_has_concept("statutory wage-floor reforms", "wage floor"))
        self.assertFalse(_has_concept("daily earnings shocks", "minimum wage"))
        self.assertFalse(_has_concept("temperature error", "extreme rainfall"))


class StabilityTests(unittest.TestCase):
    def setUp(self):
        _SCREEN_CACHE.clear()
        _review_scope.cache_clear()
        _paper_profile.cache_clear()

    def tearDown(self):
        self.setUp()

    def test_fillers_normalize_but_meaningful_like_is_preserved(self):
        clean = "how do vision-language-action models improve robotic manipulation?"
        for value in ("How do vision-language-action models improve robotic manipulation?",
                      "Umm, how do vision-language-action models improve robotic manipulation?",
                      "Umm, so like, you know, how do vision-language-action models improve robotic manipulation?"):
            self.assertEqual(_clean_question(value), clean)
        self.assertEqual(_clean_question("How do models like transformers work?"),
                         "how do models like transformers work?")

    @patch("llm.screener.ollama.generate")
    def test_filler_variants_reuse_same_scope(self, generate):
        generate.return_value = SimpleNamespace(response=json.dumps(dict(
            required_object="storms", required_intervention="", required_outcome="",
            object_aliases=["storms"], intervention_aliases=[], intervention_kind="none")))
        first = _review_scope("How do models forecast storms?", "")
        second = _review_scope("Umm, how do models forecast storms?", "")
        self.assertEqual(first, second)
        self.assertEqual(generate.call_count, 1)

    @patch("llm.screener.ollama.generate")
    def test_application_goal_is_not_mistaken_for_causal_treatment(self, generate):
        generate.return_value = SimpleNamespace(response=json.dumps(dict(
            required_object="models", required_intervention="object handling", required_outcome="",
            object_aliases=["models"], intervention_aliases=["object handling"], intervention_kind="causal")))
        parsed = json.loads(_review_scope("How do models improve object handling?", ""))
        self.assertEqual(parsed["intervention_kind"], "setting")

    @patch("llm.screener.screen", return_value={"decision":"include", "reason":"A matching study."})
    def test_filler_variants_keep_ranking_scores_identical(self, screening):
        papers = [dict(title="Flood prediction", abstract="We model floods. So many observations help.",
                       url="https://arxiv.org/abs/2401.00001")]
        one = rank_papers(papers, "How do models predict floods?")
        two = rank_papers(papers, "Umm, so like, how do models predict floods?")
        self.assertEqual(one["ranked_papers"][0]["ranking_score"], two["ranked_papers"][0]["ranking_score"])

    def test_setting_match_keeps_all_qualifiers_and_is_local_to_sentence(self):
        self.assertTrue(_setting_matches(["Generalist manipulation is evaluated across multiple robot embodiments."],
                                         "robotic manipulation"))
        self.assertFalse(_setting_matches(["Robots are studied.", "We measure manipulation."],
                                          "robotic manipulation"))
        self.assertFalse(_setting_matches(["We study human manipulation."], "robotic manipulation"))
        self.assertFalse(_setting_matches(["Wages respond to daily demand."], "minimum wage"))

    @patch("llm.screener.ollama.generate")
    def test_invalid_shared_scope_stops_200_paper_batch_after_three_attempts(self, generate):
        generate.return_value = SimpleNamespace(response=json.dumps(dict(
            required_object="", required_intervention="", required_outcome="",
            object_aliases=[], intervention_aliases=[], intervention_kind="none")))
        papers = [dict(title=f"Synthetic fixture {i}", abstract="We study a system.",
                       url=f"https://arxiv.org/abs/2401.{i:05d}") for i in range(1, 201)]
        with self.assertRaises(ScopeExtractionError):
            rank_papers(papers, "How do models forecast storms?")
        self.assertEqual(generate.call_count, 3)
        self.assertFalse(_SCREEN_CACHE)

    @patch("llm.screener.ollama.generate")
    def test_empty_or_filler_only_input_does_not_call_model(self, generate):
        for question in ("", "   ", "Umm, so like, uh", ",,,", "... ?!"):
            with self.assertRaises(ValueError): screen(TEXT, question, "")
        with self.assertRaises(ValueError): screen(" ", "Question", "")
        with self.assertRaises(ValueError): screen(TEXT, "Question", None)
        generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
