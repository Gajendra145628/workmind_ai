"""Home: what needs your attention today, from the tasks assigned to you."""

from typing import Any

import streamlit as st

from ui import session, task_widgets, views, widgets
from ui.api_client import ApiError
from ui.navigation import ASSISTANT, PROJECTS, STANDUP

Row = dict[str, Any]
SHORTCUTS = (
    ("Write my stand-up", ":material/edit_calendar:", STANDUP),
    ("Ask the assistant", ":material/forum:", ASSISTANT),
)
TASK_ROW_WIDTHS = [4, 2, 1.6]
PROJECTS_SHOWN = 4
FIRST_STEPS = (
    "1. Ask your team to register with **Create account** on the sign-in page.\n"
    "2. On **Users**, an admin gives project managers their role.\n"
    "3. On **Projects**, create a project and add its members.\n"
    "4. On **Tasks**, create tasks and assign them."
)


def _figures(dashboard: Row) -> None:
    counts = dashboard["open_task_counts"]
    figures = {
        "To do": counts["TODO"],
        "In progress": counts["IN_PROGRESS"],
        "Blocked": counts["BLOCKED"],
        "Overdue": len(dashboard["overdue_tasks"]),
    }
    widgets.figures(figures)


def _attention_list(dashboard: Row, projects: dict[int, str]) -> None:
    st.markdown("### Needs your attention")
    tasks = [*dashboard["overdue_tasks"], *dashboard["due_soon_tasks"]]
    if not tasks:
        st.caption("Nothing is overdue or due in the next few days.")
        return
    with widgets.list_card("attention"):
        for task in widgets.first_page(tasks, "attention"):
            title, project, due = widgets.list_row(f"attention_{task['id']}", TASK_ROW_WIDTHS)
            with title:
                task_widgets.open_button(task)
            project.markdown(f":gray[{projects.get(task['project_id'], views.ARCHIVED_PROJECT)}]")
            due.markdown(views.due_text(task["due_date"], views.today()))
    widgets.show_more_button(tasks, "attention")


def _recent_updates(updates: list[Row], projects: dict[int, str]) -> None:
    st.markdown("### Your recent updates")
    if not updates:
        st.caption("Progress notes you post on tasks show up here.")
    for update in updates:
        project = projects.get(update["project_id"], views.ARCHIVED_PROJECT)
        widgets.feed_item(update, project)


def _project_progress(projects: dict[int, str]) -> None:
    st.markdown("### Your projects")
    for project_id, name in list(projects.items())[:PROJECTS_SHOWN]:
        metrics = session.client().project_metrics(project_id)
        with st.container(key=f"panel_project_{project_id}"):
            if st.button(name, key=f"project_{project_id}", type="tertiary"):
                widgets.open_project(project_id)
                widgets.go_to(PROJECTS)
            st.progress(metrics["completion_pct"] / 100)
            st.caption(views.progress_text(metrics))


def _shortcuts() -> None:
    for label, icon, screen in SHORTCUTS:
        if st.button(label, icon=icon, use_container_width=True):
            widgets.go_to(screen)


def _dashboard(user: Row, dashboard: Row) -> None:
    projects = {project["id"]: project["name"] for project in dashboard["projects"]}
    if not projects:
        widgets.no_projects_hint()
        if widgets.can_create_projects(user):
            st.markdown(FIRST_STEPS)
        return
    _figures(dashboard)
    main_col, side_col = st.columns([2.4, 1], gap="large")
    with main_col:
        _attention_list(dashboard, projects)
        _recent_updates(dashboard["recent_work_updates"], projects)
    with side_col:
        _project_progress(projects)
        _shortcuts()


user = session.current_user()
try:
    dashboard = session.client().dashboard()
    widgets.page_header(
        f"{views.greeting()}, {views.first_name(user)}", views.day_summary(dashboard)
    )
    _dashboard(user, dashboard)
except ApiError as error:
    session.show_error(error)
