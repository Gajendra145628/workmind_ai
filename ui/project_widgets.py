"""Creating and editing projects."""

from typing import Any

import streamlit as st

from ui import session, views, widgets

Project = dict[str, Any]


@st.dialog("New project", width="large")
def new_project() -> None:
    with widgets.api_errors_shown():
        new_project_form()


def new_project_form() -> None:
    with st.form("new_project"):
        name = st.text_input("Name")
        description = st.text_area("Description")
        start_col, target_col = st.columns(2)
        start_date = start_col.date_input("Start date", value=None, format=widgets.DATE_FORMAT)
        target_date = target_col.date_input("Target date", value=None, format=widgets.DATE_FORMAT)
        if st.form_submit_button("Create project", type="primary"):
            _create_project(
                {
                    "name": name.strip(),
                    "description": description.strip(),
                    "start_date": start_date,
                    "target_date": target_date,
                }
            )


def _create_project(fields: dict[str, Any]) -> None:
    if not fields["name"]:
        st.warning("Give the project a name.")
        return
    widgets.run_action(
        lambda: session.client().create_project(fields), f"Project '{fields['name']}' created."
    )


def settings_form(project: Project) -> None:
    with st.form(f"edit_project_{project['id']}"):
        name = st.text_input("Name", project["name"])
        description = st.text_area("Description", project["description"])
        status_col, start_col, target_col = st.columns(3)
        status = status_col.selectbox(
            "Status",
            views.PROJECT_STATUSES,
            index=views.PROJECT_STATUSES.index(project["status"]),
            format_func=views.humanize,
        )
        start = start_col.date_input(
            "Start date", views.parse_date(project["start_date"]), format=widgets.DATE_FORMAT
        )
        target = target_col.date_input(
            "Target date", views.parse_date(project["target_date"]), format=widgets.DATE_FORMAT
        )
        if st.form_submit_button("Save changes", type="primary"):
            edited = {"name": name.strip(), "description": description.strip(), "status": status}
            _save_project(project, {**edited, "start_date": start, "target_date": target})
    _archive_control(project)


def _save_project(project: Project, edited: dict[str, Any]) -> None:
    dates = {field: views.parse_date(project[field]) for field in ("start_date", "target_date")}
    changes = views.changed_fields({**project, **dates}, edited)
    if not changes:
        st.info("Nothing changed.")
        return
    widgets.run_action(
        lambda: session.client().update_project(project["id"], changes), "Project saved."
    )


def restore(project: Project) -> None:
    widgets.run_action(lambda: session.client().restore_project(project["id"]), "Project restored.")


def _archive_control(project: Project) -> None:
    with st.expander("Archive this project"):
        st.caption("It becomes read-only and is hidden from lists. You can restore it later.")
        confirmed = st.checkbox(
            f"Yes, archive {project['name']}", key=f"confirm_archive_{project['id']}"
        )
        if st.button("Archive", disabled=not confirmed):
            widgets.run_action(
                lambda: session.client().archive_project(project["id"]), "Project archived."
            )
