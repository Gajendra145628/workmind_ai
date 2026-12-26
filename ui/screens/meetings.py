"""Meetings: paste notes, review the action items the AI proposes, turn the chosen ones into tasks.

Nothing becomes a task until someone presses "Create tasks". Only the meeting's author or a
project manager can review its items; everyone in the project can read the summary.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

from ui import session, views, widgets
from ui.api_client import ApiError

Row = dict[str, Any]
MEETING_KEY = "selected_meeting"
ADDING_KEY = "adding_meeting"
ITEM_WIDTHS = [0.9, 4, 2, 1.7]


@dataclass(frozen=True)
class ItemEdit:
    """One proposed action item as the reviewer left it in the form."""

    item: Row
    selected: bool
    changes: Row


def _submit_form(project_id: int) -> None:
    """On the page, not in a pop-up: a stray click outside a pop-up would discard long notes."""
    with st.form(widgets.form_key("new_meeting")):
        title = st.text_input("Meeting title", placeholder="Sprint planning")
        notes = st.text_area("Notes", height=260, placeholder="Paste the notes or transcript here.")
        submitted = st.form_submit_button("Analyze notes", type="primary")
    if submitted:
        _submit(project_id, title.strip(), notes.strip())


def _submit(project_id: int, title: str, notes: str) -> None:
    if not title or not notes:
        st.warning("Add a title and the notes first.")
        return
    with st.spinner("Reading the notes…"):
        widgets.run_action(
            lambda: _submit_and_open(project_id, title, notes),
            "Notes analyzed. Review the proposed action items.",
            clears="new_meeting",
        )


def _submit_and_open(project_id: int, title: str, notes: str) -> None:
    meeting = session.client().submit_meeting(project_id, title, notes)
    st.session_state[MEETING_KEY] = meeting["id"]
    st.session_state[ADDING_KEY] = False


def _meeting(meeting: Row, members: list[Row], can_review: bool) -> None:
    waiting = len(views.proposed_items(meeting))
    items_label = f"Action items ({waiting} to review)" if waiting else "Action items"
    items_tab, summary_tab, notes_tab = st.tabs([items_label, "Summary", "Original notes"])
    with items_tab:
        _action_items(meeting, members, can_review)
    with summary_tab:
        _summary(meeting)
    with notes_tab:
        st.text(meeting["notes"])


def _summary(meeting: Row) -> None:
    st.markdown(views.plain_dollars(meeting["summary"]))
    columns = st.columns(3)
    for column, heading, points in zip(
        columns,
        ("Decisions", "Risks", "Open questions"),
        (meeting["decisions"], meeting["risks"], meeting["open_questions"]),
        strict=True,
    ):
        column.markdown(f"**{heading}**")
        bullets = "\n".join(f"- {point}" for point in points)
        column.markdown(views.plain_dollars(bullets) or "_None_")


def _action_items(meeting: Row, members: list[Row], can_review: bool) -> None:
    names = views.names_by_id(members)
    proposed = views.proposed_items(meeting)
    if not meeting["action_items"]:
        st.caption("No action items were found in these notes.")
    elif proposed and can_review:
        _review_form(meeting, proposed, names)
    elif proposed:
        st.info("Waiting for review by the meeting's author or a project manager.")
        st.dataframe(views.action_item_rows(proposed, names), hide_index=True)
    reviewed = views.reviewed_items(meeting)
    if reviewed:
        st.dataframe(views.action_item_rows(reviewed, names), hide_index=True)


def _review_form(meeting: Row, items: list[Row], names: dict[int, str]) -> None:
    owners: dict[int | None, str] = {None: views.UNASSIGNED, **names}
    with st.form(f"review_{meeting['id']}"):
        st.caption("Edit anything that's wrong, pick the items to keep, then create the tasks.")
        edits = [_item_editor(item, owners) for item in items]
        create_col, reject_col, _ = st.columns([2, 1.3, 3])
        if create_col.form_submit_button("Create tasks for selected", type="primary"):
            _review(meeting["id"], edits, CREATE_TASKS)
        if reject_col.form_submit_button("Reject selected"):
            _review(meeting["id"], edits, REJECT)


def _review(meeting_id: int, edits: list[ItemEdit], decision: "Decision") -> None:
    selected = [edit for edit in edits if edit.selected]
    if not selected:
        st.warning("Select at least one action item.")
        return
    widgets.run_action(lambda: decision.apply(meeting_id, selected), decision.done_message)


def _item_editor(item: Row, owners: dict[int | None, str]) -> ItemEdit:
    key = item["id"]
    with st.container(border=True):
        keep_col, title_col, owner_col, due_col = st.columns(
            ITEM_WIDTHS, vertical_alignment="bottom"
        )
        selected = keep_col.checkbox("Keep", value=True, key=f"keep_{key}")
        title = title_col.text_input("Title", item["title"], key=f"title_{key}")
        owner_ids = list(owners)
        owner = owner_col.selectbox(
            "Owner",
            owner_ids,
            index=owner_ids.index(item["owner_id"]) if item["owner_id"] in owners else 0,
            format_func=owners.__getitem__,
            key=f"owner_{key}",
        )
        due = due_col.date_input(
            "Due date",
            views.parse_date(item["due_date"]),
            key=f"due_{key}",
            format=widgets.DATE_FORMAT,
        )
        _item_hints(item)
    edited = {"title": title.strip(), "owner_id": owner, "due_date": due}
    return ItemEdit(item, selected, _changes(item, edited))


def _changes(item: Row, edited: Row) -> Row:
    original = {
        "title": item["title"],
        "owner_id": item["owner_id"],
        "due_date": views.parse_date(item["due_date"]),
    }
    return views.changed_fields(original, edited)


def _item_hints(item: Row) -> None:
    if item["owner_text"] and item["owner_id"] is None:
        st.caption(f"The notes name **{item['owner_text']}**, who isn't a project member.")
    due = views.parse_date(item["due_date"])
    if due is not None and due < views.today():
        st.caption(":orange[This due date has passed. Change it before creating the task.]")
    if item["evidence"]:
        st.caption(views.plain_dollars(f"From the notes: “{item['evidence']}”"))


def _confirm(meeting_id: int, edits: list[ItemEdit]) -> None:
    client = session.client()
    for edit in edits:  # save the reviewer's edits first; confirming is all or nothing
        if edit.changes:
            client.update_action_item(meeting_id, edit.item["id"], edit.changes)
    client.confirm_action_items(meeting_id, [edit.item["id"] for edit in edits])


def _reject(meeting_id: int, edits: list[ItemEdit]) -> None:
    session.client().reject_action_items(meeting_id, [edit.item["id"] for edit in edits])


@dataclass(frozen=True)
class Decision:
    """What a review button does with the selected items, and the message shown after."""

    apply: Callable[[int, list[ItemEdit]], None]
    done_message: str


CREATE_TASKS = Decision(_confirm, "Tasks created.")
REJECT = Decision(_reject, "Action items rejected.")


def _can_review(meeting: Row, project: Row, members: list[Row]) -> bool:
    if project["archived_at"]:
        return False
    user = session.current_user()
    return meeting["created_by"] == user["id"] or widgets.is_project_manager(user, members)


def _meetings_page(project: Row, meetings: list[Row], picker_slot: DeltaGenerator) -> None:
    by_id = views.by_id(meetings)
    labels = {meeting["id"]: views.meeting_label(meeting) for meeting in meetings}
    with picker_slot:
        meeting = by_id[widgets.remembered_select("Meeting", labels, MEETING_KEY)]
    members = session.client().list_members(project["id"])
    _meeting(meeting, members, _can_review(meeting, project, members))


def _set_adding(is_adding: bool) -> None:
    st.session_state[ADDING_KEY] = is_adding


def _add_or_back_button(slot: DeltaGenerator, is_adding: bool) -> None:
    slot.button(
        "Back to meetings" if is_adding else "Add notes",
        icon=":material/arrow_back:" if is_adding else ":material/add:",
        type="secondary" if is_adding else "primary",
        use_container_width=True,
        on_click=_set_adding,
        args=(not is_adding,),
    )


action = widgets.page_header("Meetings", "Turn meeting notes into tasks. You approve each one.")
try:
    project_col, meeting_col = st.columns(2)
    with project_col:
        project = widgets.project_picker()
    if project is not None:
        meetings = session.client().list_meetings(project["id"])
        is_adding = st.session_state.get(ADDING_KEY, False)
        if meetings:
            _add_or_back_button(action, is_adding)
        if is_adding or not meetings:
            _submit_form(project["id"])
        else:
            _meetings_page(project, meetings, meeting_col)
except ApiError as error:
    session.show_error(error)
