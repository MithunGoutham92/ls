"""Bounded, in-memory ChatGPT/Claude JSON and ZIP import. No disk extraction."""
from dataclasses import dataclass, field, replace
import hashlib
import io
import json
from pathlib import PurePosixPath
import stat
import struct
import zipfile
import zlib

from core import (InputError, MAX_FILE_BYTES, MAX_IMPORT_EXCERPTS, MAX_TEXT_CHARS,
                  Source, _fragments, _timestamp, parse_export)

MAX_UPLOAD_BYTES = 100 * 1024 * 1024
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MAX_ENTRIES = 1000
MAX_RATIO = 200
MAX_RECORDS = MAX_IMPORT_EXCERPTS


@dataclass
class Dataset:
    sources: list[Source] = field(default_factory=list)
    conversations: int = 0
    messages: int = 0
    memories: int = 0
    notes: list[str] = field(default_factory=list)
    platforms: list[str] = field(default_factory=list)
    filenames: list[str] = field(default_factory=list)
    skipped_files: list[dict] = field(default_factory=list)

    @property
    def source_types(self):
        return {s.source_type for s in self.sources}


def _json(raw):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeError, ValueError, RecursionError) as error:
        raise InputError("Invalid UTF-8 JSON.") from error


def detect_format(data):
    """Names are deliberately irrelevant. Empty arrays are ambiguous."""
    if not isinstance(data, list) or not data:
        return None
    if any(isinstance(r, dict) and isinstance(r.get("mapping"), dict) for r in data):
        return "ChatGPT conversations"
    if any(isinstance(r, dict) and isinstance(r.get("chat_messages"), list) for r in data):
        return "Claude conversations"
    if any(isinstance(r, dict) and ("conversations_memory" in r or "memory_files" in r) for r in data):
        return "Claude memories"
    return None


def _safe_path(name):
    # Windows separators/drives, POSIX traversal, links and NUL names are unsafe
    # even though this importer never writes archive members to disk.
    if (not name or len(name) > 500 or "\\" in name or "\x00" in name or ":" in name
            or name.startswith("/") or any(p in (".", "..", "") for p in name.rstrip("/").split("/"))):
        raise InputError("ZIP rejected: unsafe archive path.")
    return PurePosixPath(name)


def _members(name, raw, budget):
    """Yield JSON members after validating the entire archive directory."""
    # Check entry count before ZipFile allocates Python objects for every entry.
    eocd = raw.rfind(b"PK\x05\x06", max(0, len(raw) - 65557))
    if eocd < 0 or eocd + 22 > len(raw):
        raise InputError("Corrupted or unsupported ZIP archive.")
    fields = struct.unpack_from("<4s4H2LH", raw, eocd)
    if eocd + 22 + fields[-1] != len(raw):
        raise InputError("Corrupted ZIP directory.")
    if fields[1] or fields[2] or fields[3] != fields[4]:
        raise InputError("Split ZIP archives are not supported.")
    if fields[4] > MAX_ENTRIES:
        raise InputError(f"ZIP rejected: more than {MAX_ENTRIES} entries (ZIP64 is unsupported).")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ENTRIES:
                raise InputError(f"ZIP rejected: more than {MAX_ENTRIES} entries.")
            budget[1] += len(infos)
            if budget[1] > MAX_ENTRIES:
                raise InputError("Import exceeds the combined 1,000-entry limit.")
            total, seen = 0, set()
            for info in infos:
                _safe_path(info.orig_filename)
                if info.filename in seen:
                    raise InputError("ZIP rejected: duplicate member paths.")
                seen.add(info.filename)
                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)):
                    raise InputError("ZIP rejected: links and special files are unsupported.")
                if info.flag_bits & 1:
                    raise InputError("ZIP rejected: encrypted entries are unsupported.")
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise InputError("ZIP rejected: only stored/deflated compression is supported.")
                if info.file_size > MAX_FILE_BYTES:
                    raise InputError("ZIP rejected: an entry exceeds the 20 MB uncompressed file limit.")
                total += info.file_size
                if total > MAX_TOTAL_BYTES:
                    raise InputError("ZIP rejected: total uncompressed size exceeds 100 MB.")
                if info.file_size > MAX_RATIO * max(1, info.compress_size):
                    raise InputError("ZIP rejected: suspicious compression ratio (over 200:1).")
            budget[0] += total
            if budget[0] > MAX_TOTAL_BYTES:
                raise InputError("Combined uncompressed import size exceeds 100 MB.")
            for info in infos:
                if info.is_dir():
                    continue
                filename = f"{name}!/{info.filename}"
                if PurePosixPath(info.filename).suffix.lower() != ".json":
                    yield filename, None, "Unsupported non-JSON attachment; not read."
                    continue
                with archive.open(info) as stream:
                    content = stream.read(MAX_FILE_BYTES + 1)
                if len(content) > MAX_FILE_BYTES or len(content) != info.file_size:
                    raise InputError("ZIP rejected: entry size does not match its declared bounded size.")
                yield filename, content, None
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, OSError, zlib.error, UnicodeError) as error:
        raise InputError("Corrupted or unsupported ZIP archive; no data from this import was kept.") from error


def _claude_conversations(data, filename, notes):
    sources = []
    for ci, conversation in enumerate(data):
        if not isinstance(conversation, dict) or not isinstance(conversation.get("chat_messages"), list):
            notes.append(f"{filename}: skipped malformed conversation record {ci}.")
            continue
        for mi, message in enumerate(conversation["chat_messages"]):
            if not isinstance(message, dict):
                notes.append(f"{filename}: skipped malformed message {ci}/{mi}.")
                continue
            blocks = message.get("content")
            visible = []
            hidden = 0
            if isinstance(blocks, list):
                for block in blocks:
                    if isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str):
                        visible.append(block["text"])
                    else:
                        hidden += 1
            # Prefer visible blocks; never append the redundant text field.
            # Hidden-only content has no visible evidence, so do NOT fall back.
            text = "\n".join(visible).strip() if visible else (
                message.get("text", "") if not blocks else "")
            if hidden:
                notes.append(f"{filename}: excluded {hidden} thinking/tool/non-text blocks at {ci}/{mi}.")
            if not isinstance(text, str) or not text.strip():
                notes.append(f"{filename}: skipped empty/non-visible message {ci}/{mi}.")
                continue
            if len(text) > MAX_TEXT_CHARS:
                notes.append(f"{filename}: skipped message {ci}/{mi}; exceeds the {MAX_TEXT_CHARS:,}-character per-record safety limit.")
                continue
            sender = message.get("sender")
            if sender not in ("human", "assistant"):
                notes.append(f"{filename}: skipped unsupported sender at {ci}/{mi}.")
                continue
            text = text.strip()
            for si, excerpt in enumerate(_fragments(text)):
                if len(sources) >= MAX_RECORDS:
                    raise InputError("Too many source excerpts; use a smaller export. No partial file was imported.")
                sources.append(Source("", conversation.get("uuid"), conversation.get("name") or "Untitled conversation",
                    None, message.get("uuid"), "user" if sender == "human" else "assistant",
                    _timestamp(message.get("created_at")), excerpt, text, platform="Claude",
                    source_filename=filename, record_id=message.get("uuid"),
                    record_path=f"/{ci}/chat_messages/{mi}"))
    return sources


def _claude_memories(data, filename, notes):
    sources = []
    for ri, record in enumerate(data):
        if not isinstance(record, dict):
            notes.append(f"{filename}: skipped malformed memory container {ri}.")
            continue
        entries = []
        context = record.get("conversations_memory")
        if isinstance(context, str):
            entries.append((context, None, None, record.get("uuid"), f"/{ri}/conversations_memory"))
        elif isinstance(context, dict) and isinstance(context.get("content"), str):
            entries.append((context["content"], context.get("updated_at"), context.get("path"), context.get("uuid"),
                            f"/{ri}/conversations_memory"))
        elif context is not None:
            notes.append(f"{filename}: unsupported conversations_memory structure at {ri}.")
        files = record.get("memory_files", [])
        if not isinstance(files, list):
            notes.append(f"{filename}: memory_files at {ri} must be an array; excluded.")
            files = []
        for fi, item in enumerate(files):
            if not isinstance(item, dict) or not isinstance(item.get("content"), str):
                notes.append(f"{filename}: skipped malformed memory file {ri}/{fi}.")
                continue
            entries.append((item["content"], item.get("updated_at"), item.get("path"), item.get("uuid"),
                            f"/{ri}/memory_files/{fi}"))
        for text, timestamp, path, record_id, location in entries:
            if not text.strip():
                notes.append(f"{filename}: skipped empty saved memory at {location}.")
                continue
            if len(text) > MAX_TEXT_CHARS:
                notes.append(f"{filename}: skipped saved memory at {location}; exceeds the {MAX_TEXT_CHARS:,}-character per-record safety limit.")
                continue
            text = text.strip()
            for excerpt in _fragments(text):
                if len(sources) >= MAX_RECORDS:
                    raise InputError("Too many saved memory excerpts; use a smaller export. No partial file was imported.")
                sources.append(Source("", record_id or path, path or "Saved conversation memory", None, None,
                    "saved_memory", _timestamp(timestamp), excerpt, text, platform="Claude",
                    source_type="saved_memory", source_filename=filename, record_id=record_id,
                    record_path=location, memory_path=path))
    return sources


def import_files(files):
    """Atomic import of (display name, bytes) pairs. Unsafe ZIPs abort everything."""
    files = list(files)
    if not files:
        raise InputError("Choose at least one JSON file or ZIP archive.")
    if len(files) > MAX_ENTRIES or sum(len(raw) for _, raw in files) > MAX_UPLOAD_BYTES:
        raise InputError("Upload selection exceeds 100 MB or 1,000 files.")
    dataset, unique, budget = Dataset(), {}, [0, 0]
    for upload_index, (upload_name, raw) in enumerate(files, 1):
        name = upload_name
        is_zip = raw.startswith(b"PK") or upload_name.lower().endswith(".zip")
        if not is_zip and len(raw) > MAX_FILE_BYTES:
            raise InputError("A JSON file exceeds the 20 MB file limit.")
        if not is_zip:
            budget[0] += len(raw)
            budget[1] += 1
            if budget[0] > MAX_TOTAL_BYTES or budget[1] > MAX_ENTRIES:
                raise InputError("Combined import exceeds 100 MB uncompressed or 1,000 entries.")
        members = _members(name, raw, budget) if is_zip else [(name, raw, None)]
        for filename, content, reason in members:
            if reason:
                dataset.skipped_files.append({"filename": filename, "reason": reason})
                continue
            try:
                data = _json(content)
                kind = detect_format(data)
                if kind is None:
                    raise InputError("Unsupported/empty JSON structure; account and Project metadata are not imported.")
                if kind == "ChatGPT conversations":
                    parsed = parse_export(content)
                    sources = [replace(s, source_filename=filename) for s in parsed.sources]
                    dataset.notes.extend(f"{filename}: {note}" for note in parsed.notes)
                elif kind == "Claude conversations":
                    sources = _claude_conversations(data, filename, dataset.notes)
                else:
                    sources = _claude_memories(data, filename, dataset.notes)
            except InputError as error:
                dataset.skipped_files.append({"filename": filename, "reason": str(error)})
                continue
            dataset.filenames.append(filename)
            if kind.split()[0] not in dataset.platforms:
                dataset.platforms.append(kind.split()[0])
            duplicates = 0
            for source in sources:
                # Optional identifiers remain absent if the export omits them.
                source = replace(source,
                    conversation_id=source.conversation_id if isinstance(source.conversation_id, str) else None,
                    conversation_title=source.conversation_title if isinstance(source.conversation_title, str) else "Untitled source",
                    message_id=source.message_id if isinstance(source.message_id, str) else None,
                    record_id=source.record_id if isinstance(source.record_id, str) else None,
                    memory_path=source.memory_path if isinstance(source.memory_path, str) else None)
                # Actual IDs win; record locations provide a fallback locator,
                # never a fabricated original ID. Identical exports deduplicate.
                identity = (source.platform, source.source_type, source.conversation_id or source.conversation_title,
                            source.record_id, source.memory_path,
                            source.record_path if not (source.record_id or
                                (source.source_type == "saved_memory" and source.memory_path)) else None,
                            source.role, source.message_time, source.excerpt, source.message_text)
                digest = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()
                reference = {"source_filename": filename, "record_id": source.record_id,
                             "record_path": source.record_path, "node_id": source.node_id,
                             "message_id": source.message_id, "upload_index": upload_index}
                if digest in unique:
                    old = unique[digest]
                    if reference not in old.evidence_references:
                        old.evidence_references.append(reference)
                    duplicates += 1
                    continue
                if len(unique) >= MAX_RECORDS:
                    raise InputError("Import exceeds the 100,000-excerpt safety limit; use a smaller export. Nothing was imported.")
                unique[digest] = replace(source, source_id="SRC-" + digest[:24], evidence_references=[reference])
            if duplicates:
                dataset.notes.append(f"{filename}: merged {duplicates} duplicate excerpts, retaining all evidence references.")
    dataset.sources = list(unique.values())
    if not dataset.sources:
        reasons = "; ".join(f"{f['filename']}: {f['reason']}" for f in dataset.skipped_files[:8])
        raise InputError("No supported text records were found. " + reasons + "; ".join(dataset.notes[:8]))
    # Count unique original records, not fragments; unknown IDs use JSON locations.
    conversations, messages, memories = set(), set(), set()
    for s in dataset.sources:
        group = (s.platform, s.conversation_id or (s.source_filename, (s.record_path or '').split('/')[1:2][0]))
        if s.source_type == "conversation":
            conversations.add(group)
            messages.add((group, s.record_id or s.record_path))
        else:
            memories.add((s.platform, s.conversation_id, s.record_path, s.message_text))
    dataset.conversations, dataset.messages, dataset.memories = len(conversations), len(messages), len(memories)
    return dataset
