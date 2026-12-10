"""Real Ollama + Streamlit document workflow; fictional data only, no model mocks."""
from pathlib import Path
import re
import sys
import os
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
# Fictional verification never opens the user workspace.
_test_workspace = tempfile.TemporaryDirectory(prefix="memory-scout-live-")
os.environ["MEMORY_SCOUT_HOME"] = _test_workspace.name

from streamlit.testing.v1 import AppTest
from streamlit.runtime.media_file_manager import MediaFileManager
from live_helpers import button, clean, assert_grounded, capture_downloads, verify_edit_export

with capture_downloads() as downloads:
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=300).run()
    button(app, "Load sample data").click().run()
    clean(app)
    dataset = app.session_state["dataset"]
    assert len(dataset.sources) > 120
    button(app, "Extract information").click().run(timeout=300)
    clean(app)
    result = app.session_state["memory_result"]
    assert_grounded(result, dataset)
    assert result["retrieval"]["searched_excerpts"] == len(dataset.sources)
    assert result["document"] and len(result["document"]) > 700
    assert any(len(p["sentences"]) >= 2 for s in result["sections"] for p in s["paragraphs"])
    claims = [c for s in result["sections"] for p in s["paragraphs"] for c in p["sentences"]]
    assert sum(c.get("verbatim_fallback", False) for c in claims) < len(claims) / 2, "Primary document should mainly be synthesized prose"
    represented = {fid for s in result["sections"] for p in s["paragraphs"] for c in p["sentences"] for fid in c["fact_ids"]}
    latest = [f for f in result["facts"] if "我已经完成函数练习" in f["quote"]]
    assert latest and all(f["id"] in represented for f in latest), "Later resolution must appear in document"
    assert any(len(f["source_ids"]) == 2 and "completed Python list" in f["quote"] for f in result["facts"])
    plain = result["document"].replace("\\", "")
    for detail in ("3.11", "SQLite", "UNIQUE", "transaction_id", "CSV", "pytest", "Docker"):
        assert detail in plain, "Missing technical detail: " + detail
    assert "sourdough" not in plain.lower()
    assert "2026-01-05" in plain and "2026-02-03" in plain
    denied = [f for f in result["facts"] if "我没有使用 Docker" in f["quote"]]
    assert denied and all(f["id"] in represented for f in denied)
    print(f"PASS full-corpus {len(dataset.sources)} searched, {len(result['facts'])} facts, {len(result['sections'])} themes")
    print("PASS later resolution, repeated progress consolidated, technical choices and non-use preserved")
    folder = Path(_test_workspace.name) / "exports"
    folder.mkdir(exist_ok=True)
    (folder / "fictional-memory-document.md").write_text(result["document"])
    verify_edit_export(app, result, downloads)
    print("PASS primary document editing/deletion + actual Markdown/JSON download bytes")
    app.text_area[0].set_value("Find my coral reef marine biology fieldwork experience.")
    button(app, "Extract information").click().run(timeout=300)
    clean(app)
    empty = app.session_state["memory_result"]
    assert empty["facts"] == [] and empty["document"] == ""
    assert any("No matching information" in i.value for i in app.info)
    print("PASS unrelated request: no fabricated document")
print("Real local document workflow passed. No personal data was read.")
