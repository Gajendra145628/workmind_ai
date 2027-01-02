"""The task pop-ups, shared by every page that lists tasks.

- The assignee or a project manager changes status and posts progress on a task.
- Only project managers edit task details or archive tasks.
"""

from collections.abc import Callable
from typing import Any

import streamlit as st

from ui import session, views, widgets

Task = dict[str, Any]
Member = dict[str, Any]
DEFAULT_PRIORITY = "MEDIUM"
NEW_TASK_PROJECT_KEY = "new_task_project"
SCOPE_KEY = "task_scope"
MY_TASKS = "My tasks"
PROJECT_TASKS = "Project tasks"


def open_button(task: Task) -> None:
    label = views.plain_dollars(task["title"])
    if st.button(label, key=f"open_{task['id']}", type="tertiary"):
        show_task(task["id"])


# --- one task -----------------------------------------------------------------------------------


@st.dialog("Task details", width="large")
def show_task(task_id: int) -> None:
    with widgets.api_errors_shown():
        task_details(task_id)


def task_details(task_id: int) -> None:
    task = session.client().get_task(task_id)
    members = session.client().list_members(task["project_id"])
    _task_summary(task, views.names_by_id(members))
    _task_tabs(task, members)


def _task_summary(task: Task, names: dict[int, str]) -> None:
    st.subheader(views.task_label(task))
    st.markdown(f"{views.status_pill(task['status'])} {views.task_facts(task, names)}")
    if task["description"]:
        st.markdown(views.plain_dollars(task["description"]))
    if task["archived_at"]:
        st.warning("This task is archived and read-only.")


def _task_tabs(task: Task, members: list[Member]) -> None:
    """Only the tabs this person can use; everyone can read the history."""
    user = session.current_user()
    can_manage = widgets.is_project_manager(user, members)
    tabs: dict[str, Callable[[], None]] = {}
    if not task["archived_at"]:
        if can_manage or task["assignee_id"] == user["id"]:
            tabs["Update"] = lambda: _update_tab(task)
        if can_manage:
            tabs["Edit"] = lambda: _edit_tab(task, members)
    tabs["History"] = lambda: _history_tab(task, views.names_by_id(members))
    for tab, draw in zip(st.tabs(list(tabs)), tabs.values(), strict=True):
        with tab:
            draw()


def _update_tab(task: Task) -> None:
    status_col, progress_col = st.columns(2)
    with status_col:
        _status_form(task)
    with progress_col:
        _progress_form(task)


def _status_form(task: Task) -> None:
    with st.form(f"status_{task['id']}"):
        new_status = st.selectbox(
            "New status", views.ALLOWED_TRANSITIONS[task["status"]], format_func=views.status_name
        )
        note = st.text_input("Note", placeholder="Required when blocking")
        if st.form_submit_button("Update status", type="primary"):
            _change_status(task, new_status, note.strip())


def _change_status(task: Task, new_status: str, note: str) -> None:
    if new_status == views.STATUS_BLOCKED and not note:
        st.warning("Add a note that says what is blocking this task.")
        return
    widgets.run_action(
        lambda: session.client().change_task_status(task["id"], new_status, note or None),
        f"Task moved to {views.status_name(new_status)}.",
    )


def _progress_form(task: Task) -> None:
    name = f"progress_{task['id']}"
    with st.form(widgets.form_key(name)):
        content = st.text_area("Progress note", placeholder="What did you get done?", height=110)
        if st.form_submit_button("Post update"):
            _post_update(task, content.strip(), name)


def _post_update(task: Task, content: str, form_name: str) -> None:
    if not content:
        st.warning("Write the update first.")
        return
    widgets.run_action(
        lambda: session.client().add_work_update(task["project_id"], content, task["id"]),
        "Update posted.",
        clears=form_name,
    )


def _edit_tab(task: Task, members: list[Member]) -> None:
    with st.form(f"edit_{task['id']}"):
        title = st.text_input("Title", task["title"])
        description = st.text_area("Description", task["description"])
        assignee_col, priority_col, due_col = st.columns(3)
        with assignee_col:
            assignee = _assignee_select(members, task["assignee_id"])
        with priority_col:
            priority = _priority_select(task["priority"])
        due = due_col.date_input(
            "Due date", views.parse_date(task["due_date"]), format=widgets.DATE_FORMAT
        )
        if st.form_submit_button("Save changes", type="primary"):
            edited = _task_fields(title, description, (assignee, priority, due))
            _save_task(task, edited)
    _archive_control(task)


def _save_task(task: Task, edited: dict[str, Any]) -> None:
    original = {**task, "due_date": views.parse_date(task["due_date"])}
    changes = views.changed_fields(original, edited)
    if not changes:
        st.info("Nothing changed.")
        return
    widgets.run_action(lambda: session.client().update_task(task["id"], changes), "Task saved.")


def _archive_control(task: Task) -> None:
    confirm_col, button_col = st.columns([3, 1], vertical_alignment="center")
    confirmed = confirm_col.checkbox("Archive this task (it becomes read-only)")
    if button_col.button("Archive", disabled=not confirmed, use_container_width=True):
        widgets.run_action(lambda: session.client().archive_task(task["id"]), "Task archived.")


def _history_tab(task: Task, names: dict[int, str]) -> None:
    history = session.client().task_history(task["id"])
    st.dataframe(views.history_rows(history, names), hide_index=True, use_container_width=True)


# --- new task -----------------------------------------------------------------------------------


@st.dialog("New task", width="large")
def new_task() -> None:
    with widgets.api_errors_shown():
        new_task_form()


def new_task_form() -> None:
    """Any member can add a task. Managers can assign anyone; employees only themselves."""
    projects = {p["id"]: p["name"] for p in session.client().list_projects()}
    if not projects:
        st.info("You need to be in a project before you can add a task.")
        return
    project_id = widgets.remembered_select("Project", projects, NEW_TASK_PROJECT_KEY)
    _task_fields_form(project_id, session.client().list_members(project_id))


def _task_fields_form(project_id: int, members: list[Member]) -> None:
    user = session.current_user()
    can_manage = widgets.is_project_manager(user, members)
    assignable = members if can_manage else [m for m in members if m["user_id"] == user["id"]]
    # An unassigned task is invisible in "My tasks", so employees start with themselves.
    default = user["id"] if assignable and not can_manage else None
    with st.form(f"new_task_{project_id}"):
        title = st.text_input("Title")
        description = st.text_area("Description")
        assignee_col, priority_col, due_col = st.columns(3)
        with assignee_col:
            assignee = _assignee_select(assignable, default)
        with priority_col:
            priority = _priority_select(DEFAULT_PRIORITY)
        due = due_col.date_input(
            "Due date", value=None, min_value=views.today(), format=widgets.DATE_FORMAT
        )
        if st.form_submit_button("Create task", type="primary"):
            _create_task(project_id, _task_fields(title, description, (assignee, priority, due)))


def _create_task(project_id: int, fields: dict[str, Any]) -> None:
    if not fields["title"]:
        st.warning("Give the task a title.")
        return
    widgets.run_action(lambda: session.client().create_task(project_id, fields), "Task created.")


# --- shared fields ------------------------------------------------------------------------------


def _task_fields(title: str, description: str, planning: tuple[Any, Any, Any]) -> dict[str, Any]:
    assignee_id, priority, due_date = planning
    return {
        "title": title.strip(),
        "description": description.strip(),
        "assignee_id": assignee_id,
        "priority": priority,
        "due_date": due_date,
    }


def _assignee_select(candidates: list[Member], current: int | None) -> int | None:
    names: dict[int | None, str] = {None: views.UNASSIGNED, **views.names_by_id(candidates)}
    # They may have left the project; saving must not silently unassign them.
    names.setdefault(current, views.FORMER_MEMBER)
    options = list(names)
    return st.selectbox(
        "Assignee", options, index=options.index(current), format_func=names.__getitem__
    )


def _priority_select(current: str) -> str:
    priorities = list(views.PRIORITY_NAMES)
    return st.selectbox(
        "Priority", priorities, index=priorities.index(current), format_func=views.priority_name
    )
