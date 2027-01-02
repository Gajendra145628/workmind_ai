"""Tasks: your own, or a whole project's, as a list or a board.

Clicking a task opens it in a pop-up (see `ui.task_widgets`), where it can be updated.
"""

from typing import Any

import streamlit as st

from ui import session, task_lists, task_widgets, views, widgets
from ui.api_client import ApiError
from ui.task_widgets import MY_TASKS, PROJECT_TASKS, SCOPE_KEY

LIST_VIEW = "List"
BOARD_VIEW = "Board"
ANY = "Any"
STATUS_KEY = "filter_status"
PRIORITY_KEY = "filter_priority"
OVERDUE_KEY = "filter_overdue"
SEARCH_KEY = "task_search"
NO_MATCH = "No tasks match your search or filters."
TASK_LIMIT = 200  # the API's largest page

Member = dict[str, Any]


def _filters(members: list[Member]) -> dict[str, Any]:
    """The filter menu. Without `members` (your own tasks) there is no assignee to pick."""
    with st.popover(_filter_label(), use_container_width=True):
        statuses = st.multiselect(
            "Status", list(views.TASK_STATUS_NAMES), format_func=views.status_name, key=STATUS_KEY
        )
        priority = st.selectbox(
            "Priority",
            [ANY, *views.PRIORITY_NAMES],
            format_func=views.priority_name,
            key=PRIORITY_KEY,
        )
        assignee = _assignee_filter(members) if members else ANY
        overdue = st.checkbox("Overdue only", key=OVERDUE_KEY)
    return {
        "status": statuses,
        "priority": None if priority == ANY else priority,
        "assignee_id": None if assignee == ANY else assignee,
        "overdue": overdue,
        "limit": TASK_LIMIT,
    }


def _filter_label() -> str:
    """Says when filters are on, because the menu hides them."""
    state = st.session_state
    active = [state.get(STATUS_KEY), state.get(PRIORITY_KEY, ANY) != ANY, state.get(OVERDUE_KEY)]
    count = sum(map(bool, active))
    return f"Filters ({count})" if count else "Filters"


def _assignee_filter(members: list[Member]) -> int | str:
    names = views.names_by_id(members)
    return st.selectbox("Assignee", [ANY, *names], format_func=lambda i: names.get(i, i))


def _count_line(tasks: list[dict[str, Any]]) -> None:
    overdue = sum(task["is_overdue"] for task in tasks)
    late = f" · :red[{overdue} overdue]" if overdue else ""
    limit = f" · showing the first {TASK_LIMIT}" if len(tasks) == TASK_LIMIT else ""
    st.caption(f"{views.plural(len(tasks), 'task')}{late}{limit}")


def _is_narrowed() -> bool:
    return bool(st.session_state.get(SEARCH_KEY)) or _filter_label() != "Filters"


def _my_tasks_view(filter_slot: Any, search: str) -> None:
    with filter_slot:
        filters = _filters(members=[])
    tasks = views.matching(session.client().my_tasks(filters), search)
    if not tasks:
        st.info(NO_MATCH if _is_narrowed() else "Tasks assigned to you show up here.")
        return
    projects = {project["id"]: project["name"] for project in session.client().list_projects()}
    task_lists.my_tasks(tasks, projects)


def _project_tasks_view(filter_slot: Any, search: str) -> None:
    project_col, view_col = st.columns([3, 1], vertical_alignment="bottom")
    with project_col:
        project = widgets.project_picker()
    if project is None:
        return
    with view_col:
        view = st.radio("View", [LIST_VIEW, BOARD_VIEW], horizontal=True)
    members = session.client().list_members(project["id"])
    with filter_slot:
        filters = _filters(members)
    tasks = views.matching(session.client().list_tasks(project["id"], filters), search)
    if not tasks:
        st.info(NO_MATCH if _is_narrowed() else "No tasks yet. Add the first with **New task**.")
        return
    _count_line(tasks)
    names = views.names_by_id(members)
    draw = task_lists.board if view == BOARD_VIEW else task_lists.project_tasks
    draw(tasks, lambda task: _assignee(task, names))


def _assignee(task: dict[str, Any], names: dict[int, str]) -> str:
    if task["assignee_id"] is None:
        return views.UNASSIGNED
    return names.get(task["assignee_id"], views.FORMER_MEMBER)


action = widgets.page_header("Tasks", "Click a task to open, edit or comment on it.")
if widgets.main_button(action, "New task", ":material/add:"):
    # Start on the project being viewed; the pop-up can still change it.
    st.session_state[task_widgets.NEW_TASK_PROJECT_KEY] = widgets.selected_project_id()
    task_widgets.new_task()
try:
    scope_col, search_col, filter_col = st.columns([2, 1.6, 1], vertical_alignment="bottom")
    scope = scope_col.radio(
        "Show",
        [MY_TASKS, PROJECT_TASKS],
        horizontal=True,
        label_visibility="collapsed",
        key=SCOPE_KEY,
    )
    search = search_col.text_input(
        "Search", placeholder="Search task titles", label_visibility="collapsed", key=SEARCH_KEY
    )
    if scope == MY_TASKS:
        _my_tasks_view(filter_col, search)
    else:
        _project_tasks_view(filter_col, search)
except ApiError as error:
    session.show_error(error)
