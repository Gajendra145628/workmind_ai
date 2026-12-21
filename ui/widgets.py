"""Streamlit building blocks shared by several screens."""

from collections.abc import Callable
from typing import Any

import streamlit as st

from ui import session, views
from ui.api_client import ApiError

PROJECT_CREATOR_ROLES = frozenset({views.ROLE_PROJECT_MANAGER, views.ROLE_ADMIN})


def can_create_projects(user: dict[str, Any]) -> bool:
    return user["role"] in PROJECT_CREATOR_ROLES


def is_project_manager(user: dict[str, Any], members: list[dict[str, Any]]) -> bool:
    """Admins manage every project; others need the MANAGER role in this one."""
    if user["role"] == views.ROLE_ADMIN:
        return True
    return any(
        member["user_id"] == user["id"] and member["project_role"] == views.PROJECT_ROLE_MANAGER
        for member in members
    )


def project_picker(key: str, include_archived: bool = False) -> dict[str, Any] | None:
    """A project selectbox; shows a hint and returns None when there are no projects."""
    projects = views.by_id(session.client().list_projects(include_archived=include_archived))
    if not projects:
        st.info("You're not in any project yet. Ask a project manager to add you.")
        return None
    project_id = st.selectbox(
        "Project", list(projects), format_func=lambda i: project_label(projects[i]), key=key
    )
    return projects[project_id]


def project_label(project: dict[str, Any]) -> str:
    return f"{project['name']} (archived)" if project.get("archived_at") else project["name"]


def run_action(action: Callable[[], Any], done_message: str) -> None:
    """Call the API; on success re-run the app with a toast, on failure show the error."""
    try:
        action()
    except ApiError as error:
        session.show_error(error)
        return
    session.flash(done_message)
    st.rerun()
