"""Shared developer-workspace disclosure with a persistent configuration summary."""
import streamlit as st


def collapsible_section(title, key, *, expanded=False):
    """Return native content and summary slots; only the content collapses.

    The title is the single disclosure row. Status remains readable when closed,
    while Streamlit handles keyboard access, focus and the disclosure triangle.
    """
    with st.container(key="workflow_section_" + key):
        content = st.expander(title, expanded=expanded)
        summary = st.empty()
    return content, summary
