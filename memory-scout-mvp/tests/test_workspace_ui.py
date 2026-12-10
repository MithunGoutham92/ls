"""Actual native UI workflows in isolated SQLite workspaces, without LLM calls."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
from streamlit.runtime.media_file_manager import MediaFileManager
from fixtures import complete_claude_zip, encoded
from sample_history import export_bytes
from workspace import Workspace
from workspace_test_support import isolated_workspace
from test_workspace import draft_for

APP = Path(__file__).resolve().parents[1] / "app.py"


def button(app, label):
    return next(b for b in app.button if b.label == label)


def select(app, label):
    return next(s for s in app.selectbox if s.label == label)


class WorkspaceUITests(unittest.TestCase):
    def setUp(self):
        self.context = isolated_workspace()
        self.root = self.context.__enter__()
        self.addCleanup(self.context.__exit__, None, None, None)
        self.model_patch = patch("extraction_view.local_models", return_value=["unit-test-model"])
        self.model_patch.start()
        self.addCleanup(self.model_patch.stop)
        self.app = AppTest.from_file(str(APP)).run()
        self.workspace = Workspace(self.root)

    def clean(self, app=None):
        app = app or self.app
        self.assertFalse(app.exception, [e.message for e in app.exception])
        self.assertFalse(app.error, [e.value for e in app.error])

    def test_create_edit_move_version_export_restart_delete(self):
        app = self.app
        app.text_input(key="new_item_name").set_value("Projects").run()
        button(app, "Create folder").click().run()
        folder = self.workspace.folders()[0]["id"]
        app.text_input(key="new_item_name").set_value("Python").run()
        select(app, "Parent folder").set_value(folder).run()
        button(app, "Create document").click().run()
        self.clean()
        identifier = self.workspace.documents()[0]["id"]
        key = "library_editor_" + identifier
        app.text_area(key=key).set_value("# Python\n\nI completed a fictional exercise.")
        next(i for i in app.text_input if i.label == "Title").set_value("Python progress")
        select(app, "Folder location").set_value("")
        downloads = {}
        original = MediaFileManager.add
        def capture(manager, data, mimetype, coordinates, file_name=None, is_for_static_download=False):
            if file_name in ("memory-document.md", "memory-document.json"):
                downloads[file_name] = data
            return original(manager, data, mimetype, coordinates, file_name, is_for_static_download)
        with patch.object(MediaFileManager, "add", capture):
            button(app, "Save changes").click().run()
        self.clean()
        doc = self.workspace.document(identifier)
        self.assertEqual(doc["title"], "Python progress")
        self.assertIsNone(doc["folder_id"])
        self.assertEqual(doc["current_version"], 2)
        self.assertEqual(json.loads(downloads["memory-document.json"])["document"], doc["content"])
        self.assertEqual(downloads["memory-document.md"].decode(), doc["content"])
        restarted = AppTest.from_file(str(APP)).run()
        button(restarted, "▤ Python progress").click().run()
        self.clean(restarted)
        self.assertEqual(restarted.text_area(key=key).value, doc["content"])
        select(restarted, "Version").set_value(1).run()
        button(restarted, "Restore version as new version").click().run()
        self.clean(restarted)
        self.assertEqual(self.workspace.document(identifier)["current_version"], 3)
        self.assertEqual(self.workspace.document(identifier)["content"], "")
        next(c for c in restarted.checkbox if c.label == "Delete this document and all its versions").check().run()
        button(restarted, "Delete document").click().run()
        self.clean(restarted)
        self.assertEqual(self.workspace.documents(), [])
        self.assertTrue(self.workspace.folders())

    def test_history_reopen_save_evidence_delete_source(self):
        app = self.app
        app.file_uploader[0].set_value(("fictional.zip", complete_claude_zip(), "application/zip")).run()
        button(app, "Import files").click().run()
        self.clean()
        dataset = app.session_state["dataset"]
        source_id = app.session_state["dataset_source_ids"][0]
        history = self.workspace.start_extraction("Fictional query", {"source_ids": [source_id]})
        self.workspace.finish_extraction(history, draft_for(dataset))
        app = AppTest.from_file(str(APP)).run()
        button(app, "Extraction History").click().run()
        button(app, "Reopen draft").click().run()
        self.clean(app)
        app.text_input(key="draft_title").set_value("Saved learning")
        button(app, "Save to Memory Library").click().run()
        self.clean(app)
        identifier = self.workspace.documents()[0]["id"]
        self.assertTrue(next(iter(self.workspace.document(identifier)["evidence"]["sources"].values()))["available"])
        self.assertTrue(any(e.label == "F1 · context" for e in app.expander))
        button(app, "Sources").click().run()
        self.clean(app)
        next(c for c in app.checkbox if c.label == "Remove this source and its original upload files").check().run()
        button(app, "Delete source").click().run()
        self.clean(app)
        button(app, "▤ Saved learning").click().run()
        self.clean(app)
        self.assertTrue(any("Original source unavailable" in w.value for w in app.warning))
        self.assertTrue(self.workspace.history()[0]["result"]["document"])

    def test_backup_restore_clear_in_actual_ui(self):
        app = self.app
        self.workspace.create_folder("Persistent")
        self.workspace.create_document("Retained", "Fictional text")
        button(app, "Create workspace backup").click().run()
        raw = app.session_state["workspace_backup"]
        self.workspace.delete_document(self.workspace.documents()[0]["id"])
        next(u for u in app.file_uploader if u.label == "Restore workspace backup").set_value(("workspace.zip", raw, "application/zip")).run()
        next(c for c in app.checkbox if c.label == "Replace this workspace from the selected backup").check().run()
        button(app, "Restore workspace").click().run()
        self.clean(app)
        self.assertEqual(self.workspace.documents()[0]["content"], "Fictional text")
        next(c for c in app.checkbox if c.label == "Permanently clear all workspace sources, documents, history and backups").check().run()
        button(app, "Clear workspace").click().run()
        self.clean(app)
        self.assertEqual(self.workspace.documents(), [])
        self.assertEqual(self.workspace.folders(), [])

    def test_tabs_unsaved_buffers_search_and_copy(self):
        a = self.workspace.create_document("Alpha", "First")
        b = self.workspace.create_document("Beta", "Second")
        app = self.app.run()
        button(app, "▤ Alpha").click().run()
        app.text_area(key="library_editor_" + a).set_value("Unsaved Alpha update").run()
        button(app, "▤ Beta").click().run()
        self.clean(app)
        button(app, "▤ Alpha").click().run()
        self.clean(app)
        self.assertEqual(app.text_area(key="library_editor_" + a).value, "Unsaved Alpha update")
        button(app, "Save as new document").click().run()
        self.clean(app)
        self.assertEqual(len(self.workspace.documents()), 3)
        next(t for t in app.text_input if t.label == "Search documents").set_value("Alpha").run()
        self.clean(app)
        self.assertFalse(any(b.label == "▤ Beta" for b in app.button))

    def test_folder_rename_move_delete_ui(self):
        a = self.workspace.create_folder("Root")
        b = self.workspace.create_folder("Child", a)
        app = self.app.run()
        select(app, "Folder").set_value(b).run()
        app.text_input(key="folder_name_" + b).set_value("Renamed")
        select(app, "Move folder to").set_value("")
        button(app, "Update folder").click().run()
        self.clean(app)
        self.assertIsNone(next(f for f in self.workspace.folders() if f["id"] == b)["parent_id"])
        next(c for c in app.checkbox if c.label == "Confirm empty folder deletion").check().run()
        button(app, "Delete folder").click().run()
        self.clean(app)
        self.assertEqual(len(self.workspace.folders()), 1)

    def test_history_compare_update_existing_document_and_failed_status(self):
        app = self.app
        button(app, "Load sample data").click().run()
        dataset = app.session_state["dataset"]
        identifiers = app.session_state["dataset_source_ids"]
        first = draft_for(dataset)
        second = {**first, "document": "# Later fictional draft\n\nA later report [F1]."}
        a = self.workspace.start_extraction("First query", {"source_ids": identifiers})
        self.workspace.finish_extraction(a, first)
        b = self.workspace.start_extraction("Later query", {"source_ids": identifiers})
        self.workspace.finish_extraction(b, second)
        failed = self.workspace.start_extraction("Failed query", {"source_ids": identifiers})
        self.workspace.finish_extraction(failed, error="fact_extraction batch 2/3: ResponseError HTTP 500")
        document = self.workspace.create_document("Existing", "Old text")
        button(app, "Extraction History").click().run()
        self.assertTrue(any("batch 2/3" in e.value for e in app.error))
        select(app, "Previous extraction").set_value(b).run()
        select(app, "Compare with extraction").set_value(a).run()
        self.clean(app)
        self.assertTrue(any("Later fictional draft" in code.value and "comparison" in code.value for code in app.code))
        button(app, "Reopen draft").click().run()
        select(app, "Update an existing document (optional)").set_value(document).run()
        app.text_input(key="draft_title").set_value("Updated document").run()
        button(app, "Save to Memory Library").click().run()
        self.clean(app)
        self.assertEqual(len(self.workspace.documents()), 1)
        self.assertEqual(self.workspace.document(document)["content"], second["document"])
        self.assertEqual(self.workspace.document(document)["current_version"], 2)

    def test_same_second_imports_remain_distinct_in_source_selection(self):
        from importers import import_files
        parsed = import_files([("fictional.json", export_bytes())])
        identifiers = [self.workspace.import_dataset(parsed, name="Same name") for _ in range(2)]
        app = self.app.run()
        options = app.multiselect(key="extract_source_selection").options
        self.assertEqual(len(set(options)), 2)
        app.multiselect(key="extract_source_selection").set_value(identifiers).run()
        button(app, "Use selected sources").click().run()
        self.clean(app)
        self.assertEqual(len(app.session_state["dataset"].sources), 2 * len(parsed.sources))


if __name__ == "__main__":
    unittest.main()
