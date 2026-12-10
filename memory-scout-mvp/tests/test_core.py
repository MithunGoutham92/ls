"""Offline regressions; only the bundled fictional export is read."""
from dataclasses import replace
import json
from pathlib import Path
import unittest

from core import (BATCH_BYTES, InputError, apply_review, export_json,
                  export_markdown, make_plan, parse_export, records_from_selections)

SAMPLE = Path(__file__).resolve().parents[1] / "sample_conversations.json"


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.raw = SAMPLE.read_bytes()
        self.parsed = parse_export(self.raw)

    def test_active_branch_and_metadata(self):
        self.assertEqual((self.parsed.conversations, self.parsed.messages), (3, 10))
        self.assertFalse(any("mastered decorators" in s.excerpt for s in self.parsed.sources))
        self.assertTrue(any("off-branch" in note for note in self.parsed.notes))
        self.assertTrue(all(s.message_id and s.node_id and s.conversation_id for s in self.parsed.sources))
        self.assertTrue(all(s.excerpt in s.message_text for s in self.parsed.sources))
        self.assertTrue(all(s.message_time.endswith("+00:00") for s in self.parsed.sources))

    def test_fallback_leaf_is_explicit(self):
        data = json.loads(self.raw)
        data[0].pop("current_node")
        parsed = parse_export(json.dumps(data).encode())
        self.assertTrue(any("latest available leaf" in n for n in parsed.notes))

    def test_malformed_inputs_and_cycles(self):
        for raw in (b"{}", b"not json", b'[{}]'):
            with self.subTest(raw=raw), self.assertRaises(InputError):
                parse_export(raw)
        data = json.loads(self.raw)
        leaf = data[0]["current_node"]
        data[0]["mapping"][leaf]["parent"] = leaf
        with self.assertRaises(InputError):
            parse_export(json.dumps(data).encode())
        data[0]["mapping"][leaf]["parent"] = []
        with self.assertRaises(InputError):
            parse_export(json.dumps(data).encode())

    def test_limits_are_explicit_and_batches_bounded(self):
        plan = make_plan(self.parsed.sources, 40)
        self.assertGreater(plan.skipped, 0)
        self.assertLessEqual(plan.selected_characters, 40)
        source = self.parsed.sources[0]
        sources = [replace(source, source_id=str(i), excerpt="学习" * 400) for i in range(130)]
        plan = make_plan(sources, 100000)
        self.assertGreater(plan.skipped, 0)
        self.assertLessEqual(len(plan.batches), 20)
        for batch in plan.batches:
            self.assertLessEqual(sum(len(json.dumps(s.model_data(), ensure_ascii=False).encode())
                                     for s in batch), BATCH_BYTES)

    def test_model_cannot_supply_quotes_dates_or_unknown_ids(self):
        source = next(s for s in self.parsed.sources if s.role == "user")
        records, rejected = records_from_selections({"selections": [
            {"source_id": source.source_id, "category": "Progress", "content": "invented", "date": "2099"},
            {"source_id": "nonexistent", "category": "Progress"},
            {"source_id": [], "category": "Other"}]}, [source])
        self.assertEqual(rejected, 2)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["content"], source.excerpt)
        self.assertEqual(records[0]["message_time"], source.message_time)

    def test_ai_advice_and_questions_never_become_user_progress(self):
        sources = [next(s for s in self.parsed.sources if s.role == "assistant"),
                   next(s for s in self.parsed.sources if "?" in s.excerpt)]
        records, _ = records_from_selections({"selections": [
            {"source_id": s.source_id, "category": "Progress"} for s in sources]}, sources)
        self.assertEqual([r["category"] for r in records], ["AI response", "Question"])
        self.assertEqual(records[0]["speaker"], "assistant")

    def test_edits_and_deletion_reach_both_exports_with_sources(self):
        sources = self.parsed.sources[:2]
        records, _ = records_from_selections({"selections": [
            {"source_id": s.source_id, "category": "Other"} for s in sources]}, sources)
        reviewed = apply_review(records, {records[0]["id"]: {"content": "My reviewed wording"},
                                          records[1]["id"]: {"remove": True}})
        self.assertEqual(len(reviewed), 1)
        self.assertEqual(reviewed[0]["sources"], records[0]["sources"])
        payload = json.loads(export_json(reviewed, "request", "local"))
        self.assertEqual(payload["records"][0]["content"], "My reviewed wording")
        md = export_markdown(reviewed, "request").decode()
        self.assertIn("My reviewed wording", md)
        self.assertIn(sources[0].message_id.replace("-", "\\-"), md)
        self.assertTrue(reviewed[0]["edited"])
        with self.assertRaises(InputError):
            apply_review(records, {records[0]["id"]: {"content": " "}})

    def test_markdown_treats_imported_links_as_text(self):
        output = export_markdown([], "![image](https://example.com/a) <script>x</script>").decode()
        self.assertIn(r"\!\[image\]\(", output)
        self.assertNotIn("<script>", output)

    def test_empty_selection_is_valid(self):
        self.assertEqual(records_from_selections({"selections": []}, self.parsed.sources), ([], 0))
        self.assertEqual(json.loads(export_json([], "none", "local"))["records"], [])


if __name__ == "__main__":
    unittest.main()
