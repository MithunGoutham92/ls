"""Local workspace repository. Standard-library SQLite, no network or model calls.

Source bodies live only in source_records. Version/history evidence stores locators,
not extra copies of the original messages; deleting a source invalidates those links.
"""
from contextlib import contextmanager
from dataclasses import asdict, replace
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import uuid
import zipfile

from core import Source
from importers import Dataset, MAX_UPLOAD_BYTES, _members

SCHEMA_VERSION = 1


class WorkspaceError(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat()


def uid():
    return uuid.uuid4().hex


def dumps(value):
    return json.dumps(value, ensure_ascii=False)


def workspace_root():
    return Path(os.environ.get("MEMORY_SCOUT_HOME", "~/.memory_scout")).expanduser().resolve()


class Workspace:
    def __init__(self, root=None):
        self.root = Path(root).expanduser().resolve() if root else workspace_root()
        # A misconfigured environment must not create private workspace data in Git.
        repository = Path(__file__).resolve().parent.parent
        if self.root == repository or repository in self.root.parents:
            raise WorkspaceError("Choose a workspace directory outside the Git repository.")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.root.chmod(0o700)
        for name in ("sources", "backups", "exports"):
            (self.root / name).mkdir(exist_ok=True, mode=0o700)
        self.path = self.root / "workspace.db"
        self._initialize()

    @contextmanager
    def db(self):
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self):
        with self.db() as db:
            db.execute("PRAGMA trusted_schema=OFF")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, SCHEMA_VERSION):
                raise WorkspaceError("This workspace was created by an unsupported application version.")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS folders (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL,
                    parent_id TEXT REFERENCES folders(id) ON DELETE RESTRICT, created_at TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS imports (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, created_at TEXT NOT NULL,
                    metadata TEXT NOT NULL, archive_files TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS source_records (
                    import_id TEXT NOT NULL REFERENCES imports(id) ON DELETE CASCADE,
                    source_id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(import_id, source_id));
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY, title TEXT NOT NULL,
                    folder_id TEXT REFERENCES folders(id) ON DELETE SET NULL,
                    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, current_version INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS versions (
                    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    number INTEGER NOT NULL, created_at TEXT NOT NULL, content TEXT NOT NULL,
                    evidence TEXT NOT NULL, note TEXT NOT NULL, PRIMARY KEY(document_id, number));
                CREATE TABLE IF NOT EXISTS extractions (
                    id TEXT PRIMARY KEY, request TEXT NOT NULL, created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL, status TEXT NOT NULL, selection TEXT NOT NULL,
                    result TEXT, error TEXT, stage TEXT);
            """)
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        self.path.chmod(0o600)

    def _name(self, name):
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 200:
            raise WorkspaceError("Enter a name between 1 and 200 characters.")
        return name.strip()

    def folders(self):
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM folders ORDER BY name COLLATE NOCASE")]

    def _check_parent(self, db, parent, folder=None):
        seen = {folder} if folder else set()
        while parent:
            if parent in seen:
                raise WorkspaceError("A folder cannot be moved inside itself or its descendants.")
            seen.add(parent)
            row = db.execute("SELECT parent_id FROM folders WHERE id=?", (parent,)).fetchone()
            if not row:
                raise WorkspaceError("The destination folder no longer exists.")
            parent = row[0]

    def create_folder(self, name, parent=None):
        parent = parent or None
        identifier = uid()
        with self.db() as db:
            self._check_parent(db, parent)
            db.execute("INSERT INTO folders VALUES(?,?,?,?)", (identifier, self._name(name), parent, now()))
        return identifier

    def update_folder(self, identifier, name, parent=None):
        parent = parent or None
        with self.db() as db:
            self._check_parent(db, parent, identifier)
            if not db.execute("UPDATE folders SET name=?,parent_id=? WHERE id=?",
                              (self._name(name), parent, identifier)).rowcount:
                raise WorkspaceError("Folder no longer exists.")

    def delete_folder(self, identifier):
        with self.db() as db:
            if db.execute("SELECT 1 FROM folders WHERE parent_id=? UNION ALL SELECT 1 FROM documents WHERE folder_id=?",
                          (identifier, identifier)).fetchone():
                raise WorkspaceError("Move or delete the contents first. Only empty folders can be deleted.")
            db.execute("DELETE FROM folders WHERE id=?", (identifier,))

    def import_dataset(self, dataset, originals=(), name="Imported sources"):
        identifier, created, saved = uid(), now(), []
        directory = self.root / "sources" / identifier
        try:
            # Only this explicit import operation retains original upload bytes.
            if originals:
                directory.mkdir(mode=0o700)
            for index, (filename, content) in enumerate(originals):
                if len(content) > MAX_UPLOAD_BYTES:
                    raise WorkspaceError("Original file exceeds the upload limit.")
                stored = f"{index:04d}.blob"  # Never use an untrusted filename as a path.
                target = directory / stored
                target.write_bytes(content)
                target.chmod(0o600)
                saved.append({"filename": filename, "stored": stored, "bytes": len(content),
                              "sha256": hashlib.sha256(content).hexdigest()})
            metadata = {key: value for key, value in asdict(dataset).items() if key != "sources"}
            with self.db() as db:
                db.execute("INSERT INTO imports VALUES(?,?,?,?,?)",
                           (identifier, self._name(name), created, dumps(metadata), dumps(saved)))
                db.executemany("INSERT INTO source_records VALUES(?,?,?)",
                    [(identifier, s.source_id, dumps(asdict(s))) for s in dataset.sources])
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        return identifier

    def imports(self):
        with self.db() as db:
            return [{**dict(row), "metadata": json.loads(row["metadata"]),
                     "archive_files": json.loads(row["archive_files"])}
                    for row in db.execute("SELECT * FROM imports ORDER BY created_at DESC")]

    def dataset(self, identifiers):
        result = Dataset()
        lookup = {r["id"]: r for r in self.imports()}
        with self.db() as db:
            for identifier in dict.fromkeys(identifiers):
                if identifier not in lookup:
                    raise WorkspaceError("One of the selected sources was deleted. Select available sources again.")
                metadata = lookup[identifier]["metadata"]
                for key in ("conversations", "messages", "memories"):
                    setattr(result, key, getattr(result, key) + metadata[key])
                for key in ("notes", "skipped_files", "filenames", "platforms"):
                    getattr(result, key).extend(metadata[key])
                for row in db.execute("SELECT payload FROM source_records WHERE import_id=? ORDER BY rowid", (identifier,)):
                    source = Source(**json.loads(row[0]))
                    references = [{**ref, "workspace_import_id": identifier,
                                   "workspace_record_id": source.source_id} for ref in source.evidence_references]
                    # Namespaced internal IDs prevent collisions across reimports.
                    result.sources.append(replace(source, source_id=f"{identifier}:{source.source_id}",
                                                  evidence_references=references))
        result.platforms = list(dict.fromkeys(result.platforms))
        return result

    def delete_source(self, identifier):
        with self.db() as db:
            db.execute("DELETE FROM imports WHERE id=?", (identifier,))
        shutil.rmtree(self.root / "sources" / identifier, ignore_errors=True)

    def reference_result(self, result):
        if not result:
            return {}
        # Store the immutable original locator/attribution without duplicating source bodies.
        result = json.loads(dumps(result))
        for source in result.get("sources", {}).values():
            source.pop("excerpt", None)
            source.pop("message_text", None)
        return result

    def resolve_result(self, result):
        result = json.loads(dumps(result or {}))
        with self.db() as db:
            for identifier, source in result.get("sources", {}).items():
                references = source.get("evidence_references", [])
                locator = next((ref for ref in references if ref.get("workspace_import_id")), None)
                row = db.execute("SELECT payload FROM source_records WHERE import_id=? AND source_id=?",
                    (locator["workspace_import_id"], locator["workspace_record_id"])).fetchone() if locator else None
                source["available"] = bool(row)
                if row:
                    original = json.loads(row[0])
                    source["excerpt"], source["message_text"] = original["excerpt"], original["message_text"]
                else:
                    source["excerpt"], source["message_text"] = "", ""
        return result

    def documents(self, query=""):
        with self.db() as db:
            # Parameterized literal substring search supports Chinese and English.
            rows = db.execute("""SELECT d.*,v.content FROM documents d JOIN versions v
                ON v.document_id=d.id AND v.number=d.current_version
                WHERE instr(lower(d.title),lower(?))>0 OR instr(lower(v.content),lower(?))>0
                ORDER BY d.updated_at DESC""", (query, query)).fetchall()
            return [dict(r) for r in rows]

    def document(self, identifier, version=None):
        with self.db() as db:
            row = db.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone()
            if not row:
                raise WorkspaceError("Document no longer exists.")
            data = dict(row)
            row = db.execute("SELECT * FROM versions WHERE document_id=? AND number=?",
                             (identifier, version or data["current_version"])).fetchone()
            if not row:
                raise WorkspaceError("Document version no longer exists.")
            data.update(dict(row))
            data["evidence"] = self.resolve_result(json.loads(data["evidence"]))
            return data

    def versions(self, identifier):
        with self.db() as db:
            return [dict(r) for r in db.execute("SELECT number,created_at,note FROM versions WHERE document_id=? ORDER BY number DESC", (identifier,))]

    def create_document(self, title, content="", folder=None, evidence=None):
        folder = folder or None
        identifier, created = uid(), now()
        with self.db() as db:
            self._check_parent(db, folder)
            db.execute("INSERT INTO documents VALUES(?,?,?,?,?,?)",
                       (identifier, self._name(title), folder, created, created, 1))
            db.execute("INSERT INTO versions VALUES(?,?,?,?,?,?)",
                       (identifier, 1, created, content, dumps(self.reference_result(evidence)), "Created"))
        return identifier

    def save_document(self, identifier, title, content, folder, evidence=None, expected_version=None, note="Edited"):
        folder = folder or None
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT current_version FROM documents WHERE id=?", (identifier,)).fetchone()
            if not old:
                raise WorkspaceError("Document no longer exists.")
            if expected_version is not None and old[0] != expected_version:
                raise WorkspaceError("This document changed in another session. Reopen it before saving.")
            self._check_parent(db, folder)
            if evidence is None:
                evidence_json = db.execute("SELECT evidence FROM versions WHERE document_id=? AND number=?", (identifier, old[0])).fetchone()[0]
            else:
                evidence_json = dumps(self.reference_result(evidence))
            created, number = now(), old[0] + 1
            db.execute("INSERT INTO versions VALUES(?,?,?,?,?,?)", (identifier, number, created, content, evidence_json, note))
            db.execute("UPDATE documents SET title=?,folder_id=?,updated_at=?,current_version=? WHERE id=?",
                       (self._name(title), folder, created, number, identifier))
        return number

    def delete_document(self, identifier):
        with self.db() as db:
            db.execute("DELETE FROM documents WHERE id=?", (identifier,))

    def start_extraction(self, request, selection):
        identifier, created = uid(), now()
        with self.db() as db:
            db.execute("INSERT INTO extractions VALUES(?,?,?,?,?,?,?,?,?)",
                (identifier, request, created, created, "running", dumps(selection), None, None, "starting"))
        return identifier

    def progress(self, identifier, stage):
        with self.db() as db:
            db.execute("UPDATE extractions SET stage=?,updated_at=? WHERE id=?", (stage, now(), identifier))

    def finish_extraction(self, identifier, result=None, error=None):
        with self.db() as db:
            db.execute("UPDATE extractions SET status=?,result=?,error=?,updated_at=? WHERE id=?",
                ("failed" if error else "completed", dumps(self.reference_result(result)) if result is not None else None,
                 error, now(), identifier))

    def history(self):
        with self.db() as db:
            return [{**dict(r), "selection": json.loads(r["selection"]),
                     "result": self.resolve_result(json.loads(r["result"])) if r["result"] else None}
                    for r in db.execute("SELECT * FROM extractions ORDER BY created_at DESC")]

    def backup(self, persist=True):
        """SQLite online snapshot and original blobs; never a raw copy of a live DB."""
        stream = io.BytesIO()
        with tempfile.TemporaryDirectory(dir=self.root) as temporary:
            snapshot = Path(temporary) / "workspace.db"
            with self.db() as source:
                destination = sqlite3.connect(snapshot)
                try:
                    source.backup(destination)
                finally:
                    destination.close()
            with zipfile.ZipFile(stream, "w", zipfile.ZIP_STORED) as archive:
                archive.writestr("manifest.json", dumps({"format": "memory-scout-workspace", "version": SCHEMA_VERSION}))
                archive.write(snapshot, "workspace.db")
                for path in (self.root / "sources").glob("*/*.blob"):
                    if path.is_symlink() or path.parent.is_symlink():
                        raise WorkspaceError("Backup refused: unexpected source link.")
                    archive.write(path, path.relative_to(self.root).as_posix())
        raw = stream.getvalue()
        if len(raw) > MAX_UPLOAD_BYTES:
            raise WorkspaceError("Workspace backup exceeds the current 100 MB restore limit.")
        from core import InputError
        try:
            list(_members("workspace.zip", raw, [0, 0]))
        except InputError:
            raise WorkspaceError("Workspace backup exceeds the restore limits (20 MB per file, 100 MB total, 1,000 entries).") from None
        if persist:
            path = self.root / "backups" / f"workspace-{uid()}.zip"
            path.write_bytes(raw)
            path.chmod(0o600)
        return raw

    def restore(self, raw):
        """Validate bounded archive + database first, then replace; preserve pre-restore backup."""
        if len(raw) > MAX_UPLOAD_BYTES:
            raise WorkspaceError("Backup exceeds the 100 MB restore limit.")
        # Reuse import safety checks without treating the SQLite file as JSON.
        from core import InputError
        try:
            list(_members("workspace.zip", raw, [0, 0]))
        except InputError as error:
            raise WorkspaceError(str(error)) from None
        with tempfile.TemporaryDirectory(dir=self.root) as temporary:
            temporary = Path(temporary)
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                    names = set(archive.namelist())
                    if not {"manifest.json", "workspace.db"} <= names:
                        raise WorkspaceError("Not a Memory Scout workspace backup.")
                    manifest = json.loads(archive.read("manifest.json"))
                    if manifest != {"format": "memory-scout-workspace", "version": SCHEMA_VERSION}:
                        raise WorkspaceError("Unsupported workspace backup format.")
                    for name in names:
                        if name in ("manifest.json", "workspace.db"):
                            continue
                        parts = Path(name).parts
                        if (len(parts) != 3 or parts[0] != "sources" or len(parts[1]) != 32
                                or any(c not in "0123456789abcdef" for c in parts[1])
                                or not parts[2].endswith(".blob") or not parts[2][:-5].isdigit()):
                            raise WorkspaceError("Backup contains an unexpected file.")
                    target = temporary / "workspace.db"
                    target.write_bytes(archive.read("workspace.db"))
                    db = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
                    try:
                        db.execute("PRAGMA trusted_schema=OFF")
                        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                            raise WorkspaceError("Backup database failed integrity checks.")
                        if db.execute("PRAGMA foreign_key_check").fetchall():
                            raise WorkspaceError("Backup database has broken references.")
                        if db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                            raise WorkspaceError("Unsupported database version.")
                        if db.execute("SELECT 1 FROM sqlite_master WHERE type IN ('view','trigger')").fetchone():
                            raise WorkspaceError("Backup database contains unsupported executable schema.")
                        # Validate expected tables/columns before accepting replacement.
                        columns = {"folders": ("id", "name", "parent_id", "created_at"),
                            "imports": ("id", "name", "created_at", "metadata", "archive_files"),
                            "source_records": ("import_id", "source_id", "payload"),
                            "documents": ("id", "title", "folder_id", "created_at", "updated_at", "current_version"),
                            "versions": ("document_id", "number", "created_at", "content", "evidence", "note"),
                            "extractions": ("id", "request", "created_at", "updated_at", "status", "selection", "result", "error", "stage")}
                        for table, expected in columns.items():
                            actual = tuple(r[1] for r in db.execute(f"PRAGMA table_info({table})"))
                            if actual != expected:
                                raise WorkspaceError("Backup schema does not match this application.")
                        for row in db.execute("SELECT id,archive_files FROM imports"):
                            for original in json.loads(row[1]):
                                name = f"sources/{row[0]}/{original['stored']}"
                                if name not in names or hashlib.sha256(archive.read(name)).hexdigest() != original["sha256"]:
                                    raise WorkspaceError("Backup is missing or has damaged original source files.")
                    finally:
                        db.close()
                    # All names are validated before writing any archive content.
                    (temporary / "sources").mkdir()
                    for name in names - {"workspace.db", "manifest.json"}:
                        path = temporary / name
                        path.parent.mkdir(exist_ok=True)
                        path.write_bytes(archive.read(name))
                        path.chmod(0o600)
            except (sqlite3.Error, ValueError, KeyError, zipfile.BadZipFile) as error:
                raise WorkspaceError("Invalid or damaged workspace backup.") from None
            self.backup()  # Retain a recoverable pre-restore snapshot, including original files.
            old_sources = temporary / "old-sources"
            (self.root / "sources").rename(old_sources)
            try:
                (temporary / "sources").rename(self.root / "sources")
                os.replace(target, self.path)
            except Exception:
                shutil.rmtree(self.root / "sources", ignore_errors=True)
                old_sources.rename(self.root / "sources")
                raise
            self.path.chmod(0o600)

    def clear(self):
        with self.db() as db:
            db.execute("PRAGMA secure_delete=ON")
            for table in ("extractions", "documents", "source_records", "imports"):
                db.execute(f"DELETE FROM {table}")
            # Leaf-first deletion respects the folder hierarchy foreign key.
            while db.execute("SELECT 1 FROM folders").fetchone():
                db.execute("DELETE FROM folders WHERE id NOT IN (SELECT parent_id FROM folders WHERE parent_id IS NOT NULL)")
        for name in ("sources", "backups", "exports"):
            shutil.rmtree(self.root / name)
            (self.root / name).mkdir(mode=0o700)


def document_json(document):
    return dumps({"format": "memory-scout-document-v1", "id": document["id"], "title": document["title"],
        "document": document["content"], "folder_id": document["folder_id"], "version": document["number"],
        "created_at": document["created_at"], "evidence": document["evidence"],
        "edited_document_verified": False}).encode()


def document_markdown(document):
    from memory_pipeline import export_memory_markdown
    if document["evidence"].get("facts"):
        result = document["evidence"]
        text = export_memory_markdown(result, document["content"]).decode()
        unavailable = [sid for sid, s in result.get("sources", {}).items() if not s.get("available", True)]
        if unavailable:
            text += "\n\nUnavailable original sources (removed from workspace): " + ", ".join(unavailable) + "\n"
        return text.encode()
    return document["content"].encode()
