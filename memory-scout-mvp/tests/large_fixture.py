"""Generated synthetic ChatGPT corpus; no private export files are read."""
from datetime import datetime, timedelta, timezone
import json

from importers import import_files


def large_dataset(total=10494, relevant=240):
    conversations = []
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for topical, count, per_chat in ((False, total - relevant, 6), (True, relevant, 10)):
        for offset in range(0, count, per_chat):
            cid = f"fictional-{'orbit' if topical else 'cooking'}-{offset:05}"
            mapping = {"root": {"id": "root", "parent": None, "children": [], "message": None}}
            parent = "root"
            for pos in range(min(per_chat, count - offset)):
                index = offset + pos
                role = "assistant" if pos % 5 == 4 else "user"
                if not topical:
                    text = f"I baked recipe {index} with rye flour and adjusted the oven temperature"
                elif role == "assistant":
                    text = "Consider cloud backup for Orbit journal as a future suggestion, not a completed user action"
                else:
                    text = (
                        f"I completed Orbit journal checklist item {index} using Python 3.11 and SQLite",
                        "It works",
                        f"I fixed Orbit journal duplicate-row issue {index} with a UNIQUE transaction_id constraint",
                        "Yes",
                        "The Orbit journal must remain offline with no account or cloud dependency",
                        f"我完成了 Orbit 日志的导入测试 {index}，接下来想增加 pytest 覆盖",
                        f"I plan to add Orbit journal test case {index} with a 64 MiB import limit",
                        "Next",
                        "Orbit journal decimal rounding remains unresolved",
                        "I have not deployed Orbit journal or adopted the suggested cloud backup",
                    )[pos]
                key = f"{cid}-message-{pos}"
                mapping[parent]["children"].append(key)
                mapping[key] = {"id": key, "parent": parent, "children": [], "message": {
                    "id": key, "author": {"role": role}, "create_time": (start + timedelta(minutes=index)).timestamp(),
                    "content": {"content_type": "text", "parts": [text]}}}
                parent = key
            conversations.append({"id": cid, "title": "Orbit journal" if topical else "Cooking notes",
                                  "mapping": mapping, "current_node": parent})
    dataset = import_files([("fictional-large-export.json", json.dumps(conversations, ensure_ascii=False).encode())])
    assert len(dataset.sources) == total
    return dataset
