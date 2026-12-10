"""Offline pipeline invariants. Mocked model outputs here are not live evidence."""
from dataclasses import asdict, replace
import json
import unittest
from unittest.mock import patch

from core import Source
from importers import import_files
from memory_pipeline import (consolidate, export_memory_json, export_memory_markdown,
                             parse_facts, render_document, safe_preview, validate_sections,
                             synthesize, technical_claim_supported)
from memory_pipeline import source_based_narrative
from retrieval import batches, encoded_size, retrieve, source_data, tokens
from sample_history import export_bytes


def source(sid="s1", text="I finished a small Python script.", role="user", **extra):
    return Source(sid, "conversation-1", "Python learning", None, sid, role,
                  "2026-01-01T00:00:00+00:00", text, text, source_filename="fictional.json", **extra)


class RetrievalTests(unittest.TestCase):
    def test_searches_beyond_120_and_keeps_latest_updates(self):
        dataset = import_files([("fictional.json", export_bytes())])
        result = retrieve(dataset.sources, {"queries": ["Python SQLite expense tracker", "Python 记账 学习"], "broad": False}, 24000)
        self.assertEqual(result.report["searched_excerpts"], len(dataset.sources))
        self.assertGreater(result.report["searched_excerpts"], 120)
        self.assertTrue(result.sources)
        self.assertTrue(all(int(s.record_path.split("/")[1]) >= 150 for s in result.sources))
        self.assertTrue(any("我已经完成函数练习" in s.excerpt for s in result.sources))
        self.assertTrue(any("Python 3.11" in s.excerpt for s in result.sources))
        self.assertLessEqual(result.report["context_bytes"], 24000)

    def test_scope_is_independent_of_context_budget(self):
        dataset = import_files([("fictional.json", export_bytes())])
        expansion = {"queries": ["Python"], "broad": False}
        small = retrieve(dataset.sources, expansion, 1000)
        large = retrieve(dataset.sources, expansion, 24000)
        self.assertEqual(small.report["searched_excerpts"], large.report["searched_excerpts"])
        self.assertLess(len(small.sources), len(large.sources))
        self.assertGreater(small.report["omitted_by_context_budget"], 0)
        self.assertLessEqual(small.report["context_bytes"], 1000)

    def test_multilingual_query_expansion_terms_match_both_directions(self):
        chinese = replace(source("zh", "我已经完成钢琴视奏练习。"), conversation_title="音乐")
        english = replace(source("en", "I practiced piano sight reading."), conversation_id="other", conversation_title="Music")
        result = retrieve([chinese, english], {"queries": ["piano sight reading", "钢琴 视奏"], "broad": False})
        self.assertEqual(len(result.sources), 2)
        self.assertIn("钢琴", tokens("完成钢琴视奏练习"))

    def test_broad_queries_include_all_groups_not_first_group_only(self):
        sources = [replace(source(str(i), "Unrelated general note."), conversation_id=str(i)) for i in range(160)]
        result = retrieve(sources, {"queries": ["all history"], "broad": True}, 120000)
        self.assertEqual(len(result.sources), 160)
        self.assertEqual(result.report["searched_excerpts"], 160)

    def test_batch_input_is_bounded(self):
        sources = [source(str(i), "学习" * 200) for i in range(30)]
        groups = list(batches(sources, source_data, 6500))
        self.assertGreater(len(groups), 1)
        self.assertEqual(sum(map(len, groups)), len(sources))
        self.assertTrue(all(sum(encoded_size(source_data(s)) + 2 for s in group) <= 6500 for group in groups))

    def test_saved_memory_provenance_label_does_not_create_topic_matches(self):
        garden = replace(source("garden", "AI-generated context: the user enjoys growing tomatoes.", "saved_memory",
                                source_type="saved_memory"), conversation_id="garden", conversation_title="hobbies/gardening.md")
        python = source("py", "I finished Python exercises.")
        result = retrieve([garden, python], {"queries": ["Python learning, include relevant saved memories as unverified AI context"], "broad": False})
        self.assertEqual([s.source_id for s in result.sources], ["py"])


class EvidenceTests(unittest.TestCase):
    def test_literal_facts_reject_invented_spans_and_ids(self):
        original = source()
        facts, rejected = parse_facts({"facts": [
            {"source_id": "s1", "quote": "invented accomplishment", "kind": "progress", "theme": "Python"},
            {"source_id": "FAKE", "kind": "progress", "theme": "Python"},
            {"source_id": "s1", "relevant": True, "kind": "progress", "theme": "Python"},
            {"source_id": "s1", "relevant": False, "kind": "progress", "theme": "Python"}]}, [original])
        self.assertEqual(rejected, 2)
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["quote"], original.excerpt)
        self.assertEqual(facts[0]["timestamps"], [original.message_time])

    def test_role_and_question_guards(self):
        assistant = source("ai", "Try Docker next.", "assistant")
        memory = source("mem", "The user may know Docker.", "saved_memory", source_type="saved_memory")
        question = source("q", "How does Docker work?")
        facts, _ = parse_facts({"facts": [{"source_id": s.source_id, "kind": "progress", "theme": "Tools"}
                                         for s in (assistant, memory, question)]}, [assistant, memory, question])
        self.assertEqual([f["kind"] for f in facts], ["ai_suggestion", "imported_memory", "question"])
        self.assertEqual([f["origin"] for f in facts], ["assistant_suggestion", "imported_memory", "user_report"])

    def test_completed_and_unresolved_clauses_are_separate_facts(self):
        original = source("mixed", "记账工具已完成 CSV 导入，但金额的小数舍入问题还没解决。")
        facts, rejected = parse_facts({"facts": [{"source_id": "mixed", "relevant": True}]}, [original])
        self.assertEqual(rejected, 0)
        self.assertEqual(len(facts), 2)
        self.assertEqual([f["kind"] for f in facts], ["progress", "problem"])
        self.assertTrue(all(f["quote"] in original.excerpt for f in facts))

    def test_duplicate_facts_merge_but_updates_and_roles_remain(self):
        first = {"quote": "I finished the CSV import.", "kind": "progress", "origin": "user_report", "theme": "Tracker",
                 "source_ids": ["s1"], "timestamps": ["2026-01-01"]}
        repeat = {**first, "source_ids": ["s2"], "timestamps": ["2026-01-15"]}
        update = {**first, "quote": "CSV import now also rejects duplicates.", "source_ids": ["s3"], "timestamps": ["2026-02-01"]}
        ai = {**first, "origin": "assistant_suggestion", "kind": "ai_suggestion"}
        facts = consolidate([first, repeat, update, ai])
        self.assertEqual(len(facts), 3)
        merged = next(f for f in facts if f["origin"] == "user_report" and f["quote"] == first["quote"])
        self.assertEqual(merged["source_ids"], ["s1", "s2"])
        self.assertEqual(merged["timestamps"], ["2026-01-01", "2026-01-15"])

    def test_technical_operators_and_identifier_case_are_not_duplicates(self):
        facts = [{"quote": text, "kind": "constraint", "origin": "user_report", "theme": "Code",
                  "source_ids": [str(index)], "timestamps": []} for index, text in enumerate(
                      ("Use x < 5.", "Use x > 5.", "Use KEY.", "Use key.", 'Use "a b".', 'Use "a  b".'))]
        self.assertEqual(len(consolidate(facts)), 6)

    def test_invented_citations_and_ai_as_user_claims_are_rejected(self):
        fact = {"id": "F1", "origin": "assistant_suggestion"}
        answer = {"sections": [{"heading": "Tools", "paragraphs": [{"sentences": [
            {"text": "The user deployed Docker.", "fact_ids": ["F1"], "origin": "user_report"},
            {"text": "Invented.", "fact_ids": ["F999"], "origin": "user_report"},
            {"text": "The assistant suggested Docker.", "fact_ids": ["F1"], "origin": "assistant_suggestion"}]}]}]}
        sections, rejected = validate_sections(answer, [fact])
        self.assertEqual(rejected, 2)
        self.assertEqual(len(sections[0]["paragraphs"][0]["sentences"]), 1)

    def test_claim_checker_fails_closed_on_unsupported_claim(self):
        from memory_pipeline import check_claims
        fact = {"id": "F1", "quote": "I plan to learn Docker.", "origin": "user_report", "kind": "goal", "theme": "Tools", "timestamps": []}
        sections = [{"heading": "Tools", "paragraphs": [{"sentences": [
            {"text": "The user has mastered Docker.", "origin": "user_report", "fact_ids": ["F1"]}]}]}]
        with patch("memory_pipeline.chat_json", return_value={"checks": [{"claim_id": "C1", "supported": False}]}):
            checked, rejected = check_claims(sections, [fact], "Tools", "local", lambda _: None)
        self.assertEqual(checked, [])
        self.assertEqual(rejected, 1)

    def test_conflicting_checker_verdicts_fail_closed(self):
        from memory_pipeline import check_claims
        fact = {"id": "F1", "quote": "I plan to learn a tool.", "origin": "user_report", "kind": "goal", "theme": "Tools", "timestamps": []}
        sections = [{"heading": "Tools", "paragraphs": [{"sentences": [
            {"text": "The user plans to learn a tool.", "origin": "user_report", "fact_ids": ["F1"]}]}]}]
        with patch("memory_pipeline.chat_json", return_value={"checks": [
                {"claim_id": "C1", "supported": True}, {"claim_id": "C1", "supported": False}]}):
            checked, rejected = check_claims(sections, [fact], "Tools", "local", lambda _: None)
        self.assertEqual(checked, [])

    def test_numeric_details_and_plans_cannot_become_accomplishments(self):
        fact = {"quote": "I plan to use Runtime 3.10.", "timestamps": [], "kind": "goal"}
        self.assertFalse(technical_claim_supported({"text": "The user uses Runtime 3.11."}, [fact]))
        self.assertFalse(technical_claim_supported({"text": "The user completed the deployment."}, [fact]))

    def test_source_based_narration_preserves_modality_negation_and_quotes(self):
        for text, expected in [("I plan to use Runtime 3.11.", "The user plans to use Runtime 3.11."),
                               ("I have not used Docker.", "The user has not used Docker."),
                               ("I haven't built a service.", "The user has not built a service."),
                               ("我没有使用 Docker。", "用户没有使用 Docker。")]:
            narrated, verbatim = source_based_narrative({"quote": text, "origin": "user_report", "kind": "context"})
            self.assertEqual(narrated, expected)
            self.assertFalse(verbatim)
        text, verbatim = source_based_narrative({"quote": 'My friend said "I finished".', "origin": "user_report", "kind": "context"})
        self.assertTrue(verbatim)
        self.assertIn('My friend said "I finished".', text)
        text, _ = source_based_narrative({"quote": "Set i=0.", "origin": "user_report", "kind": "context"})
        self.assertEqual(text, "Set i=0.")
        text, verbatim = source_based_narrative({"quote": "Keep the literal 'I'.", "origin": "user_report", "kind": "constraint"})
        self.assertTrue(verbatim)
        self.assertIn("'I'", text)

    def test_gender_is_not_invented_for_a_user_report(self):
        fact = {"quote": "I completed the exercises.", "timestamps": [], "kind": "progress"}
        self.assertFalse(technical_claim_supported({"text": "She completed the exercises."}, [fact]))
        self.assertTrue(technical_claim_supported({"text": "The user completed the exercises."}, [fact]))
        self.assertFalse(technical_claim_supported({"text": "The app has been completed with CSV import."},
            [{"quote": "应用已完成 CSV 导入。", "timestamps": [], "kind": "progress"}]))
        self.assertFalse(technical_claim_supported({"text": "用户遇到 CSV 导入的问题。"},
            [{"quote": "应用已完成 CSV 导入。", "timestamps": [], "kind": "progress"}]))

    def test_rejected_ai_accomplishment_uses_attributed_source_not_fake_history(self):
        fact = {"id": "F1", "quote": "You could deploy a service next.", "kind": "ai_suggestion",
                "origin": "assistant_suggestion", "theme": "Service", "timestamps": ["2026-01-01"], "source_ids": ["s"]}
        with patch("memory_pipeline.chat_json", side_effect=[
                {"clauses": [{"fact_id": "F1", "text": "The user completed the service deployment."}]},
                {"themes": [{"heading": "Service", "fact_ids": ["F1"]}]}]):
            sections, notes = synthesize([fact], "Service history", "English", "local", lambda _: None)
        document = render_document(sections)
        self.assertNotIn("The user completed", document)
        self.assertIn("not confirmed as completed", document)
        self.assertTrue(notes)

    def test_output_language_follows_query_not_unreliable_model_language_field(self):
        from retrieval import expand_query
        with patch("retrieval.chat_json", return_value={"english_terms": ["piano"], "chinese_terms": ["钢琴"], "language": "English", "broad": False}):
            self.assertEqual(expand_query("整理钢琴练习", "local")["language"], "Chinese")
            self.assertEqual(expand_query("用英文整理钢琴练习", "local")["language"], "English")

    def test_connected_paragraphs_and_edited_exports_preserve_graph(self):
        original = source()
        fact = {"id": "F1", "quote": original.excerpt, "kind": "progress", "origin": "user_report", "theme": "Python",
                "source_ids": [original.source_id], "timestamps": [original.message_time]}
        sections = [{"heading": "Project development", "paragraphs": [{"sentences": [
            {"text": "The user finished a small Python script.", "fact_ids": ["F1"], "origin": "user_report"},
            {"text": "This work is recorded in the January conversation.", "fact_ids": ["F1"], "origin": "user_report"}]}]}]
        draft = render_document(sections)
        self.assertIn("[F1] This work", draft)
        self.assertNotIn("\n- ", draft)
        result = {"document": draft, "facts": [fact], "sources": {original.source_id: asdict(original)}, "sections": sections,
                  "validation": {"edited_document_verified": False}}
        edited = "# Edited project history\n\nMy reviewed paragraph. [F1]\n"
        exported = json.loads(export_memory_json(result, edited))
        self.assertEqual(exported["document"], edited)
        self.assertTrue(exported["edited"])
        self.assertEqual(exported["sources"], result["sources"])
        markdown = export_memory_markdown(result, edited).decode()
        self.assertTrue(markdown.startswith(edited))
        self.assertIn("not automatically reverified", markdown)
        self.assertIn("F1", markdown)
        self.assertNotIn("![", safe_preview("![remote](https://example.invalid/a) <img src=x>"))


if __name__ == "__main__":
    unittest.main()
