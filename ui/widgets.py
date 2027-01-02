"""Streamlit building blocks shared by several screens."""

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from ui import session, views
from ui.api_client import ApiError
from ui.navigation import Screen

PROJECT_CREATOR_ROLES = frozenset({views.ROLE_PROJECT_MANAGER, views.ROLE_ADMIN})
PROJECT_KEY = "selected_project"
OPEN_PROJECT_KEY = "open_project"
DATE_FORMAT = "DD/MM/YYYY"
# Figures that ask for action when they are above zero.
FIGURE_COLOURS = {"Blocked": "red", "Overdue": "red", "Due soon": "orange"}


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


def remembered_select(label: str, options: Mapping[Any, str], key: str) -> Any:
    """A selectbox over {value: text} that keeps its choice for the whole session.

    Streamlit resets a selectbox to its first entry when the options change (a task is added, a
    chat moves up the list) or when the user visits another page. The choice is therefore also
    kept outside the widget and restored for as long as it is still on offer.
    """
    memory_key = f"remembered_{key}"
    choice = st.session_state.get(key, st.session_state.get(memory_key))
    if choice in options:
        st.session_state[key] = choice
    else:
        st.session_state.pop(key, None)
    chosen = st.selectbox(label, list(options), format_func=options.__getitem__, key=key)
    st.session_state[memory_key] = chosen
    return chosen


def project_picker(include_archived: bool = False) -> dict[str, Any] | None:
    """A project selectbox, shared by every page, or a hint and None without projects."""
    projects = views.by_id(session.client().list_projects(include_archived=include_archived))
    if not projects:
        no_projects_hint()
        return None
    labels = {project_id: project_label(project) for project_id, project in projects.items()}
    return projects[remembered_select("Project", labels, PROJECT_KEY)]


def no_projects_hint() -> None:
    if can_create_projects(session.current_user() or {"role": None}):
        st.info("There are no projects yet. Create the first one on the Projects page.")
    else:
        st.info("You're not in any project yet. Ask a project manager to add you.")


def project_label(project: dict[str, Any]) -> str:
    return f"{project['name']} (archived)" if project.get("archived_at") else project["name"]


def form_key(name: str) -> str:
    """The form's current key. `run_action(..., clears=name)` changes it, which empties the form.

    Unlike `clear_on_submit`, this keeps what the user typed when the API refuses it.
    """
    return f"{name}_{st.session_state.get(_form_version_key(name), 0)}"


def _form_version_key(name: str) -> str:
    return f"form_version_{name}"


def run_action(action: Callable[[], Any], done_message: str, clears: str | None = None) -> None:
    """Call the API; on success re-run the app with a toast, on failure show the error.

    `clears` names a form (see `form_key`) to empty after a success.
    """
    try:
        action()
    except ApiError as error:
        session.show_error(error)
        return
    if clears is not None:
        version_key = _form_version_key(clears)
        st.session_state[version_key] = st.session_state.get(version_key, 0) + 1
    session.flash(done_message)
    st.rerun()


# --- layout -------------------------------------------------------------------------------------

LIST_PAGE_SIZE = 15


def page_header(title: str, subtitle: str = "") -> DeltaGenerator:
    """The page title, and on its right a slot for the page's main button."""
    title_col, action_col = st.columns([4, 1], vertical_alignment="center")
    title_col.title(title)
    if subtitle:
        title_col.caption(subtitle)
    return action_col


def main_button(slot: DeltaGenerator, label: str, icon: str) -> bool:
    return slot.button(label, icon=icon, type="primary", use_container_width=True)


def figures(values: Mapping[str, int]) -> None:
    """A row of numbers. Draw one per page: the labels must be unique."""
    for column, (label, value) in zip(st.columns(len(values)), values.items(), strict=True):
        colour = FIGURE_COLOURS.get(label, "plain") if value else "plain"
        with column, st.container(key=f"figure_{colour}_{label.lower().replace(' ', '_')}"):
            st.metric(label, value)


def list_card(name: str) -> DeltaGenerator:
    """The white box around the rows of one list. `name` must be unique on the page."""
    return st.container(key=f"list_{name.lower().replace(' ', '_')}")


def feed_item(update: Mapping[str, Any], source: str) -> None:
    """One progress note, with who or what it is about."""
    with st.container(key=f"feed_{update['id']}"):
        st.markdown(f"**{source}** :gray[{views.friendly_moment(update['created_at'])}]")
        st.markdown(views.plain_dollars(update["content"]))


def list_row(name: str, widths: Sequence[float]) -> list[DeltaGenerator]:
    """The columns of one list row. `name` must be unique on the page."""
    with st.container(key=f"row_{name}"):
        return st.columns(widths, vertical_alignment="center")


def list_heading(labels: Sequence[str], widths: Sequence[float]) -> None:
    with st.container(key=f"heading_{labels[0].lower()}"):
        columns = st.columns(widths)
    for column, label in zip(columns, labels, strict=True):
        column.caption(label)


def first_page(items: Sequence[Any], name: str) -> Sequence[Any]:
    """The part of a long list to draw now; pair it with `show_more_button`."""
    return items[: st.session_state.get(_visible_key(name), LIST_PAGE_SIZE)]


def show_more_button(items: Sequence[Any], name: str) -> None:
    visible = st.session_state.get(_visible_key(name), LIST_PAGE_SIZE)
    hidden = len(items) - visible
    if hidden > 0 and st.button(f"Show more ({hidden})", key=f"more_{name}"):
        st.session_state[_visible_key(name)] = visible + LIST_PAGE_SIZE
        st.rerun()


def _visible_key(name: str) -> str:
    return f"visible_{name}"


@contextmanager
def api_errors_shown() -> Iterator[None]:
    """Report an API failure in place. Pop-ups need their own: they re-run without the page."""
    try:
        yield
    except ApiError as error:
        session.show_error(error)


def select_project(project_id: int) -> None:
    """Make this the project that every page's picker starts on."""
    st.session_state[f"remembered_{PROJECT_KEY}"] = project_id


def open_project(project_id: int) -> None:
    """Make the Projects page show this project instead of the overview."""
    st.session_state[OPEN_PROJECT_KEY] = project_id
    select_project(project_id)


def selected_project_id() -> int | None:
    return st.session_state.get(f"remembered_{PROJECT_KEY}")


def go_to(screen: Screen) -> None:
    st.switch_page(screen.path)
