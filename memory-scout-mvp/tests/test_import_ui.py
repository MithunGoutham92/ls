"""Real Streamlit widget/state tests, without model inference or private files."""
from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest
from fixtures import claude_conversations, claude_memories, complete_claude_zip, encoded
from workspace_test_support import isolated_workspace

APP = Path(__file__).resolve().parents[1] / "app.py"


def button(app, label):
    return next(b for b in app.button if b.label == label)


class ImportUITests(unittest.TestCase):
    def setUp(self):
        context = isolated_workspace()
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        self.app = AppTest.from_file(str(APP), default_timeout=20).run()

    def clean(self):
        self.assertFalse(self.app.exception, [e.message for e in self.app.exception])

    def test_selection_replaces_sample_and_failed_import_disables_extraction(self):
        app = self.app
        button(app, "Load sample data").click().run()
        self.clean()
        self.assertEqual(app.session_state["dataset"].platforms, ["ChatGPT"])
        app.session_state["records"] = []
        app.session_state["result_request"] = "Old sample result"
        app.session_state["result_model"] = "unused"
        app.session_state["confirmed"] = False
        app.session_state["memory_result"] = {}
        app.session_state["document_editor"] = "Stale fictional document"
        app.file_uploader[0].set_value(("claude.zip", complete_claude_zip(), "application/zip")).run()
        self.clean()
        self.assertNotIn("dataset", app.session_state)
        self.assertNotIn("records", app.session_state)
        self.assertNotIn("memory_result", app.session_state)
        self.assertNotIn("document_editor", app.session_state)
        self.assertTrue(button(app, "Extract information").disabled)
        button(app, "Import files").click().run()
        self.clean()
        self.assertEqual(app.session_state["dataset"].platforms, ["Claude"])
        self.assertEqual(app.radio[0].value, "Both")
        self.assertEqual(app.radio[0].options, ["Both", "Conversations only", "Saved memories only"])
        app.session_state["records"] = []
        app.session_state["result_request"] = "Old scope result"
        app.session_state["result_model"] = "unused"
        app.session_state["confirmed"] = False
        app.radio[0].set_value("Saved memories only").run()
        self.clean()
        self.assertNotIn("records", app.session_state)
        app.file_uploader[0].set_value(("unsupported.json", b"{}", "application/json")).run()
        button(app, "Import files").click().run()
        self.clean()
        self.assertNotIn("dataset", app.session_state)
        self.assertTrue(button(app, "Extract information").disabled)
        self.assertTrue(app.error)
        self.assertNotIn("records", app.session_state)

    def test_multiple_json_scope_options_and_clear(self):
        app = self.app
        app.file_uploader[0].set_value([
            ("history.json", encoded(claude_conversations()), "application/json"),
            ("context.json", encoded(claude_memories()), "application/json")]).run()
        button(app, "Import files").click().run()
        self.clean()
        self.assertEqual(app.session_state["dataset"].memories, 3)
        self.assertEqual(app.radio[0].value, "Both")
        button(app, "Clear session data").click().run()
        self.clean()
        self.assertNotIn("dataset", app.session_state)
        self.assertTrue(button(app, "Extract information").disabled)
        self.assertEqual(app.file_uploader[0].value, [])

    def test_memories_only_shows_no_conversation_option(self):
        app = self.app
        app.file_uploader[0].set_value(("context.json", encoded(claude_memories()), "application/json")).run()
        button(app, "Import files").click().run()
        self.clean()
        self.assertEqual(app.radio[0].options, ["Saved memories only"])


if __name__ == "__main__":
    unittest.main()
