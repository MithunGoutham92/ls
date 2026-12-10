"""Real local Claude ZIP -> synthesized document -> review/export, all scopes."""
from pathlib import Path
import sys
import os
import tempfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
# Fictional verification never opens the user workspace.
_test_workspace = tempfile.TemporaryDirectory(prefix="memory-scout-live-")
os.environ["MEMORY_SCOUT_HOME"] = _test_workspace.name

from streamlit.testing.v1 import AppTest
from fixtures import complete_claude_zip
from live_helpers import button,clean,assert_grounded,capture_downloads,verify_edit_export

with capture_downloads() as downloads:
    app=AppTest.from_file(str(ROOT/"app.py"),default_timeout=300).run()
    button(app,"Load sample data").click().run()
    app.file_uploader[0].set_value(("fictional-claude.zip",complete_claude_zip(),"application/zip")).run()
    clean(app)
    assert "dataset" not in app.session_state
    assert button(app,"Extract information").disabled
    button(app,"Import files").click().run()
    clean(app)
    dataset=app.session_state["dataset"]
    assert (dataset.conversations,dataset.messages,dataset.memories)==(1,3,3)
    assert len(dataset.skipped_files)==3
    app.text_area[0].set_value("Reconstruct Python learning progress, completed exercises, difficulties and next goals. Include relevant saved memories as unverified AI context, and AI recommendations only as suggestions.")
    for scope,expected in (("Both",{"conversation","saved_memory"}),("Saved memories only",{"saved_memory"}),("Conversations only",{"conversation"})):
        if app.radio[0].value!=scope:
            app.radio[0].set_value(scope).run()
            assert "memory_result" not in app.session_state
        button(app,"Extract information").click().run(timeout=300)
        clean(app)
        result=app.session_state["memory_result"]
        assert_grounded(result,dataset)
        assert result["document"]
        source_types={s["source_type"] for s in result["sources"].values()}
        assert source_types==expected
        assert all("tomatoes" not in f["quote"] for f in result["facts"])
        for fact in result["facts"]:
            assert "NOT_VISIBLE" not in fact["quote"] and "HIDDEN_ONLY" not in fact["quote"]
        if "saved_memory" in expected:
            assert "unverified" in result["document"].lower()
            assert any(f["origin"]=="imported_memory" for f in result["facts"])
        print(f"PASS real Claude ZIP, {scope}: {len(result['facts'])} facts, {len(result['sections'])} document themes")
        if scope=="Both":
            verify_edit_export(app,result,downloads)
            print("PASS reviewed document export, immutable provenance and explicit unverified memory attribution")
print("Complete real local Claude document workflow passed; fictional data only.")
