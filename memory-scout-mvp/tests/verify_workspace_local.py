"""Real Ollama + actual Streamlit + fresh SQLite workspace. Fictional data only."""
from pathlib import Path
import io
import json
import os
import sys
import tempfile
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from streamlit.testing.v1 import AppTest
from streamlit.runtime.media_file_manager import MediaFileManager
from fixtures import complete_claude_zip
from sample_history import export_bytes
from workspace import Workspace
from live_helpers import button, clean, assert_grounded


def select(app, label):
    return next(s for s in app.selectbox if s.label == label)


def check(app, label):
    next(c for c in app.checkbox if c.label == label).check().run()


with tempfile.TemporaryDirectory(prefix="memory-workspace-acceptance-") as directory:
    os.environ["MEMORY_SCOUT_HOME"] = directory
    workspace = Workspace(directory)
    captured = {}
    original = MediaFileManager.add
    def capture(manager, data, mimetype, coordinates, file_name=None, is_for_static_download=False):
        if file_name in ("memory-document.md", "memory-document.json"):
            captured[file_name] = data
        return original(manager, data, mimetype, coordinates, file_name, is_for_static_download)
    with patch.object(MediaFileManager, "add", capture):
        app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=360).run()
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("conversations.json", export_bytes())
            archive.writestr("users.json", '[{"fictional":true}]')
        app.file_uploader[0].set_value(("fictional-chatgpt.zip", stream.getvalue(), "application/zip")).run()
        button(app, "Import files").click().run()
        clean(app)
        app.file_uploader[0].set_value(("fictional-claude.zip", complete_claude_zip(), "application/zip")).run()
        button(app, "Import files").click().run()
        clean(app)
        imports = [i["id"] for i in workspace.imports()]
        app.multiselect(key="extract_source_selection").set_value(imports).run()
        button(app, "Use selected sources").click().run()
        clean(app)
        dataset = app.session_state["dataset"]
        assert len(dataset.sources) > 120
        assert dataset.source_types == {"conversation", "saved_memory"}
        print("PASS ChatGPT + Claude ZIP originals/records stored, both source types selected", flush=True)
        button(app, "Extract information").click().run(timeout=360)
        clean(app)
        result = app.session_state["memory_result"]
        assert_grounded(result, dataset)
        assert result["document"] and result["retrieval"]["searched_excerpts"] == len(dataset.sources)
        assert any(f["origin"] == "assistant_suggestion" for f in result["facts"])
        assert any(f["origin"] == "imported_memory" for f in result["facts"])
        assert not workspace.documents(), "Extraction must not automatically publish a document"
        history = workspace.history()[0]
        assert history["status"] == "completed" and history["request"] == result["request"]
        assert all(s["available"] for s in history["result"]["sources"].values())
        print(f"PASS real llama3.2 full corpus {len(dataset.sources)} searched; {len(result['facts'])} facts; draft/history saved, Library untouched", flush=True)
        reviewed = "# Reviewed fictional learning profile\n\nUser-edited introduction.\n\n" + result["document"]
        app.text_area(key="document_editor").set_value(reviewed)
        button(app, "Apply document edits & prepare downloads").click().run()
        app.text_input(key="draft_title").set_value("Fictional learning profile").run()
        button(app, "Save to Memory Library").click().run()
        clean(app)
        identifier = workspace.documents()[0]["id"]
        assert workspace.document(identifier)["content"] == reviewed
        app.text_input(key="new_item_name").set_value("Learning").run()
        button(app, "Create folder").click().run()
        parent = workspace.folders()[0]["id"]
        app.text_input(key="new_item_name").set_value("Python").run()
        select(app, "Parent folder").set_value(parent).run()
        button(app, "Create folder").click().run()
        child = next(f["id"] for f in workspace.folders() if f["parent_id"] == parent)
        select(app, "Folder location").set_value(child).run()
        latest = reviewed + "\n\nLatest user-approved fictional update.\n"
        app.text_area(key="library_editor_" + identifier).set_value(latest).run()
        button(app, "Save changes").click().run()
        clean(app)
        assert workspace.document(identifier)["current_version"] == 2
        assert workspace.document(identifier)["folder_id"] == child
        assert json.loads(captured["memory-document.json"])["document"] == latest
        assert captured["memory-document.md"].decode().startswith(latest.rstrip())
        print("PASS reviewed draft -> Library; nested folders, edit/move/version and actual JSON/Markdown payloads", flush=True)
        restarted = AppTest.from_file(str(ROOT / "app.py"), default_timeout=360).run()
        # Expand persistent hierarchy in a fresh session.
        button(restarted, "▸ Learning").click().run()
        button(restarted, "　▸ Python").click().run()
        button(restarted, "　　▤ Fictional learning profile").click().run()
        clean(restarted)
        assert restarted.text_area(key="library_editor_" + identifier).value == latest
        assert any(e.label.startswith("F1 ·") for e in restarted.expander)
        assert all(s["available"] for s in workspace.document(identifier)["evidence"]["sources"].values())
        button(restarted, "Extraction History").click().run()
        button(restarted, "Reopen draft").click().run()
        clean(restarted)
        assert restarted.session_state["memory_result"]["document"] == result["document"]
        button(restarted, "Repeat request with selected sources").click().run()
        clean(restarted)
        assert restarted.text_area(key="extraction_request").value == result["request"]
        assert set(restarted.session_state["dataset_source_ids"]) == set(imports)
        print("PASS restart: folder tree, documents, evidence, versions and history; reopen/repeat without inference", flush=True)
        button(restarted, "Create workspace backup").click().run()
        raw = restarted.session_state["workspace_backup"]
        # Exercise actual source deletion UI for both imports, preserving derived text.
        for _ in imports:
            button(restarted, "Sources").click().run()
            check(restarted, "Remove this source and its original upload files")
            button(restarted, "Delete source").click().run()
            clean(restarted)
        document = workspace.document(identifier)
        assert document["content"] == latest
        assert all(not s["available"] for s in document["evidence"]["sources"].values())
        # Reopen by tree and check Inspector warning.
        button(restarted, "　　▤ Fictional learning profile").click().run()
        assert any("Original source unavailable" in w.value for w in restarted.warning)
        button(restarted, "Overview").click().run()
        next(u for u in restarted.file_uploader if u.label == "Restore workspace backup").set_value(("workspace.zip", raw, "application/zip")).run()
        check(restarted, "Replace this workspace from the selected backup")
        button(restarted, "Restore workspace").click().run()
        clean(restarted)
        restored = Workspace(directory)
        assert len(restored.imports()) == 2
        assert restored.document(identifier)["content"] == latest
        assert all(s["available"] for s in restored.document(identifier)["evidence"]["sources"].values())
        assert len(restored.history()) == 1 and len(restored.versions(identifier)) == 2
        print("PASS source deletion keeps text/marks unavailable; actual UI backup restore recovers originals, evidence, history and versions", flush=True)
        check(restarted, "Permanently clear all workspace sources, documents, history and backups")
        button(restarted, "Clear workspace").click().run()
        clean(restarted)
        assert restored.imports() == restored.documents() == restored.folders() == restored.history() == []
        print("PASS clear workspace through UI; temporary fictional workspace removed", flush=True)
print("PASS complete real local workspace acceptance; no private data accessed.")
