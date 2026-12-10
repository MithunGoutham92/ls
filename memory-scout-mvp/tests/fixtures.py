"""Entirely fictional export fixtures. ZIP archives are built in memory."""
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def encoded(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def chatgpt():
    return (ROOT / "sample_conversations.json").read_bytes()


def claude_conversations():
    return [{"uuid": "fictional-claude-python", "name": "Fictional Python practice",
             "created_at": "2026-01-02T10:00:00Z", "chat_messages": [
        {"uuid": "fictional-human-1", "sender": "human", "created_at": "2026-01-02T10:01:00Z",
         "text": "I finished Python function exercises. I still struggle with recursion.",
         "content": [{"type": "text", "text": "I finished Python function exercises. I still struggle with recursion."}]},
        {"uuid": "fictional-assistant-1", "sender": "assistant", "created_at": "2026-01-02T10:02:00Z",
         "text": "Try decorators next.", "content": [
             {"type": "thinking", "thinking": "SECRET_THINKING_NOT_VISIBLE"},
             {"type": "text", "text": "Try decorators next."},
             {"type": "tool_use", "name": "fictional_tool", "input": {"text": "TOOL_USE_NOT_VISIBLE"}},
             {"type": "tool_result", "content": "TOOL_RESULT_NOT_A_USER_STATEMENT"}]},
        {"uuid": "fictional-human-2", "sender": "human", "created_at": "2026-01-02T10:03:00Z",
         "text": "I want to learn Python JSON parsing next.", "content": []},
        {"uuid": "fictional-hidden-only", "sender": "human", "text": "HIDDEN_ONLY_FALLBACK_MUST_NOT_LEAK",
         "content": [{"type": "tool_result", "content": "not user text"}]}]}]


def claude_memories():
    return [{"conversations_memory": "The user is learning Python and may want more practice with recursion.",
             "memory_files": [
                 {"path": "learning/python.md", "content": "AI-generated context: the user plans to study Python JSON parsing.",
                  "updated_at": "2026-01-03T09:00:00Z"},
                 {"path": "hobbies/gardening.md", "content": "AI-generated context: the user enjoys growing tomatoes."}]}]


def zip_bytes(files, compression=zipfile.ZIP_DEFLATED):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=compression) as archive:
        for filename, content in files:
            archive.writestr(filename, content)
    return buffer.getvalue()


def complete_claude_zip():
    return zip_bytes([
        ("export/history.json", encoded(claude_conversations())),
        ("export/saved-context.json", encoded(claude_memories())),
        ("export/users.json", encoded([{"uuid": "fictional-account", "email_address": "nobody@example.invalid"}])),
        ("export/projects.json", encoded([{"uuid": "fictional-project", "name": "Ignored project", "docs": []}])),
        ("export/readme.txt", b"Fictional attachment; not conversation evidence.")])
