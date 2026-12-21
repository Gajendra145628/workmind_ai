"""Projects: progress for everyone; create, edit, archive and membership for managers.

Project managers and admins can create projects (the creator becomes the project's MANAGER).
Within a project, its managers (and every admin) edit details, archive it and manage members.
"""

from typing import Any

import streamlit as st

from ui import session, views, widgets
from ui.api_client import ApiError

Project = dict[str, Any]


def _create_project_form() -> None:
    with st.expander("New project"), st.form("new_project", clear_on_submit=True):
        name = st.text_input("Name")
        description = st.text_area("Description")
        start_col, target_col = st.columns(2)
        start_date = start_col.date_input("Start date", value=None)
        target_date = target_col.date_input("Target date", value=None)
        if st.form_submit_button("Create project", type="primary"):
            fields = {
                "name": name.strip(),
                "description": description.strip(),
                "start_date": start_date,
                "target_date": target_date,
            }
            widgets.run_action(
                lambda: session.client().create_project(fields), f"Project '{name}' created."
            )


def _project_header(project: Project) -> None:
    st.subheader(project["name"])
    dates = " → ".join(d for d in (project["start_date"], project["target_date"]) if d)
    status = views.humanize(project["status"])
    st.caption(f"{status}{' · ' + dates if dates else ''}")
    if project["archived_at"]:
        st.warning("This project is archived and read-only.")
    if project["description"]:
        st.markdown(project["description"])


def _progress(project_id: int) -> None:
    metrics = session.client().project_metrics(project_id)
    st.progress(metrics["completion_pct"] / 100, text=f"{metrics['completion_pct']}% complete")
    columns = st.columns(5)
    columns[0].metric("Tasks", metrics["total"])
    columns[1].metric("In progress", metrics["in_progress"])
    columns[2].metric("Blocked", metrics["blocked"])
    columns[3].metric("Overdue", metrics["overdue"])
    columns[4].metric("Due soon", metrics["due_soon"])
    if metrics["overdue_tasks"]:
        titles = ", ".join(task["title"] for task in metrics["overdue_tasks"])
        st.error(f"Overdue: {titles}")


def _members_tab(project: Project, members: list[dict[str, Any]], can_manage: bool) -> None:
    st.dataframe(views.member_rows(members), hide_index=True, use_container_width=True)
    if can_manage and not project["archived_at"]:
        _add_member_form(project["id"], members)
        _remove_member_form(project["id"], members)


def _add_member_form(project_id: int, members: list[dict[str, Any]]) -> None:
    existing = {member["user_id"] for member in members}
    candidates = [u for u in session.client().user_directory() if u["id"] not in existing]
    with st.form("add_member", clear_on_submit=True):
        st.markdown("**Add a member**")
        if not candidates:
            st.caption("Everyone is already in this project.")
        person = st.selectbox(
            "Person", candidates, format_func=lambda u: f"{u['full_name']} ({u['email']})"
        )
        role = st.radio(
            "Project role", views.PROJECT_ROLES, horizontal=True, format_func=views.humanize
        )
        if st.form_submit_button("Add") and person is not None:
            widgets.run_action(
                lambda: session.client().add_member(project_id, person["id"], role),
                f"{person['full_name']} added as {views.humanize(role)}.",
            )


def _remove_member_form(project_id: int, members: list[dict[str, Any]]) -> None:
    with st.form("remove_member"):
        st.markdown("**Remove a member**")
        member = st.selectbox("Member", members, format_func=lambda m: m["full_name"])
        confirmed = st.checkbox("Yes, remove this person from the project")
        if st.form_submit_button("Remove") and confirmed:
            widgets.run_action(
                lambda: session.client().remove_member(project_id, member["user_id"]),
                f"{member['full_name']} removed.",
            )


def _settings_tab(project: Project) -> None:
    with st.form("edit_project"):
        edited = {
            "name": st.text_input("Name", project["name"]).strip(),
            "description": st.text_area("Description", project["description"]).strip(),
            "status": st.selectbox(
                "Status",
                views.PROJECT_STATUSES,
                index=views.PROJECT_STATUSES.index(project["status"]),
                format_func=views.humanize,
            ),
            "start_date": st.date_input("Start date", views.parse_date(project["start_date"])),
            "target_date": st.date_input("Target date", views.parse_date(project["target_date"])),
        }
        if st.form_submit_button("Save changes", type="primary"):
            _save_project(project, edited)
    _archive_control(project)


def _save_project(project: Project, edited: dict[str, Any]) -> None:
    original = {
        **project,
        "start_date": views.parse_date(project["start_date"]),
        "target_date": views.parse_date(project["target_date"]),
    }
    changes = views.changed_fields(original, edited)
    if not changes:
        st.info("Nothing changed.")
        return
    widgets.run_action(
        lambda: session.client().update_project(project["id"], changes), "Project saved."
    )


def _archive_control(project: Project) -> None:
    st.markdown("**Archive project**")
    st.caption("Archived projects become read-only and are hidden from lists by default.")
    confirmed = st.checkbox(f"Yes, archive {project['name']}")
    if st.button("Archive", disabled=not confirmed):
        widgets.run_action(
            lambda: session.client().archive_project(project["id"]), "Project archived."
        )


def _project_details(project: Project, user: dict[str, Any]) -> None:
    members = session.client().list_members(project["id"])
    can_manage = widgets.is_project_manager(user, members)
    _project_header(project)
    _progress(project["id"])
    if can_manage and not project["archived_at"]:
        members_tab, settings_tab = st.tabs(["Members", "Settings"])
        with settings_tab:
            _settings_tab(project)
    else:
        (members_tab,) = st.tabs(["Members"])
    with members_tab:
        _members_tab(project, members, can_manage)


st.title("📁 Projects")
try:
    user = session.current_user()
    if widgets.can_create_projects(user):
        _create_project_form()
    show_archived = st.toggle("Show archived projects")
    project = widgets.project_picker(key="projects_project", include_archived=show_archived)
    if project is not None:
        _project_details(project, user)
except ApiError as error:
    session.show_error(error)
