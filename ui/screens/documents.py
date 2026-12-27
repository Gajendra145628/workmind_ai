"""A project's documents.

Everyone in a project can see its documents; only its managers (and admins) can upload,
re-index or delete. The backend enforces this too: the UI only hides what would be refused.
"""

from typing import Any

import streamlit as st

from ui import document_widgets, session, views, widgets
from ui.api_client import ApiError

REFRESH_SECONDS = 3
ROW_WIDTHS = [4, 1.4, 1.6]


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
        hint = " Upload one, and the assistant can answer from it." if can_manage else ""
        st.info(f"No documents in this project yet.{hint}")
        return
    with widgets.list_card("documents"):
        widgets.list_heading(["Document", "Status", ""], ROW_WIDTHS)
        for document in widgets.first_page(documents, "documents"):
            _document_row(document, can_manage)
    widgets.show_more_button(documents, "documents")


def _document_row(document: dict[str, Any], can_manage: bool) -> None:
    name, status, menu = widgets.list_row(f"document_{document['id']}", ROW_WIDTHS)
    name.markdown(f"**{document['filename']}**")
    name.caption(views.document_facts(document))
    status.markdown(views.DOCUMENT_STATUS_BADGES.get(document["status"], document["status"]))
    if can_manage:
        with menu.popover("Manage", use_container_width=True):
            _document_menu(document)


def _document_menu(document: dict[str, Any]) -> None:
    document_id = document["id"]
    if st.button("Re-index", key=f"reindex_{document_id}", use_container_width=True):
        widgets.run_action(
            lambda: session.client().reindex_document(document_id), "Re-indexing the document."
        )
    confirmed = st.checkbox("Yes, delete it", key=f"confirm_delete_{document_id}")
    if st.button(
        "Delete", key=f"delete_{document_id}", disabled=not confirmed, use_container_width=True
    ):
        widgets.run_action(
            lambda: session.client().delete_document(document_id), "Document deleted."
        )


action = widgets.page_header("Documents", "The assistant answers questions from these files.")
try:
    project = widgets.project_picker()
    if project is not None:
        members = session.client().list_members(project["id"])
        can_manage = widgets.is_project_manager(session.current_user(), members)
        if can_manage and widgets.main_button(action, "Upload", ":material/upload:"):
            document_widgets.upload_documents(project["id"])
        _document_list(project["id"], can_manage)
except ApiError as error:
    session.show_error(error)
