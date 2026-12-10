"""Generated fictional export with relevant history AFTER 150 unrelated records."""
from datetime import datetime
import json


def conversation(identifier, title, messages):
    mapping = {"root": {"id": "root", "message": None, "parent": None, "children": []}}
    parent = "root"
    for index, (role, text, timestamp) in enumerate(messages):
        key = f"{identifier}-message-{index}"
        mapping[parent]["children"].append(key)
        mapping[key] = {"id": key, "parent": parent, "children": [], "message": {
            "id": key, "author": {"role": role}, "content": {"content_type": "text", "parts": [text]},
            "create_time": datetime.fromisoformat(timestamp.replace("Z", "+00:00")).timestamp()}}
        parent = key
    return {"id": identifier, "title": title, "mapping": mapping, "current_node": parent}


def export_bytes():
    data = [conversation(f"fictional-noise-{i}", "Fictional cooking notes", [
        ("user", f"I tried sourdough recipe number {i} and adjusted the oven temperature.", "2026-01-01T10:00:00Z")])
        for i in range(150)]
    data += [
        conversation("fictional-python-start", "Python study and local expense tracker", [
            ("user", "I completed Python list and dictionary exercises. Function return values still confuse me.", "2026-01-05T10:00:00Z"),
            ("user", "I plan to build a local expense tracker using Python 3.11 and SQLite. It must work offline without cloud accounts.", "2026-01-05T10:01:00Z"),
            ("assistant", "You could deploy the tracker with Docker and add a cloud dashboard later. This is only a suggestion.", "2026-01-05T10:02:00Z")]),
        conversation("fictional-python-update", "Python expense tracker update", [
            ("user", "I completed Python list and dictionary exercises.", "2026-01-12T10:00:00Z"),
            ("user", "The SQLite expense tracker now imports CSV files. I fixed the duplicate-row bug using a UNIQUE transaction_id constraint.", "2026-01-12T10:01:00Z"),
            ("user", "I decided to keep the tracker local and reject the cloud dashboard. Decimal rounding is still unresolved.", "2026-01-12T10:02:00Z")]),
        conversation("fictional-python-later", "Python 学习和记账项目的后续进展", [
            ("user", "我已经完成函数练习，现在能正确使用返回值了。", "2026-02-03T10:00:00Z"),
            ("user", "记账工具已完成 CSV 导入和重复交易检查，但金额的小数舍入问题还没解决。接下来想学习 pytest。", "2026-02-03T10:01:00Z"),
            ("user", "我没有使用 Docker，也没有部署云端版本。", "2026-02-03T10:02:00Z")])]
    return json.dumps(data, ensure_ascii=False).encode("utf-8")
