"""Import lifecycle shared by the Streamlit callback and offline regressions."""
from core import InputError
from importers import import_files


def clear_results(state):
    for key in list(state):
        if key.startswith("review_") or key in ("records", "result_notes", "result_request", "result_model", "confirmed",
                                               "memory_result", "document_editor", "approved_document", "draft_history_id"):
            del state[key]


def invalidate_input(state):
    clear_results(state)
    for key in ("dataset", "dataset_name", "dataset_source_ids", "import_error", "source_scope", "allow_partial"):
        state.pop(key, None)


def activate_files(state, files, name="Uploaded export"):
    # Invalidate first: a failed import must never leave sample/old results active.
    invalidate_input(state)
    try:
        state["dataset"] = import_files(files)
        state["dataset_name"] = name
    except InputError as error:
        state["import_error"] = str(error)
        return False
    return True
