"""Storage acceptance with fictional imports only; no inference is mocked here."""
from dataclasses import asdict
import io
import json
from pathlib import Path
import sqlite3
import unittest
import zipfile

from importers import import_files
from fixtures import complete_claude_zip
from workspace import Workspace, WorkspaceError, document_json, document_markdown
from workspace_test_support import isolated_workspace


def draft_for(dataset):
    source = dataset.sources[0]
    return {"request": "Fictional learning", "model": "synthetic-unit-fixture", "document": "# Learning\n\nA fictional report [F1].",
        "facts": [{"id": "F1", "quote": source.excerpt, "theme": "Learning", "kind": "context",
                   "origin": "user_report", "timestamps": [], "source_ids": [source.source_id]}],
        "sources": {source.source_id: asdict(source)}, "sections": [], "notes": [], "unused_fact_ids": [],
        "retrieval": {"searched_excerpts": len(dataset.sources), "corpus_excerpts": len(dataset.sources),
                      "selected_excerpts": 1, "omitted_by_context_budget": 0}, "validation": {"edited_document_verified": False}}


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.context = isolated_workspace()
        self.root = Path(self.context.__enter__())
        self.addCleanup(self.context.__exit__, None, None, None)
        self.workspace = Workspace(self.root)

    def imported(self):
        raw = complete_claude_zip()
        self.imported_raw = raw
        parsed = import_files([("fictional.zip", raw)])
        identifier = self.workspace.import_dataset(parsed, [("fictional.zip", raw)])
        return identifier, self.workspace.dataset([identifier])

    def test_folders_documents_versions_and_restart(self):
        w = self.workspace
        a = w.create_folder("Projects")
        b = w.create_folder("Python", a)
        identifier = w.create_document("Progress", "Early report", b)
        w.save_document(identifier, "Renamed", "Later progress", a, expected_version=1)
        w = Workspace(self.root)
        self.assertEqual(w.document(identifier)["content"], "Later progress")
        self.assertEqual(w.document(identifier)["folder_id"], a)
        self.assertEqual(w.document(identifier, 1)["content"], "Early report")
        self.assertEqual(len(w.versions(identifier)), 2)
        self.assertEqual(next(f for f in w.folders() if f["id"] == b)["parent_id"], a)
        w.update_folder(b, "Languages", None)
        w.delete_folder(b)
        w.delete_document(identifier)
        self.assertEqual(w.documents(), [])

    def test_folder_cycles_nonempty_deletion_and_stale_saves_rejected(self):
        w = self.workspace
        a, b = w.create_folder("A"), w.create_folder("B")
        w.update_folder(b, "B", a)
        with self.assertRaises(WorkspaceError):
            w.update_folder(a, "A", b)
        with self.assertRaises(WorkspaceError):
            w.delete_folder(a)
        d = w.create_document("Doc")
        w.save_document(d, "Doc", "First session", None, expected_version=1)
        with self.assertRaises(WorkspaceError):
            w.save_document(d, "Doc", "Stale session", None, expected_version=1)
        self.assertEqual(w.document(d)["content"], "First session")

    def test_search_literal_chinese_english_and_injection(self):
        w = self.workspace
        w.create_document("Python 学习", "I finished SQLite practice.")
        self.assertEqual(len(w.documents("学习")), 1)
        self.assertEqual(len(w.documents("SQLITE")), 1)
        self.assertEqual(w.documents("%' OR 1=1 --"), [])

    def test_import_roles_originals_and_namespaced_reimport(self):
        identifier, dataset = self.imported()
        other = self.workspace.import_dataset(import_files([("again.zip", complete_claude_zip())]))
        both = self.workspace.dataset([identifier, other])
        self.assertEqual(len({s.source_id for s in both.sources}), len(both.sources))
        self.assertEqual(dataset.memories, 3)
        self.assertEqual(dataset.messages, 3)
        self.assertIn("saved_memory", {s.role for s in dataset.sources})
        self.assertTrue(all(s.role == "saved_memory" for s in dataset.sources if s.source_type == "saved_memory"))
        original = next((self.root / "sources" / identifier).glob("*.blob"))
        self.assertEqual(original.read_bytes(), self.imported_raw)
        self.assertEqual(self.workspace.imports()[1]["archive_files"][0]["filename"], "fictional.zip")

    def test_evidence_reopens_and_source_deletion_preserves_documents_history(self):
        identifier, dataset = self.imported()
        result = draft_for(dataset)
        document = self.workspace.create_document("Profile", result["document"], evidence=result)
        extraction = self.workspace.start_extraction("Fictional request", {"source_ids": [identifier]})
        self.workspace.finish_extraction(extraction, result)
        w = Workspace(self.root)
        evidence = w.document(document)["evidence"]
        self.assertTrue(all(s["available"] for s in evidence["sources"].values()))
        self.assertEqual(next(iter(evidence["sources"].values()))["excerpt"], dataset.sources[0].excerpt)
        with w.db() as db:
            persisted = json.loads(db.execute("SELECT evidence FROM versions").fetchone()[0])
            self.assertNotIn("message_text", next(iter(persisted["sources"].values())))
        w.delete_source(identifier)
        self.assertEqual(w.document(document)["content"], result["document"])
        self.assertFalse(next(iter(w.document(document)["evidence"]["sources"].values()))["available"])
        self.assertEqual(w.history()[0]["request"], "Fictional request")
        self.assertFalse((self.root / "sources" / identifier).exists())
        self.assertIn(b"Unavailable original sources", document_markdown(w.document(document)))

    def test_history_status_request_selection_and_restart(self):
        w = self.workspace
        identifier = w.start_extraction("Exact request", {"source_ids": [], "scope": "Both", "budget": 16000})
        w.progress(identifier, "fact_extraction batch 1/2")
        self.assertEqual(Workspace(self.root).history()[0]["status"], "running")
        w.finish_extraction(identifier, error="fact_extraction: ResponseError HTTP 500")
        history = Workspace(self.root).history()[0]
        self.assertEqual(history["status"], "failed")
        self.assertEqual(history["selection"]["budget"], 16000)
        self.assertIn("HTTP 500", history["error"])

    def test_backup_restore_includes_originals_versions_evidence_history(self):
        identifier, dataset = self.imported()
        w = self.workspace
        folder = w.create_folder("Local")
        doc = w.create_document("Profile", "Initial", folder, draft_for(dataset))
        w.save_document(doc, "Profile", "Latest user edits", folder)
        history = w.start_extraction("Original request", {"source_ids": [identifier]})
        w.finish_extraction(history, draft_for(dataset))
        raw = w.backup()
        w.delete_source(identifier)
        w.delete_document(doc)
        w.restore(raw)
        self.assertEqual(w.document(doc)["content"], "Latest user edits")
        self.assertEqual(len(w.versions(doc)), 2)
        self.assertTrue(next(iter(w.document(doc)["evidence"]["sources"].values()))["available"])
        self.assertEqual(w.history()[0]["request"], "Original request")
        self.assertTrue((self.root / "sources" / identifier).exists())
        self.assertGreaterEqual(len(list((self.root / "backups").glob("*.zip"))), 2)

    def test_bad_restore_is_non_destructive(self):
        identifier = self.workspace.create_document("Keep", "Still here")
        for raw in (b"not a zip", self.unsafe_backup()):
            with self.assertRaises(WorkspaceError):
                self.workspace.restore(raw)
            self.assertEqual(self.workspace.document(identifier)["content"], "Still here")

    def unsafe_backup(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("../escape", "bad")
        return stream.getvalue()

    def test_tampered_backup_missing_original_rejected(self):
        self.imported()
        raw = self.workspace.backup(persist=False)
        stream = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw)) as old, zipfile.ZipFile(stream, "w") as new:
            for name in old.namelist():
                if not name.endswith(".blob"):
                    new.writestr(name, old.read(name))
        with self.assertRaises(WorkspaceError):
            self.workspace.restore(stream.getvalue())
        self.assertEqual(len(self.workspace.imports()), 1)

    def test_exports_latest_editor_content_and_evidence(self):
        _, dataset = self.imported()
        identifier = self.workspace.create_document("Profile", "Original", evidence=draft_for(dataset))
        doc = self.workspace.document(identifier)
        doc["content"] = "# Edited\n\nThe user's latest review."
        self.assertEqual(json.loads(document_json(doc))["document"], doc["content"])
        self.assertTrue(document_markdown(doc).startswith(doc["content"].encode()))
        self.assertTrue(json.loads(document_json(doc))["evidence"]["sources"])

    def test_clear_removes_data_history_backups_and_files(self):
        self.imported()
        folder = self.workspace.create_folder("Root")
        self.workspace.create_folder("Child", folder)
        self.workspace.create_document("Doc", folder=folder)
        self.workspace.start_extraction("Query", {"source_ids": []})
        self.workspace.backup()
        self.workspace.clear()
        for method in ("imports", "folders", "documents", "history"):
            self.assertEqual(getattr(self.workspace, method)(), [])
        for name in ("sources", "backups", "exports"):
            self.assertEqual(list((self.root / name).iterdir()), [])

    def test_workspace_inside_git_is_refused(self):
        with self.assertRaises(WorkspaceError):
            Workspace(Path(__file__).resolve().parents[1] / "private-workspace")


if __name__ == "__main__":
    unittest.main()
