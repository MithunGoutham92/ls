import io
import json
import stat
import struct
import unittest
from unittest.mock import patch
import zipfile

from core import InputError, export_json, export_markdown, make_plan, records_from_selections
from importers import import_files
from import_state import activate_files, invalidate_input
from fixtures import (chatgpt, claude_conversations, claude_memories, complete_claude_zip,
                      encoded, zip_bytes)


class ImportTests(unittest.TestCase):
    def test_chatgpt_json_detected_by_structure(self):
        dataset = import_files([("renamed-history.json", chatgpt())])
        self.assertEqual(dataset.platforms, ["ChatGPT"])
        self.assertEqual((dataset.conversations, dataset.messages, dataset.memories), (3, 10, 0))
        self.assertTrue(all(s.source_filename == "renamed-history.json" for s in dataset.sources))

    def test_chatgpt_zip_with_ignored_assets(self):
        data = zip_bytes([("folder/arbitrary.json", chatgpt()), ("image.png", b"fictional")])
        dataset = import_files([("export.zip", data)])
        self.assertEqual(dataset.messages, 10)
        self.assertEqual(len(dataset.skipped_files), 1)
        self.assertTrue(dataset.sources[0].source_filename.startswith("export.zip!/folder/"))

    def test_claude_visible_text_no_duplication_or_hidden_content(self):
        dataset = import_files([("anything.json", encoded(claude_conversations()))])
        self.assertEqual((dataset.conversations, dataset.messages), (1, 3))
        text = " ".join(s.excerpt for s in dataset.sources)
        self.assertEqual(text.count("I finished Python function exercises."), 1)
        for forbidden in ("SECRET_THINKING", "TOOL_USE_NOT_VISIBLE", "TOOL_RESULT", "HIDDEN_ONLY"):
            self.assertNotIn(forbidden, text)
        self.assertEqual({s.role for s in dataset.sources}, {"user", "assistant"})
        self.assertTrue(dataset.notes)

    def test_claude_saved_memories_keep_distinct_role_and_missing_dates(self):
        dataset = import_files([("context.json", encoded(claude_memories()))])
        self.assertEqual((dataset.conversations, dataset.messages, dataset.memories), (0, 0, 3))
        self.assertEqual(dataset.source_types, {"saved_memory"})
        self.assertTrue(all(s.role == "saved_memory" for s in dataset.sources))
        context = next(s for s in dataset.sources if s.record_path.endswith("conversations_memory"))
        self.assertIsNone(context.message_time)
        self.assertIsNone(context.record_id)
        self.assertIsNone(context.message_id)
        plan = make_plan(dataset.sources)
        self.assertEqual(plan.selected_count, len(dataset.sources))
        records, _ = records_from_selections({"selections": [
            {"source_id": s.source_id, "category": "Progress"} for s in dataset.sources]}, dataset.sources)
        self.assertTrue(all(r["category"] == "Saved memory" for r in records))

    def test_complete_claude_zip_conversations_memories_metadata(self):
        dataset = import_files([("claude.zip", complete_claude_zip())])
        self.assertEqual((dataset.conversations, dataset.messages, dataset.memories), (1, 3, 3))
        self.assertEqual(dataset.source_types, {"conversation", "saved_memory"})
        self.assertEqual(len(dataset.filenames), 2)
        self.assertEqual(len(dataset.skipped_files), 3)
        self.assertTrue(any("users.json" in item["filename"] for item in dataset.skipped_files))

    def test_multiple_json_and_platforms_together(self):
        dataset = import_files([("first.json", chatgpt()),
                                ("second.json", encoded(claude_conversations())),
                                ("third.json", encoded(claude_memories()))])
        self.assertEqual(set(dataset.platforms), {"ChatGPT", "Claude"})
        self.assertEqual((dataset.conversations, dataset.messages, dataset.memories), (4, 13, 3))
        self.assertEqual(len({s.source_id for s in dataset.sources}), len(dataset.sources))

    def test_switching_sample_invalidates_dataset_and_results(self):
        state = {}
        self.assertTrue(activate_files(state, [("sample.json", chatgpt())], "Sample"))
        state.update(records=[{"content": "old"}], confirmed=True, review_content_old="old")
        invalidate_input(state)  # Same function used by actual uploader callback.
        self.assertNotIn("dataset", state)
        self.assertNotIn("records", state)
        self.assertTrue(activate_files(state, [("new.json", encoded(claude_conversations()))]))
        self.assertEqual(state["dataset"].platforms, ["Claude"])
        self.assertFalse(activate_files(state, [("bad.json", b"{}")]))
        self.assertNotIn("dataset", state)
        self.assertIn("import_error", state)

    def test_unsupported_json_or_invalid_json(self):
        for data in (b"{}", b"[]", b"[1]", b"not JSON"):
            with self.subTest(data=data), self.assertRaises(InputError):
                import_files([("unsupported.json", data)])

    def test_corrupt_zip_and_corrupt_member_crc(self):
        with self.assertRaises(InputError):
            import_files([("corrupt.zip", b"PK-not-a-zip")])
        data = zip_bytes([("data.json", chatgpt())], zipfile.ZIP_STORED)
        damaged = data.replace(b"Python", b"Xython", 1)
        with self.assertRaises(InputError):
            import_files([("corrupt.zip", damaged)])

    def test_duplicate_records_preserve_all_evidence_references(self):
        raw = encoded(claude_conversations())
        dataset = import_files([("one.json", raw), ("two.json", raw)])
        self.assertEqual(dataset.messages, 3)
        self.assertTrue(all(len(s.evidence_references) == 2 for s in dataset.sources))
        self.assertTrue(any("duplicate" in n for n in dataset.notes))
        missing = [{"chat_messages": [{"sender": "human", "text": "I want to learn Python."}]}]
        dataset = import_files([("minimal.json", encoded(missing))])
        source = dataset.sources[0]
        self.assertIsNone(source.message_time)
        self.assertIsNone(source.record_id)
        self.assertIsNone(source.conversation_id)
        self.assertEqual(source.record_path, "/0/chat_messages/0")

    def test_saved_memory_duplicates_and_timestamp_precision(self):
        memories = claude_memories()
        memories[0]["memory_files"].append(dict(memories[0]["memory_files"][0]))
        dataset = import_files([("context.json", encoded(memories))])
        self.assertEqual(dataset.memories, 3)
        source = next(s for s in dataset.sources if s.memory_path == "learning/python.md")
        self.assertEqual(len(source.evidence_references), 2)
        history = claude_conversations()
        history[0]["chat_messages"][0]["created_at"] = "2026-01-02T10:01:00"
        history[0]["chat_messages"][1]["created_at"] = "2026-01-02"
        dataset = import_files([("history.json", encoded(history))])
        self.assertTrue(any(s.message_time == "2026-01-02T10:01:00" for s in dataset.sources))
        self.assertTrue(any(s.message_time == "2026-01-02" for s in dataset.sources))

    def test_imported_sources_verify_and_export_with_full_provenance(self):
        dataset = import_files([("claude.zip", complete_claude_zip())])
        selections = [{"source_id": s.source_id, "category": "Progress"} for s in dataset.sources]
        selections.append({"source_id": "FAKE-ID", "category": "Progress"})
        records, rejected = records_from_selections({"selections": selections}, dataset.sources)
        self.assertEqual(rejected, 1)
        self.assertEqual(len(records), len(dataset.sources))
        for record in records:
            source = record["sources"][0]
            self.assertEqual(record["content"], source["excerpt"])
            self.assertIn(source["excerpt"], source["message_text"])
            self.assertTrue(source["evidence_references"])
            self.assertTrue(source["source_filename"].startswith("claude.zip!/"))
        payload = json.loads(export_json(records, "Python", "local"))
        self.assertEqual(payload["records"], records)
        markdown = export_markdown(records, "Python").decode()
        self.assertIn("not a verified user statement", markdown)
        self.assertIn("Evidence reference:", markdown)

    def test_explicit_model_exclusion_and_invalid_boolean(self):
        dataset = import_files([("context.json", encoded(claude_memories()))])
        source = dataset.sources[0]
        records, rejected = records_from_selections({"selections": [
            {"source_id": source.source_id, "category": "Saved memory", "relevant": False},
            {"source_id": source.source_id, "category": "Saved memory", "relevant": "false"}]}, dataset.sources)
        self.assertEqual(records, [])
        self.assertEqual(rejected, 1)

    def test_oversized_text_records_are_reported(self):
        with patch("importers.MAX_TEXT_CHARS", 50):
            dataset = import_files([("history.json", encoded(claude_conversations()))])
            self.assertTrue(any("per-record safety limit" in n for n in dataset.notes))
            self.assertTrue(all(len(s.message_text) <= 50 for s in dataset.sources))
            with self.assertRaisesRegex(InputError, "per-record safety limit"):
                import_files([("context.json", encoded(claude_memories()))])
        with patch("core.MAX_TEXT_CHARS", 50):
            dataset = import_files([("history.json", chatgpt())])
            self.assertTrue(any("per-record safety limit" in n for n in dataset.notes))
            self.assertTrue(all(len(s.message_text) <= 50 for s in dataset.sources))

    def test_zip_unsafe_paths_links_encryption_compression(self):
        for path in ("../data.json", "/data.json", "C:/data.json", "x/../data.json", "x\\data.json"):
            with self.subTest(path=path), self.assertRaises(InputError):
                import_files([("unsafe.zip", zip_bytes([(path, b"[]")]))])
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            info = zipfile.ZipInfo("link.json")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(info, b"target")
        with self.assertRaises(InputError):
            import_files([("link.zip", buffer.getvalue())])
        data = bytearray(zip_bytes([("data.json", b"[]")]))
        struct.pack_into("<H", data, 6, struct.unpack_from("<H", data, 6)[0] | 1)
        central = data.index(b"PK\x01\x02")
        struct.pack_into("<H", data, central + 8, struct.unpack_from("<H", data, central + 8)[0] | 1)
        with self.assertRaisesRegex(InputError, "encrypted"):
            import_files([("encrypted.zip", bytes(data))])
        with self.assertRaisesRegex(InputError, "compression"):
            import_files([("bzip.zip", zip_bytes([("data.json", b"[]")], zipfile.ZIP_BZIP2))])

    def test_zip_size_count_ratio_limits(self):
        with self.assertRaisesRegex(InputError, "ratio"):
            import_files([("bomb.zip", zip_bytes([("large.json", b"a" * 200000)]))])
        with patch("importers.MAX_FILE_BYTES", 100), self.assertRaises(InputError):
            import_files([("large.zip", complete_claude_zip())])
        with patch("importers.MAX_TOTAL_BYTES", 100), self.assertRaises(InputError):
            import_files([("large.zip", complete_claude_zip())])
        with patch("importers.MAX_ENTRIES", 2), self.assertRaises(InputError):
            import_files([("many.zip", complete_claude_zip())])


if __name__ == "__main__":
    unittest.main()
