"""Memory Scout: local sources, reviewed documents and persistent extraction drafts."""
import sqlite3
from pathlib import Path

import streamlit as st

from workspace import Workspace, WorkspaceError
from workspace_ui import activity_bar, begin_extraction, explorer, library, sources, history, inspector, workspace_tools
from extraction_view import render as extraction

st.set_page_config(page_title="Memory Scout — Workspace", page_icon="▤", layout="wide", initial_sidebar_state="collapsed")
st.html((Path(__file__).parent / "workspace.css").read_text())
st.html("<script>" + (Path(__file__).parent / "workspace_events.js").read_text() + "</script>", unsafe_allow_javascript=True)
try:
    workspace = Workspace()
    with st.container(key="workspace_header"):
        a, action, b = st.columns([7, 1.5, 1.5])
        a.markdown('**Memory Scout**　<span class="workspace-subtitle">/　Personal AI Memory Workspace</span>', unsafe_allow_html=True)
        action.button("New extraction", key="new_extraction", width="stretch", on_click=begin_extraction,
                      type="primary" if st.session_state.get("navigation", "Overview") == "Overview" else "secondary")
        show_inspector = b.toggle("Inspector", value=True, key="show_inspector")
    if st.session_state.get("workspace_notice"):
        st.success(st.session_state.pop("workspace_notice"))
    with st.container(key="workspace"):
        panels = st.columns([0.22, 1.2, 4.4, 1.5] if show_inspector else [0.22, 1.2, 5.9], gap=None)
        with panels[0], st.container(key="activity_bar"):
            activity_bar()
        with panels[1], st.container(key="explorer"):
            explorer(workspace)
        with panels[2], st.container(key="document_workspace"):
            navigation = st.session_state.get("navigation", "Overview")
            if navigation == "Memory Library":
                library(workspace)
            elif navigation == "Sources":
                sources(workspace)
            elif navigation == "Extraction History":
                history(workspace)
            else:
                extraction(workspace, workspace_tools)
        if show_inspector:
            with panels[3], st.container(key="inspector"):
                inspector(workspace)
    with st.container(key="workspace_status"):
        st.caption("LOCAL WORKSPACE　 |　SQLite　 |　" + st.session_state.get("navigation", "Overview") + "　 |　Local inference only")
except WorkspaceError as error:
    st.error(str(error))
except (sqlite3.Error, OSError):
    # Do not log database errors/paths that might contain private data.
    st.error("Local workspace storage is unavailable. Check free disk space and workspace permissions, then reopen the app. No cloud fallback is used.")
