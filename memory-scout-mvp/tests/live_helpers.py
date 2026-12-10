"""Framework-level observation helpers; never replace model inference."""
from contextlib import contextmanager
import json
from unittest.mock import patch

from streamlit.runtime.media_file_manager import MediaFileManager


def button(app, label):
    return next(b for b in app.button if b.label == label)


def clean(app):
    assert not app.exception, [e.message for e in app.exception]
    assert not app.error, [e.value for e in app.error]


def assert_grounded(result, dataset):
    source_map = {s.source_id: s for s in dataset.sources}
    facts = {f["id"]: f for f in result["facts"]}
    for fact in facts.values():
        assert fact["source_ids"] and all(sid in source_map for sid in fact["source_ids"])
        assert any(fact["quote"] in source_map[sid].excerpt for sid in fact["source_ids"])
        for sid in fact["source_ids"]:
            source = source_map[sid]
            assert source.excerpt in source.message_text
            assert result["sources"][sid]["evidence_references"] == source.evidence_references
            if source.source_type == "saved_memory":
                assert fact["origin"] == "imported_memory"
            elif source.role == "assistant":
                assert fact["origin"] == "assistant_suggestion"
    for section in result["sections"]:
        for paragraph in section["paragraphs"]:
            for claim in paragraph["sentences"]:
                assert claim["fact_ids"] and all(fid in facts for fid in claim["fact_ids"])
                assert all(facts[fid]["origin"] == claim["origin"] for fid in claim["fact_ids"])
                assert all("[" + fid + "]" in result["document"] for fid in claim["fact_ids"])


@contextmanager
def capture_downloads():
    downloads = {}
    original = MediaFileManager.add
    def capture(self, path_or_data, mimetype, coordinates, file_name=None, is_for_static_download=False):
        if file_name in ("memory-scout.json", "memory-scout.md"):
            downloads[file_name] = path_or_data
        return original(self, path_or_data, mimetype, coordinates, file_name, is_for_static_download)
    with patch.object(MediaFileManager, "add", capture):
        yield downloads


def verify_edit_export(app, result, downloads):
    lines = result["document"].splitlines()
    removed = next(line for line in lines if "[F" in line)
    edited = "# Reviewed fictional memory\n\nUser-reviewed fictional context.\n\n" + "\n".join(line for line in lines if line != removed) + "\n"
    app.text_area(key="document_editor").set_value(edited)
    button(app, "Apply document edits & prepare downloads").click().run()
    clean(app)
    payload = json.loads(downloads["memory-scout.json"])
    assert payload["document"] == edited
    assert payload["edited"] and not payload["validation"]["edited_document_verified"]
    assert payload["facts"] == result["facts"] and payload["sources"] == result["sources"]
    markdown = downloads["memory-scout.md"].decode()
    assert markdown.startswith(edited.rstrip())
    assert removed not in payload["document"]
    assert removed not in markdown.split("## Evidence references")[0]
    assert len(app.get("download_button")) == 2
