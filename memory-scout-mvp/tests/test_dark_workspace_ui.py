"""Contextual object actions use the original SQLite APIs in temporary workspaces."""
import unittest

import test_workspace_ui as ui
from fixtures import complete_claude_zip
from importers import import_files
from test_workspace import draft_for


class DarkWorkspaceUITests(unittest.TestCase):
    setUp = ui.WorkspaceUITests.setUp
    clean = ui.WorkspaceUITests.clean

    def test_new_extraction_exposes_request_from_document_editor(self):
        identifier = self.workspace.create_document("Fictional document", "Saved text")
        app = self.app.run()
        app.button(key="tree_doc_" + identifier).click().run()
        self.clean()
        self.assertEqual(app.session_state["navigation"], "Memory Library")
        app.button(key="new_extraction").click().run()
        self.clean()
        self.assertEqual(app.session_state["navigation"], "Overview")
        request = app.text_area(key="extraction_request")
        self.assertEqual(request.label, "Describe what you want to extract")
        request.set_value("请整理我学习 Python 的进度和接下来的目标。").run()
        self.clean()
        self.assertIn("学习 Python", app.session_state["extraction_request"])
        self.assertEqual(self.workspace.document(identifier)["content"], "Saved text")

    def test_folder_context_add_rename_move_remove(self):
        folder = self.workspace.create_folder("Root")
        app = self.app.run()
        app.text_input(key="ctx_name_" + folder).set_value("Renamed").run()
        app.button(key="ctx_update_" + folder).click().run()
        self.clean()
        self.assertEqual(self.workspace.folders()[0]["name"], "Renamed")
        app.text_input(key="ctx_child_" + folder).set_value("Nested").run()
        app.button(key="ctx_subfolder_" + folder).click().run()
        self.clean()
        child = next(f["id"] for f in self.workspace.folders() if f["parent_id"] == folder)
        app.selectbox(key="ctx_parent_" + child).set_value("").run()
        app.button(key="ctx_update_" + child).click().run()
        self.clean()
        self.assertIsNone(next(f for f in self.workspace.folders() if f["id"] == child)["parent_id"])
        app.checkbox(key="ctx_confirm_" + child).check().run()
        app.button(key="ctx_delete_" + child).click().run()
        self.clean()
        self.assertEqual(len(self.workspace.folders()), 1)

    def test_document_context_open_duplicate_and_delete(self):
        folder = self.workspace.create_folder("Folder")
        app = self.app.run()
        app.text_input(key="ctx_child_" + folder).set_value("A document").run()
        app.button(key="ctx_document_" + folder).click().run()
        self.clean()
        identifier = self.workspace.documents()[0]["id"]
        app.button(key="ctx_edit_" + identifier).click().run()
        self.clean()
        self.assertEqual(app.session_state["document_properties"], identifier)
        self.assertTrue(next(e for e in app.expander if e.label == "Document properties").proto.expanded)
        app.button(key="ctx_copy_" + identifier).click().run()
        self.clean()
        self.assertEqual(len(self.workspace.documents()), 2)
        other = next(d["id"] for d in self.workspace.documents() if d["id"] != identifier)
        app.checkbox(key="ctx_confirm_" + other).check().run()
        app.button(key="ctx_delete_" + other).click().run()
        self.clean()
        self.assertEqual(len(self.workspace.documents()), 1)

    def test_source_and_history_context_navigation_and_source_removal(self):
        parsed = import_files([("fictional.zip", complete_claude_zip())])
        identifier = self.workspace.import_dataset(parsed, name="Fictional source")
        dataset = self.workspace.dataset([identifier])
        history = self.workspace.start_extraction("Fictional extraction", {"source_ids": [identifier]})
        self.workspace.finish_extraction(history, draft_for(dataset))
        app = self.app.run()
        app.button(key="ctx_inspect_" + identifier).click().run()
        self.clean()
        self.assertEqual(app.session_state["navigation"], "Sources")
        self.assertEqual(app.selectbox(key="source_browser").value, identifier)
        app.button(key="ctx_history_" + history).click().run()
        self.clean()
        self.assertEqual(app.session_state["navigation"], "Extraction History")
        self.assertEqual(app.selectbox(key="history_browser").value, history)
        app.checkbox(key="ctx_confirm_" + identifier).check().run()
        app.button(key="ctx_delete_" + identifier).click().run()
        self.clean()
        self.assertEqual(self.workspace.imports(), [])
        self.assertEqual(len(self.workspace.history()), 1)


if __name__ == "__main__":
    unittest.main()
