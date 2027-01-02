"""Projects: a card per project; opening one shows its overview, members, activity and settings.

Project managers and admins can create projects (the creator becomes the project's MANAGER).
Within a project, its managers (and every admin) edit details, archive or restore it
and manage members.
"""

from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from ui import people_widgets, project_widgets, session, task_widgets, views, widgets
from ui.api_client import ApiError
from ui.navigation import TASKS

Row = dict[str, Any]
CARDS_PER_ROW = 3
MEMBER_ROW_WIDTHS = [3, 1.6, 1.8, 1]


# --- all projects -------------------------------------------------------------------------------


def _project_grid(user: Row) -> None:
    action = widgets.page_header("Projects", "Open a project to see its progress and people.")
    if widgets.can_create_projects(user) and widgets.main_button(
        action, "New project", ":material/add:"
    ):
        project_widgets.new_project()
    show_archived = st.toggle("Show archived projects")
    projects = session.client().list_projects(include_archived=show_archived)
    if not projects:
        widgets.no_projects_hint()
    for start in range(0, len(projects), CARDS_PER_ROW):
        row = projects[start : start + CARDS_PER_ROW]
        for column, project in zip(st.columns(CARDS_PER_ROW), row, strict=False):
            with column:
                _project_card(project)


def _project_card(project: Row) -> None:
    metrics = session.client().project_metrics(project["id"])
    with st.container(key=f"panel_project_{project['id']}"):
        st.button(
            widgets.project_label(project),
            key=f"project_{project['id']}",
            type="tertiary",
            on_click=widgets.open_project,
            args=(project["id"],),
        )
        st.markdown(f"{views.project_status_pill(project['status'])} :gray[{_deadline(project)}]")
        st.progress(metrics["completion_pct"] / 100)
        st.caption(views.progress_text(metrics))


def _deadline(project: Row) -> str:
    target = views.parse_date(project["target_date"])
    return f"due {views.friendly_day(target, views.today())}" if target else "no end date"


def _close_project() -> None:
    st.session_state.pop(widgets.OPEN_PROJECT_KEY, None)


# --- one project --------------------------------------------------------------------------------


def _project_page(project: Row, user: Row) -> None:
    st.button("← All projects", type="tertiary", on_click=_close_project)
    members = session.client().list_members(project["id"])
    is_manager = widgets.is_project_manager(user, members)
    action = widgets.page_header(project["name"])
    if not project["archived_at"]:
        _view_tasks_button(action)
    elif is_manager and widgets.main_button(action, "Restore", ":material/unarchive:"):
        project_widgets.restore(project)
    st.caption(f"{views.project_status_pill(project['status'])} {views.project_dates(project)}")
    if project["archived_at"]:
        st.warning("This project is archived and read-only.")
    _project_tabs(project, members, can_edit=is_manager and not project["archived_at"])


def _view_tasks_button(slot: DeltaGenerator) -> None:
    if widgets.main_button(slot, "View tasks", ":material/task_alt:"):
        st.session_state[task_widgets.SCOPE_KEY] = task_widgets.PROJECT_TASKS
        widgets.go_to(TASKS)


def _project_tabs(project: Row, members: list[Row], *, can_edit: bool) -> None:
    names = ["Overview", f"Members ({len(members)})", "Activity"]
    tabs = st.tabs([*names, "Settings"] if can_edit else names)
    with tabs[0]:
        _overview(project)
    with tabs[1]:
        _members(project["id"], members, can_edit)
    with tabs[2]:
        _activity(project["id"], views.names_by_id(members))
    if can_edit:
        with tabs[3]:
            project_widgets.settings_form(project)


def _overview(project: Row) -> None:
    if project["description"]:
        st.markdown(views.plain_dollars(project["description"]))
    metrics = session.client().project_metrics(project["id"])
    st.progress(metrics["completion_pct"] / 100, text=f"{metrics['completion_pct']:.0f}% complete")
    figures = {
        "Tasks": metrics["total"],
        "In progress": metrics["in_progress"],
        "Blocked": metrics["blocked"],
        "Overdue": metrics["overdue"],
        "Due soon": metrics["due_soon"],
    }
    widgets.figures(figures)
    if metrics["overdue_tasks"]:
        _overdue_list(metrics["overdue_tasks"])


def _overdue_list(tasks: list[Row]) -> None:
    st.markdown("### Overdue tasks")
    with widgets.list_card("overdue"):
        for task in tasks:
            title, due = widgets.list_row(f"overdue_{task['id']}", [4, 1])
            with title:
                task_widgets.open_button(task)
            due.markdown(views.due_text(task["due_date"], views.today()))


def _members(project_id: int, members: list[Row], can_edit: bool) -> None:
    _, add_col = st.columns([4, 1])
    if can_edit and add_col.button(
        "Add member", icon=":material/person_add:", use_container_width=True
    ):
        people_widgets.add_member(project_id)
    headings = ["Person", "Role in this project", "Account role", ""]
    with widgets.list_card("members"):
        widgets.list_heading(headings, MEMBER_ROW_WIDTHS)
        for member in members:
            manage_slot = _member_row(member)
            if can_edit and manage_slot.button(
                "Manage", key=f"manage_{member['user_id']}", use_container_width=True
            ):
                people_widgets.manage_member(project_id, member)


def _member_row(member: Row) -> DeltaGenerator:
    """Draws the row and returns its empty last column."""
    person, project_role, account, action = widgets.list_row(
        f"member_{member['user_id']}", MEMBER_ROW_WIDTHS
    )
    person.markdown(f"**{member['full_name']}**")
    person.caption(member["email"])
    project_role.markdown(views.role_pill(member["project_role"]))
    account.markdown(f":gray[{views.humanize(member['account_role'])}]")
    return action


def _activity(project_id: int, names: dict[int, str]) -> None:
    updates = session.client().list_work_updates(project_id)
    if not updates:
        st.info("Progress notes posted on this project's tasks show up here.")
    for update in updates:
        widgets.feed_item(update, names.get(update["user_id"], views.FORMER_MEMBER))


try:
    user = session.current_user()
    projects = views.by_id(session.client().list_projects(include_archived=True))
    open_project = projects.get(st.session_state.get(widgets.OPEN_PROJECT_KEY))
    if open_project is None:
        _project_grid(user)
    else:
        _project_page(open_project, user)
except ApiError as error:
    session.show_error(error)
