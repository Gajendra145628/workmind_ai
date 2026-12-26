"""Lists of tasks: grouped by urgency, as plain rows, or as a board."""

from collections.abc import Callable
from typing import Any

import streamlit as st

from ui import session, views, widgets
from ui.task_widgets import open_button

Task = dict[str, Any]
MY_ROW_WIDTHS = [4, 2, 1.4, 1.1, 1.5, 1.4]
PROJECT_ROW_WIDTHS = [4, 2, 1.4, 1.1, 1.5]
# The usual next move for a task, offered as a one-click button. Others are in the pop-up.
NEXT_STEPS = {
    "TODO": ("Start", "IN_PROGRESS"),
    "IN_PROGRESS": ("Mark done", "COMPLETED"),
    "BLOCKED": ("Resume", "IN_PROGRESS"),
}


def my_tasks(tasks: list[Task], projects: dict[int, str]) -> None:
    """The most urgent group first; finished work is folded away."""
    groups = views.by_urgency(tasks, views.today())
    finished = groups.pop(views.FINISHED)
    for heading, in_group in groups.items():
        if in_group:
            st.markdown(f"### {heading} :gray[{len(in_group)}]")
            _my_rows(in_group, projects, heading)
    if finished:
        with st.expander(
            f"{views.FINISHED} ({len(finished)})", expanded=len(finished) == len(tasks)
        ):
            _my_rows(finished, projects, views.FINISHED)


def _my_rows(tasks: list[Task], projects: dict[int, str], group: str) -> None:
    with widgets.list_card(f"tasks_{group}"):
        for task in widgets.first_page(tasks, group):
            columns = widgets.list_row(f"task_{task['id']}", MY_ROW_WIDTHS)
            project = projects.get(task["project_id"], views.ARCHIVED_PROJECT)
            _task_cells(task, project, columns)
            if task["status"] in NEXT_STEPS:
                with columns[-1]:
                    _next_step_button(task)
    widgets.show_more_button(tasks, group)


def _next_step_button(task: Task) -> None:
    label, new_status = NEXT_STEPS[task["status"]]
    if st.button(label, key=f"next_{task['id']}", use_container_width=True):
        widgets.run_action(
            lambda: session.client().change_task_status(task["id"], new_status, None),
            f"“{task['title']}” moved to {views.status_name(new_status)}.",
        )


def project_tasks(tasks: list[Task], describe_assignee: Callable[[Task], str]) -> None:
    with widgets.list_card("project_tasks"):
        widgets.list_heading(["Task", "Assignee", "Status", "Priority", "Due"], PROJECT_ROW_WIDTHS)
        for task in widgets.first_page(tasks, "tasks"):
            columns = widgets.list_row(f"task_{task['id']}", PROJECT_ROW_WIDTHS)
            _task_cells(task, describe_assignee(task), columns)
    widgets.show_more_button(tasks, "tasks")


def _task_cells(task: Task, detail: str, columns: list[Any]) -> None:
    with columns[0]:
        open_button(task)
    columns[1].markdown(f":gray[{detail}]")
    columns[2].markdown(views.status_pill(task["status"]))
    columns[3].markdown(views.priority_text(task["priority"]))
    columns[4].markdown(views.task_due_text(task, views.today()))


def board(tasks: list[Task], describe_assignee: Callable[[Task], str]) -> None:
    grouped = views.by_status(tasks)
    for column, (status, in_status) in zip(st.columns(len(grouped)), grouped.items(), strict=True):
        with column, st.container(key=f"board_{status.lower()}"):
            st.markdown(f"{views.status_pill(status)} {len(in_status)}")
            for task in widgets.first_page(in_status, status):
                _board_card(task, describe_assignee(task))
            widgets.show_more_button(in_status, status)


def _board_card(task: Task, assignee: str) -> None:
    with st.container(key=f"card_{task['id']}"):
        open_button(task)
        st.caption(assignee)
        due = views.task_due_text(task, views.today())
        st.caption(f"{views.priority_text(task['priority'])} · {due}")
