"""Explicit real bilingual retrieval and Chinese-query reconstruction checks."""
from dataclasses import replace
from pathlib import Path
import sys
import os
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Fictional verification never opens the user workspace.
_test_workspace = tempfile.TemporaryDirectory(prefix="memory-scout-live-")
os.environ["MEMORY_SCOUT_HOME"] = _test_workspace.name

from core import Source
from importers import import_files
from memory_pipeline import build_memory
from retrieval import expand_query, retrieve
from sample_history import export_bytes
from live_helpers import assert_grounded

model = "llama3.2:latest"
chinese = Source("fictional-music", "fictional-conversation", "日常练习", None,
                 "fictional-message", "user", None,
                 "我已经完成钢琴视奏练习。", "我已经完成钢琴视奏练习。")
for query, source in [
    ("My piano sight-reading practice", chinese),
    ("整理我的钢琴视奏练习", replace(chinese, conversation_title="Practice",
        excerpt="I completed piano sight-reading drills.", message_text="I completed piano sight-reading drills.")),
]:
    expansion = expand_query(query, model)
    assert retrieve([source], expansion).sources
print("PASS real bilingual expansion and cross-language lookup in both directions")

dataset = import_files([("fictional-history.json", export_bytes())])
result = build_memory(dataset.sources,
    "请用中文整理我的 Python 学习和本地记账工具的发展历程，包括已经完成的练习、技术限制、遇到的问题、后续解决情况、决定和下一步目标。不要把AI建议当成我已完成的事。",
    model)
assert_grounded(result, dataset)
assert result["document"].startswith("# 个人记忆")
assert result["retrieval"]["searched_excerpts"] == len(dataset.sources) > 120
assert any("我已经完成函数练习" in f["quote"] for f in result["facts"])
assert result["document"].count("[F") >= len(result["facts"])
assert "遇到 CSV 导入的问题" not in result["document"]
(Path(_test_workspace.name) / "exports").mkdir(exist_ok=True)
(Path(_test_workspace.name) / "exports" / "fictional-memory-zh.md").write_text(result["document"])
print(f"PASS Chinese request: {len(dataset.sources)} searched, {len(result['facts'])} facts, {len(result['sections'])} themes")
print("Source-language clauses may remain where conservative evidence-based narration is used.")
