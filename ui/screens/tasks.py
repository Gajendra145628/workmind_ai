"""Tasks: list and filter, create, update status, edit, archive, history and work updates.

- Everyone in a project sees its tasks and can create tasks (employees only for themselves).
- The assignee or a project manager changes status and posts progress on a task.
- Only project managers edit task details or archive tasks.
"""

from datetime import date
from typing import Any

import streamlit as st

from ui import session, views, widgets
from ui.api_client import ApiError

Task = dict[str, Any]
MY_TASKS = "My tasks"
PROJECT_TASKS = "Project tasks"
ANY = "Any"
DEFAULT_PRIORITY = "MEDIUM"


def _filters(members: list[dict[str, Any]] | None) -> dict[str, Any]:
    columns = st.columns(4)
    statuses = columns[0].multiselect(
        "Status", list(views.TASK_STATUS_NAMES), format_func=views.status_name
    )
    priority = columns[1].selectbox("Priority", [ANY, *views.PRIORITY_BADGES])
    assignee = ANY
    if members is not None:
        people = [ANY, *(member["user_id"] for member in members)]
        names = views.names_by_id(members)
        assignee = columns[2].selectbox("Assignee", people, format_func=lambda i: names.get(i, i))
    overdue = columns[3].checkbox("Overdue only")
    return {
        "status": statuses,
        "priority": None if priority == ANY else priority,
        "assignee_id": None if assignee == ANY else assignee,
        "overdue": overdue,
    }


def _assignee_select(
    candidates: list[dict[str, Any]], names: dict[int, str], current: int | None = None
) -> int | None:
    options = [None, *(member["user_id"] for member in candidates)]
    return st.selectbox(
        "Assignee",
        options,
        index=options.index(current) if current in options else 0,
        format_func=lambda user_id: names.get(user_id, views.UNASSIGNED),
    )


def _priority_select(current: str = DEFAULT_PRIORITY) -> str:
    priorities = list(views.PRIORITY_BADGES)
    return st.selectbox(
        "Priority", priorities, index=priorities.index(current), format_func=views.humanize
    )


def _create_task_form(project_id: int, members: list[dict[str, Any]], can_manage: bool) -> None:
    """Managers can assign anyone in the project; employees only themselves."""
    user = session.current_user()
    assignable = members if can_manage else [m for m in members if m["user_id"] == user["id"]]
    with st.expander("New task"), st.form("new_task", clear_on_submit=True):
        fields = _new_task_fields(assignable, views.names_by_id(members))
        if st.form_submit_button("Create task", type="primary"):
            widgets.run_action(
                lambda: session.client().create_task(project_id, fields), "Task created."
            )


def _new_task_fields(assignable: list[dict[str, Any]], names: dict[int, str]) -> dict[str, Any]:
    title = st.text_input("Title")
    description = st.text_area("Description")
    assignee_col, priority_col, due_col = st.columns(3)
    with assignee_col:
        assignee = _assignee_select(assignable, names)
    with priority_col:
        priority = _priority_select()
    due = due_col.date_input("Due date", value=None, min_value=date.today())
    return {
        "title": title.strip(),
        "description": description.strip(),
        "assignee_id": assignee,
        "priority": priority,
        "due_date": due,
    }


def _status_form(task: Task) -> None:
    with st.form(f"status_{task['id']}"):
        st.markdown("**Change status**")
        new_status = st.selectbox(
            "New status", views.ALLOWED_TRANSITIONS[task["status"]], format_func=views.status_name
        )
        note = st.text_input("Note (required when blocking)")
        if st.form_submit_button("Update status", type="primary"):
            widgets.run_action(
                lambda: session.client().change_task_status(
                    task["id"], new_status, note.strip() or None
                ),
                f"Task moved to {views.status_name(new_status)}.",
            )


def _edit_form(task: Task, members: list[dict[str, Any]]) -> None:
    with st.form(f"edit_{task['id']}"):
        st.markdown("**Edit task**")
        edited = {
            "title": st.text_input("Title", task["title"]).strip(),
            "description": st.text_area("Description", task["description"]).strip(),
            "assignee_id": _assignee_select(
                members, views.names_by_id(members), current=task["assignee_id"]
            ),
            "priority": _priority_select(current=task["priority"]),
            "due_date": st.date_input("Due date", views.parse_date(task["due_date"])),
        }
        if st.form_submit_button("Save changes"):
            _save_task(task, edited)


def _save_task(task: Task, edited: dict[str, Any]) -> None:
    original = {**task, "due_date": views.parse_date(task["due_date"])}
    changes = views.changed_fields(original, edited)
    if not changes:
        st.info("Nothing changed.")
        return
    widgets.run_action(lambda: session.client().update_task(task["id"], changes), "Task saved.")


def _archive_control(task: Task) -> None:
    confirmed = st.checkbox(f"Yes, archive task #{task['id']}")
    if st.button("Archive task", disabled=not confirmed):
        widgets.run_action(lambda: session.client().archive_task(task["id"]), "Task archived.")


def _progress_form(task: Task) -> None:
    with st.form(f"progress_{task['id']}", clear_on_submit=True):
        content = st.text_area("Post a progress update on this task")
        if st.form_submit_button("Post update") and content.strip():
            widgets.run_action(
                lambda: session.client().add_work_update(
                    task["project_id"], content.strip(), task["id"]
                ),
                "Update posted.",
            )


def _task_details(task: Task, members: list[dict[str, Any]], can_manage: bool) -> None:
    user = session.current_user()
    names = views.names_by_id(members) or {user["id"]: user["full_name"]}
    st.subheader(views.task_label(task))
    if task["description"]:
        st.markdown(task["description"])
    can_update = can_manage or task["assignee_id"] == user["id"]
    if task["archived_at"]:
        st.warning("This task is archived and read-only.")
    elif can_update:
        _status_form(task)
        _progress_form(task)
    if can_manage and not task["archived_at"]:
        with st.expander("Edit or archive"):
            _edit_form(task, members)
            _archive_control(task)
    history = session.client().task_history(task["id"])
    st.markdown("**History**")
    st.dataframe(views.history_rows(history, names), hide_index=True, use_container_width=True)


def _task_list(tasks: list[Task], names: dict[int, str]) -> Task | None:
    if not tasks:
        st.info("No tasks match these filters.")
        return None
    st.dataframe(views.task_rows(tasks, names), hide_index=True, use_container_width=True)
    by_id = views.by_id(tasks)
    task_id = st.selectbox(
        "Open a task",
        list(by_id),
        format_func=lambda i: views.task_label(by_id[i]),
        key="open_task",
    )
    return by_id[task_id]


def _work_updates(project_id: int, names: dict[int, str]) -> None:
    updates = session.client().list_work_updates(project_id)
    with st.expander(f"Recent work updates ({len(updates)})"):
        for update in updates:
            author = names.get(update["user_id"], "Someone")
            st.markdown(f"**{author}** · {views.timestamp(update['created_at'])}")
            st.caption(update["content"])


def _my_tasks_view() -> None:
    user = session.current_user()
    tasks = session.client().my_tasks(_filters(members=None))
    task = _task_list(tasks, {user["id"]: user["full_name"]})
    if task is not None:
        _task_details(task, members=[], can_manage=False)


def _project_tasks_view() -> None:
    project = widgets.project_picker(key="tasks_project")
    if project is None:
        return
    members = session.client().list_members(project["id"])
    can_manage = widgets.is_project_manager(session.current_user(), members)
    names = views.names_by_id(members)
    if not project["archived_at"]:
        _create_task_form(project["id"], members, can_manage)
    tasks = session.client().list_tasks(project["id"], _filters(members))
    task = _task_list(tasks, names)
    if task is not None:
        _task_details(task, members, can_manage)
    _work_updates(project["id"], names)


st.title("✅ Tasks")
try:
    scope = st.radio("Show", [MY_TASKS, PROJECT_TASKS], horizontal=True)
    if scope == MY_TASKS:
        _my_tasks_view()
    else:
        _project_tasks_view()
except ApiError as error:
    session.show_error(error)
