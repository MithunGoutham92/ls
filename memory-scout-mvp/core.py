"""ChatGPT export parsing and evidence-preserving, extractive review records.

No files are written by this module. The model selects IDs; the application,
not the model, supplies every quotation and the initial record's wording.
"""
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import html
import re

MAX_FILE_BYTES = 20 * 1024 * 1024
BATCH_BYTES = 6000
MAX_FRAGMENTS = 120
MAX_BATCHES = 20
MAX_IMPORT_EXCERPTS = 100000
MAX_TEXT_CHARS = 100000
CATEGORIES = ("Progress", "Problem", "Goal", "Question", "AI response", "Saved memory", "Other")


class InputError(ValueError):
    pass


@dataclass(frozen=True)
class Source:
    source_id: str
    conversation_id: str | None
    conversation_title: str
    node_id: str | None
    message_id: str | None
    role: str
    message_time: str | None
    excerpt: str
    message_text: str
    platform: str = "ChatGPT"
    source_type: str = "conversation"
    source_filename: str | None = None
    record_id: str | None = None
    record_path: str | None = None
    memory_path: str | None = None
    evidence_references: list[dict] = field(default_factory=list)

    def model_data(self):
        return {"source_id": self.source_id, "conversation": self.conversation_title[:200],
                "platform": self.platform, "source_type": self.source_type,
                "role": self.role, "text": self.excerpt}


@dataclass
class ImportResult:
    sources: list[Source]
    conversations: int
    messages: int
    notes: list[str]


@dataclass
class Plan:
    batches: list[list[Source]]
    eligible_count: int
    selected_count: int
    selected_characters: int

    @property
    def skipped(self):
        return self.eligible_count - self.selected_count


def _timestamp(value):
    try:
        if isinstance(value, bool) or value is None:
            return None
        if isinstance(value, (int, float)):
            dt = datetime.fromtimestamp(value, timezone.utc)
        elif isinstance(value, str):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                # Preserve missing timezone/date-only precision rather than
                # inventing a UTC offset or time of day.
                return value if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value) else dt.isoformat()
        else:
            return None
        return dt.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        return None


def _fragments(text):
    # Retain exact source substrings, including code; do not rephrase questions.
    parts = re.split(r"(?<=[.!?])\s+|(?<=[。！？])\s*|\n\s*\n", text)
    for part in parts:
        part = part.strip()
        start = 0
        while start < len(part):
            # Leave room for escaped control characters and source metadata in
            # the 6,000-byte serialized model-input budget.
            end = min(len(part), start + 700)
            if end < len(part):
                boundary = part.rfind(" ", start, end)
                if boundary > start + 350:
                    end = boundary
            yield part[start:end].strip()
            start = end
            while start < len(part) and part[start].isspace():
                start += 1


def parse_export(raw: bytes) -> ImportResult:
    if len(raw) > MAX_FILE_BYTES:
        raise InputError("This version accepts files up to 20 MB. Export a smaller set first.")
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError, RecursionError) as error:
        raise InputError("Could not read UTF-8 JSON. Please choose ChatGPT's conversations.json.") from error
    if not isinstance(data, list):
        raise InputError("Expected ChatGPT conversations.json: a list of conversations with a mapping tree.")
    sources, notes, messages, conversations, off_branch, unsupported = [], [], 0, 0, 0, 0
    for ci, conversation in enumerate(data, 1):
        if not isinstance(conversation, dict) or not isinstance(conversation.get("mapping"), dict):
            raise InputError(f"Conversation {ci} has no valid ChatGPT mapping tree.")
        mapping = conversation["mapping"]
        if not mapping:
            continue
        if any(not isinstance(node, dict) for node in mapping.values()):
            raise InputError(f"Conversation {ci} has an invalid tree node.")
        if any(node.get("parent") is not None and not isinstance(node["parent"], str)
               for node in mapping.values()):
            raise InputError(f"Conversation {ci} has an invalid parent ID.")
        leaf = conversation.get("current_node")
        if leaf is not None and not isinstance(leaf, str):
            raise InputError(f"Conversation {ci} has an invalid current_node ID.")
        if leaf not in mapping:
            parents = {node.get("parent") for node in mapping.values()}
            leaves = [key for key in mapping if key not in parents]
            if not leaves:
                raise InputError(f"Conversation {ci} has no usable branch (the tree may contain a cycle).")
            def order(key):
                message = mapping[key].get("message") or {}
                value = message.get("create_time") if isinstance(message, dict) else None
                return (_timestamp(value) or "", list(mapping).index(key))
            leaf = max(leaves, key=order)
            notes.append(f"Conversation {ci}: current_node was missing; selected the latest available leaf.")
        path, visited = [], set()
        while leaf is not None:
            if leaf in visited:
                raise InputError(f"Conversation {ci} contains a cycle in its active branch.")
            if leaf not in mapping:
                notes.append(f"Conversation {ci}: a parent was missing; only the available branch was read.")
                break
            visited.add(leaf)
            path.append((leaf, mapping[leaf]))
            leaf = mapping[leaf].get("parent")
            if leaf is not None and not isinstance(leaf, str):
                raise InputError(f"Conversation {ci} has an invalid parent ID.")
        off_branch += sum(bool(node.get("message")) for key, node in mapping.items() if key not in visited)
        conversations += 1
        for mi, (node_id, node) in enumerate(reversed(path), 1):
            message = node.get("message")
            if not isinstance(message, dict):
                continue
            content = message.get("content") or {}
            parts = content.get("parts", []) if isinstance(content, dict) else []
            if not isinstance(parts, list):
                parts = []
            texts = [part for part in parts if isinstance(part, str)]
            unsupported += sum(not isinstance(part, str) for part in parts)
            text = "\n".join(texts).strip()
            if not text:
                unsupported += 1
                continue
            if len(text) > MAX_TEXT_CHARS:
                notes.append(f"Conversation {ci}, message {mi}: skipped text exceeding the {MAX_TEXT_CHARS:,}-character per-record safety limit.")
                continue
            messages += 1
            author = message.get("author") or {}
            role = str(author.get("role", "unknown")) if isinstance(author, dict) else "unknown"
            for si, excerpt in enumerate(_fragments(text), 1):
                if len(sources) >= MAX_IMPORT_EXCERPTS:
                    raise InputError("Too many source excerpts (100,000 maximum). Use a smaller export; no partial file was imported.")
                sources.append(Source(
                    f"C{ci}-M{mi}-S{si}", conversation.get("id") or conversation.get("conversation_id"),
                    str(conversation.get("title") or "Untitled conversation"), str(node_id),
                    message.get("id"), role, _timestamp(message.get("create_time")),
                    excerpt, text, record_id=message.get("id"),
                    record_path=f"/{ci - 1}/mapping/{str(node_id).replace('~', '~0').replace('/', '~1')}/message"))
    if off_branch:
        notes.append(f"Skipped {off_branch} off-branch messages. Branches were not concatenated.")
    if unsupported:
        notes.append(f"Skipped {unsupported} empty/non-text messages or content parts. Images and audio are not supported.")
    other_roles = sum(source.role not in ("user", "assistant") for source in sources)
    if other_roles:
        notes.append(f"Retained {other_roles} system/tool/other excerpts as metadata; they are not sent for extraction.")
    return ImportResult(sources, conversations, messages, notes)


def make_plan(sources, character_limit=16000) -> Plan:
    """Legacy excerpt-review helper; the app now uses full-corpus retrieval.py."""
    eligible = [s for s in sources if s.role in ("user", "assistant", "saved_memory")]
    batches, batch, batch_size, characters, count = [], [], 0, 0, 0
    for source in eligible:
        cost = len(json.dumps(source.model_data(), ensure_ascii=False).encode("utf-8"))
        if count >= MAX_FRAGMENTS or characters + len(source.excerpt) > character_limit:
            break
        if batch and batch_size + cost > BATCH_BYTES:
            batches.append(batch)
            batch, batch_size = [], 0
        if len(batches) >= MAX_BATCHES:
            break
        batch.append(source)
        batch_size += cost
        characters += len(source.excerpt)
        count += 1
    if batch:
        batches.append(batch)
    return Plan(batches, len(eligible), count, characters)


def records_from_selections(answer, batch):
    """Reject unknown IDs. Never use a generated quotation or narrative claim."""
    if not isinstance(answer, dict) or not isinstance(answer.get("selections"), list):
        raise ValueError("The model did not return the expected selection list.")
    lookup = {s.source_id: s for s in batch}
    records, rejected, seen = [], 0, set()
    for item in answer["selections"]:
        if (not isinstance(item, dict) or not isinstance(item.get("source_id"), str)
                or item["source_id"] not in lookup or item.get("category") not in CATEGORIES
                or ("relevant" in item and not isinstance(item["relevant"], bool))):
            rejected += 1
            continue
        if item.get("relevant") is False:
            continue
        source = lookup[item["source_id"]]
        if source.source_id in seen:
            continue
        seen.add(source.source_id)
        category = item["category"]
        if source.source_type == "saved_memory":
            category = "Saved memory"
        elif source.role == "assistant":
            category = "AI response"
        elif "?" in source.excerpt or "？" in source.excerpt:
            category = "Question"
        records.append({"id": source.source_id, "content": source.excerpt,
                        "category": category, "speaker": source.role,
                        "platform": source.platform, "source_type": source.source_type,
                        "message_time": source.message_time, "sources": [asdict(source)],
                        "edited": False})
    return records, rejected


def apply_review(records, changes):
    result = []
    for record in records:
        change = changes.get(record["id"], {})
        if change.get("remove"):
            continue
        content = str(change.get("content", record["content"])).strip()
        if not content:
            raise InputError("A kept record is empty. Enter content or mark it for removal.")
        copy = dict(record)
        copy["content"] = content
        # Authorship, original quotations and timestamps remain immutable.
        copy["edited"] = record["edited"] or content != record["content"]
        result.append(copy)
    return result


def export_json(records, request, model):
    return json.dumps({"format": "memory-scout-v1", "request": request, "model": model,
                       "time_note": "message_time is source metadata: message creation time or saved-memory update time, not an inferred event date. Missing timezone information is not inferred.",
                       "records": records}, ensure_ascii=False, indent=2).encode("utf-8")


def _md_text(value):
    # Export imported text as text, not executable HTML, images or links.
    return re.sub(r"([\\`*_{}\[\]()#+.!|>~-])", r"\\\1", html.escape(str(value), quote=False))


def export_markdown(records, request):
    lines = ["# Memory Scout", "", "## Extraction request", "", _md_text(request), "",
             "Source timestamps are message creation or saved-memory update times, not inferred event dates.", ""]
    for i, record in enumerate(records, 1):
        lines += [f"## {i}. {record['category']}", "", _md_text(record["content"]), "",
                  f"Speaker: {record['speaker']} · Edited: {record['edited']}",
                  f"Source timestamp: {record['message_time'] or 'Not available'}", "", "### Sources", ""]
        for source in record["sources"]:
            lines += [f"Platform: {_md_text(source.get('platform'))}",
                      f"Source type: {_md_text(source.get('source_type'))}",
                      f"Source file: {_md_text(source.get('source_filename'))}",
                      f"Original record ID: {_md_text(source.get('record_id'))}",
                      f"Record location: {_md_text(source.get('record_path'))}",
                      f"Memory path: {_md_text(source.get('memory_path'))}",
                      f"Conversation / memory: {_md_text(source['conversation_title'])}",
                      f"Source ID: {_md_text(source['source_id'])}",
                      f"Conversation / memory ID: {_md_text(source['conversation_id'])}",
                      f"Node ID: {_md_text(source['node_id'])} · Message ID: {_md_text(source['message_id'])}",
                      f"Original speaker: {_md_text(source['role'])}", "", "Original excerpt:", ""]
            if source.get("source_type") == "saved_memory":
                lines += ["AI-generated context; not a verified user statement.", ""]
            lines += ["> " + _md_text(line) for line in source["excerpt"].splitlines()]
            lines += ["", "Original full message:", ""]
            lines += ["> " + _md_text(line) for line in source["message_text"].splitlines()]
            for reference in source.get("evidence_references", []):
                lines += ["", "Evidence reference: " + _md_text(json.dumps(reference, ensure_ascii=False))]
            lines.append("")
    if not records:
        lines += ["No records retained.", ""]
    return "\n".join(lines).encode("utf-8")
