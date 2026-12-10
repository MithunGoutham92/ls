"""Native tree rows and contextual UI actions over the unchanged workspace API."""
import hashlib

import streamlit as st

from import_state import invalidate_input

ICONS = {"folder": ":material/folder:", "document": ":material/description:",
         "source": ":material/database:", "history": ":material/history:"}


def row(workspace, label, kind, item, depth=0, active=False):
    """A keyboard-accessible node plus native popover, also opened by right-click."""
    identifier = item["id"]
    token = hashlib.sha256(identifier.encode()).hexdigest()[:24]
    # A restored object ID is not trusted HTML/CSS, even when normally a UUID.
    with st.container(key=f"tree_node_{kind}_{token}"):
        a, b = st.columns([12, 1], gap=None, vertical_alignment="center")
        key = {"folder": "tree_folder_", "document": "tree_doc_",
               "source": "tree_source_", "history": "tree_history_"}[kind] + identifier
        clicked = a.button(label.replace("[", "\\[").replace("]", "\\]"), key=key, width="stretch", icon=ICONS[kind],
                           type="primary" if active else "secondary", help=item.get("name", item.get("title", label)))
        with b.popover("⋯", key="object_menu_" + identifier, help="Object actions — or right-click the node", width="stretch"):
            st.caption(kind.upper())
            if kind == "folder":
                folder_menu(workspace, item)
            elif kind == "document":
                document_menu(workspace, item)
            elif kind == "source":
                source_menu(workspace, item)
            else:
                history_menu(item)
    # Only numeric depth and a hexadecimal hash enter CSS, never imported text/IDs.
    st.html(f"<style>.st-key-tree_node_{kind}_{token} {{ margin-left: {depth * 10}px; width: calc(100% - {depth * 10}px); }}</style>")
    return clicked


def folder_menu(workspace, folder):
    from workspace_ui import folder_choices, open_document
    identifier = folder["id"]
    choices = folder_choices(workspace.folders())
    name = st.text_input("Rename folder", value=folder["name"], key="ctx_name_" + identifier)
    parent = st.selectbox("Move folder under", list(choices), format_func=choices.get,
        index=list(choices).index(folder["parent_id"] or ""), key="ctx_parent_" + identifier)
    if st.button("Apply folder changes", key="ctx_update_" + identifier):
        workspace.update_folder(identifier, name, parent)
        st.rerun()
    child = st.text_input("New child name", key="ctx_child_" + identifier)
    if st.button("Add subfolder", key="ctx_subfolder_" + identifier, disabled=not child.strip()):
        workspace.create_folder(child, identifier)
        expanded = st.session_state.setdefault("expanded_folders", [])
        if identifier not in expanded:
            expanded.append(identifier)
        st.rerun()
    if st.button("Add document", key="ctx_document_" + identifier, disabled=not child.strip()):
        open_document(workspace.create_document(child, folder=identifier))
        expanded = st.session_state.setdefault("expanded_folders", [])
        if identifier not in expanded:
            expanded.append(identifier)
        st.rerun()
    confirm = st.checkbox("Confirm removing empty folder", key="ctx_confirm_" + identifier)
    if st.button("Remove folder", key="ctx_delete_" + identifier, disabled=not confirm):
        workspace.delete_folder(identifier)
        st.rerun()


def document_menu(workspace, document):
    from workspace_ui import open_document
    identifier = document["id"]
    if st.button("Edit / rename / move", key="ctx_edit_" + identifier):
        open_document(identifier)
        st.session_state.document_properties = identifier
        st.rerun()
    if st.button("Duplicate saved document", key="ctx_copy_" + identifier):
        saved = workspace.document(identifier)
        open_document(workspace.create_document(saved["title"] + " (copy)", saved["content"],
                                                saved["folder_id"], saved["evidence"]))
        st.rerun()
    confirm = st.checkbox("Confirm removing document and versions", key="ctx_confirm_" + identifier)
    if st.button("Remove document", key="ctx_delete_" + identifier, disabled=not confirm):
        workspace.delete_document(identifier)
        st.session_state.get("document_buffers", {}).pop(identifier, None)
        st.rerun()


def source_menu(workspace, source):
    identifier = source["id"]
    if st.button("Inspect imported source", key="ctx_inspect_" + identifier):
        select_source(identifier)
    st.caption("Documents remain when this source is removed; original evidence becomes unavailable.")
    confirm = st.checkbox("Confirm removing original source", key="ctx_confirm_" + identifier)
    if st.button("Remove imported source", key="ctx_delete_" + identifier, disabled=not confirm):
        workspace.delete_source(identifier)
        invalidate_input(st.session_state)
        st.session_state.pop("source_browser", None)
        st.rerun()


def select_source(identifier):
    st.session_state.source_browser = identifier
    st.session_state.inspected_import = identifier
    st.session_state.navigation = "Sources"
    st.rerun()


def history_menu(item):
    if st.button("Inspect extraction", key="ctx_history_" + item["id"]):
        select_history(item["id"])


def select_history(identifier):
    st.session_state.history_browser = identifier
    st.session_state.inspected_history = identifier
    st.session_state.navigation = "Extraction History"
    st.rerun()
