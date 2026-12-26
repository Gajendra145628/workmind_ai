"""Uploading documents."""

from typing import Any

import streamlit as st

from ui import session, widgets
from ui.api_client import ApiError

ACCEPTED_TYPES = ["pdf", "docx", "txt", "md"]


@st.dialog("Upload documents")
def upload_documents(project_id: int) -> None:
    with widgets.api_errors_shown():
        upload_form(project_id)


def upload_form(project_id: int) -> None:
    files = st.file_uploader(
        "PDF, Word, text or Markdown; up to 20 MB each",
        type=ACCEPTED_TYPES,
        accept_multiple_files=True,
    )
    if st.button("Upload", type="primary", disabled=not files):
        upload_all(project_id, files)


def upload_all(project_id: int, files: list[Any]) -> None:
    """Upload each file; one that is refused doesn't stop the others."""
    refused = [problem for file in files if (problem := _upload(project_id, file))]
    for problem in refused:
        st.error(problem)
    if refused:
        return
    session.flash("Uploaded. Indexing takes a few seconds.")
    st.rerun()


def _upload(project_id: int, file: Any) -> str:
    """Why the file was refused, or an empty string."""
    try:
        session.client().upload_document(project_id, file.name, file.getvalue())
    except ApiError as error:
        if error.is_unauthorized:
            raise
        return f"{file.name}: {error.message}"
    return ""
