"""Archive directory presentation only: never extract or display JSON bodies."""
from pathlib import PurePosixPath
import zipfile

import streamlit as st

from importers import MAX_ENTRIES, MAX_UPLOAD_BYTES, _safe_path


def directory_text(paths):
    directories = {path.rstrip("/") for path in paths if path.endswith("/")}
    tree = {}
    for path in paths:
        parts = PurePosixPath(path.rstrip("/")).parts
        current = tree
        for part in parts:
            current = current.setdefault(part, {})
    lines = []
    def visit(node, prefix="", parent=""):
        items = sorted(node.items(), key=lambda pair: (not bool(pair[1]), pair[0].casefold()))
        for index, (name, children) in enumerate(items):
            last = index == len(items) - 1
            path = parent + name
            lines.append(prefix + ("└── " if last else "├── ") + name + ("/" if children or path in directories else ""))
            visit(children, prefix + ("    " if last else "│   "), path + "/")
    visit(tree)
    return "\n".join(lines)


def structures(workspace, item):
    """Read only the retained ZIP central directory, not archive member bodies."""
    results = []
    for original in item["archive_files"]:
        directory = (workspace.root / "sources" / item["id"]).resolve()
        path = (directory / original["stored"]).resolve()
        if not path.is_relative_to(directory) or not path.is_file() or path.stat().st_size > MAX_UPLOAD_BYTES:
            results.append((original["filename"], None))
            continue
        try:
            if not zipfile.is_zipfile(path):
                results.append((original["filename"], directory_text([original["filename"]])))
                continue
            with zipfile.ZipFile(path) as archive:
                entries = archive.infolist()
                if len(entries) > MAX_ENTRIES:
                    raise ValueError("Too many entries")
                paths = []
                for entry in entries:
                    _safe_path(entry.orig_filename)
                    paths.append(entry.filename)
                results.append((original["filename"], directory_text(paths)))
        except (OSError, ValueError, zipfile.BadZipFile):
            results.append((original["filename"], None))
    if not results:
        # JSON imports and fictional samples have no retained ZIP directory.
        paths = [name.split("!/", 1)[-1] for name in item["metadata"]["filenames"]]
        results.append((item["name"], directory_text(paths)))
    return results


def render_structure(workspace, item):
    for filename, structure in structures(workspace, item):
        st.text(filename)
        if structure is None:
            st.caption("Archive directory unavailable. Parsed evidence remains accessible.")
        else:
            st.code(structure, language=None)
