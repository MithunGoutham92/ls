import unittest
from unittest.mock import patch

from archive_view import directory_text, structures
from fixtures import complete_claude_zip
from importers import import_files
from workspace import Workspace
from workspace_test_support import isolated_workspace
import test_workspace_ui as ui


class ArchiveViewTests(unittest.TestCase):
    def test_archive_structure_includes_ignored_files_without_reading_bodies(self):
        with isolated_workspace() as root:
            workspace = Workspace(root)
            raw = complete_claude_zip()
            identifier = workspace.import_dataset(import_files([("fictional.zip", raw)]), [("fictional.zip", raw)])
            with patch("zipfile.ZipFile.open", side_effect=AssertionError("Must not read a member body")):
                tree = structures(workspace, workspace.imports()[0])[0][1]
            for name in ("export/", "history.json", "saved-context.json", "users.json", "projects.json", "readme.txt"):
                self.assertIn(name, tree)
            self.assertNotIn("finished Python", tree)

    def test_empty_directories_are_preserved(self):
        tree = directory_text(["export/history.json", "export/empty/"])
        self.assertIn("empty/", tree)
        self.assertIn("history.json", tree)


class RequestSpaceUITests(unittest.TestCase):
    setUp = ui.WorkspaceUITests.setUp
    clean = ui.WorkspaceUITests.clean

    def test_fixed_extraction_entry_and_large_editor(self):
        identifier = self.workspace.create_document("A doc", "Keep content")
        app = self.app.run()
        app.button(key="tree_doc_" + identifier).click().run()
        app.button(key="explorer_new_extraction").click().run()
        self.clean()
        self.assertEqual(app.session_state["navigation"], "Overview")
        self.assertFalse(app.session_state["show_inspector"])
        request = "My project progress, problems and future plans. " * 30
        app.text_area(key="extraction_request").set_value(request).run()
        self.assertEqual(app.text_area(key="extraction_request").value, request)
        sources = next(e for e in app.expander if e.label == "02 Sources")
        self.assertFalse(sources.proto.expanded)

    def test_sources_default_to_archive_structure_with_opt_in_records(self):
        app = self.app
        raw = complete_claude_zip()
        app.file_uploader[0].set_value(("fictional.zip", raw, "application/zip")).run()
        ui.button(app, "Import files").click().run()
        ui.button(app, "Sources").click().run()
        self.clean()
        self.assertTrue(any("users.json" in code.value and "history.json" in code.value for code in app.code))
        self.assertFalse(any(t.label == "Find source records" for t in app.text_input))
        toggle = next(t for t in app.toggle if t.label == "Inspect original records")
        toggle.set_value(True).run()
        self.clean()
        self.assertTrue(any(t.label == "Find source records" for t in app.text_input))

    def test_configuration_summaries_update_with_details_collapsed(self):
        app = self.app
        ui.button(app, "Load sample data").click().run()
        self.clean()
        captions = "\n".join(c.value for c in app.caption)
        self.assertIn("Fictional sample history", captions)
        self.assertIn("1 selected imports", captions)
        self.assertIn("unit-test-model · 24,000 bytes", captions)
        self.assertFalse(next(e for e in app.expander if e.label == "02 Sources").proto.expanded)
        self.assertFalse(next(e for e in app.expander if e.label == "03 Local model").proto.expanded)
        next(n for n in app.number_input if n.label == "Model evidence context budget (UTF-8 bytes)").set_value(32000).run()
        self.clean()
        self.assertIn("unit-test-model · 32,000 bytes", "\n".join(c.value for c in app.caption))

    def test_four_parallel_native_disclosures_without_duplicate_source_title(self):
        labels = ["01 Extraction request", "02 Sources", "03 Local model", "04 Run extraction"]
        sections = [e for e in self.app.expander if e.label in labels]
        self.assertEqual([e.label for e in sections], labels)
        self.assertEqual([e.proto.expanded for e in sections], [True, False, False, True])
        self.assertNotIn("Sources & import", [e.label for e in self.app.expander])
        self.assertNotIn("Local model & processing limit", [e.label for e in self.app.expander])


if __name__ == "__main__":
    unittest.main()
