"""Document upload and management for a project.

Everyone in a project can see its documents; only its managers (and admins) can upload,
re-index or delete. The backend enforces this too: the UI only hides what would be refused.
"""

from typing import Any

import streamlit as st

from ui import session, views
from ui.api_client import ApiError

ACCEPTED_TYPES = ["pdf", "docx", "txt", "md"]
REFRESH_SECONDS = 3


def _is_manager(project_id: int, user: dict[str, Any]) -> bool:
    if user["role"] == "ADMIN":
        return True
    members = session.client().list_members(project_id)
    return any(
        member["user_id"] == user["id"] and member["project_role"] == "MANAGER"
        for member in members
    )


def _choose_project() -> dict[str, Any] | None:
    projects = session.client().list_projects()
    if not projects:
        st.info("You're not in any project yet. Ask a project manager to add you.")
        return None
    return st.selectbox("Project", projects, format_func=lambda project: project["name"])


def _upload_form(project_id: int) -> None:
    with st.form("upload", clear_on_submit=True):
        files = st.file_uploader(
            "Upload documents (PDF, DOCX, TXT, Markdown)",
            type=ACCEPTED_TYPES,
            accept_multiple_files=True,
        )
        if st.form_submit_button("Upload", type="primary") and files:
            for file in files:
                _upload_one(project_id, file.name, file.getvalue())


def _upload_one(project_id: int, filename: str, content: bytes) -> None:
    try:
        session.client().upload_document(project_id, filename, content)
    except ApiError as error:
        st.error(f"{filename}: {error.message}")
    else:
        st.success(f"{filename}: uploaded, now being indexed.")


def _document_list(project_id: int, can_manage: bool) -> None:
    documents = session.client().list_documents(project_id)
    if views.any_processing(documents):
        _live_document_list(project_id, can_manage)
    else:
        _render_documents(documents, can_manage)


@st.fragment(run_every=REFRESH_SECONDS)
def _live_document_list(project_id: int, can_manage: bool) -> None:
    """Polls only while something is indexing, then hands back to the static list."""
    documents = session.client().list_documents(project_id)
    _render_documents(documents, can_manage)
    if views.any_processing(documents):
        st.caption(f"Indexing in progress. Refreshing every {REFRESH_SECONDS} seconds…")
    else:
        st.rerun(scope="app")


def _render_documents(documents: list[dict[str, Any]], can_manage: bool) -> None:
    if not documents:
        st.info("No documents in this project yet.")
        return
    st.dataframe(views.document_rows(documents), hide_index=True, use_container_width=True)
    if can_manage:
        _document_actions(documents)


def _document_actions(documents: list[dict[str, Any]]) -> None:
    with st.expander("Manage a document"):
        document = st.selectbox(
            "Document", documents, format_func=lambda doc: doc["filename"], key="manage_doc"
        )
        reindex_col, delete_col = st.columns(2)
        if reindex_col.button("Re-index", use_container_width=True):
            _run_action(lambda: session.client().reindex_document(document["id"]), "Re-indexing…")
        confirmed = delete_col.checkbox(f"Yes, delete {document['filename']}")
        if delete_col.button("Delete", disabled=not confirmed, use_container_width=True):
            _run_action(lambda: session.client().delete_document(document["id"]), "Deleted.")


def _run_action(action: Any, done_message: str) -> None:
    try:
        action()
    except ApiError as error:
        session.show_error(error)
    else:
        st.toast(done_message)
        st.rerun(scope="app")


st.title("📄 Documents")
try:
    user = session.current_user()
    project = _choose_project()
    if project is not None:
        can_manage = _is_manager(project["id"], user)
        if can_manage and project["archived_at"] is None:
            _upload_form(project["id"])
        _document_list(project["id"], can_manage)
except ApiError as error:
    session.show_error(error)
