"""Meetings: paste notes, review the action items the AI proposes, turn the chosen ones into tasks.

Nothing becomes a task until someone presses "Create tasks". Only the meeting's author or a
project manager can review its items; everyone in the project can read the summary.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import streamlit as st

from ui import session, views, widgets
from ui.api_client import ApiError

Row = dict[str, Any]


@dataclass(frozen=True)
class ItemEdit:
    """One proposed action item as the reviewer left it in the form."""

    item: Row
    selected: bool
    changes: Row


def _submit_form(project_id: int, expanded: bool) -> None:
    with st.expander("Add meeting notes", expanded=expanded):
        with st.form("new_meeting", clear_on_submit=True):
            title = st.text_input("Meeting title", placeholder="Sprint planning")
            notes = st.text_area(
                "Notes", height=220, placeholder="Paste the notes or transcript here."
            )
            submitted = st.form_submit_button("Analyze notes", type="primary")
        if submitted:
            _submit(project_id, title.strip(), notes.strip())


def _submit(project_id: int, title: str, notes: str) -> None:
    if not title or not notes:
        st.warning("Add a title and the notes first.")
        return
    with st.spinner("Reading the notes…"):
        widgets.run_action(
            lambda: session.client().submit_meeting(project_id, title, notes),
            "Notes analyzed. Review the proposed action items below.",
        )


def _meeting(meeting: Row, members: list[Row], can_review: bool) -> None:
    st.subheader(meeting["title"])
    st.caption(f"Added {views.timestamp(meeting['created_at'])}")
    st.markdown(meeting["summary"])
    columns = st.columns(3)
    for column, heading, points in zip(
        columns,
        ("Decisions", "Risks", "Open questions"),
        (meeting["decisions"], meeting["risks"], meeting["open_questions"]),
        strict=True,
    ):
        column.markdown(f"**{heading}**")
        column.markdown("\n".join(f"- {point}" for point in points) or "_None_")
    _action_items(meeting, members, can_review)
    with st.expander("Original notes"):
        st.text(meeting["notes"])


def _action_items(meeting: Row, members: list[Row], can_review: bool) -> None:
    st.markdown("#### Action items")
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
        create_col, reject_col = st.columns(2)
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
        selected = st.checkbox("Keep this item", value=True, key=f"keep_{key}")
        title = st.text_input("Title", item["title"], key=f"title_{key}")
        owner_col, due_col = st.columns(2)
        owner_ids = list(owners)
        owner = owner_col.selectbox(
            "Owner",
            owner_ids,
            index=owner_ids.index(item["owner_id"]) if item["owner_id"] in owners else 0,
            format_func=owners.__getitem__,
            key=f"owner_{key}",
        )
        due = due_col.date_input("Due date", views.parse_date(item["due_date"]), key=f"due_{key}")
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
    if item["evidence"]:
        st.caption(f"From the notes: “{item['evidence']}”")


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


def _meetings_page(project: Row) -> None:
    client = session.client()
    meetings = views.by_id(client.list_meetings(project["id"]))
    if not project["archived_at"]:
        _submit_form(project["id"], expanded=not meetings)
    if not meetings:
        st.info("No meetings yet. Paste some notes above to get started.")
        return
    meeting_id = st.selectbox(
        "Meeting", list(meetings), format_func=lambda i: views.meeting_label(meetings[i])
    )
    members = client.list_members(project["id"])
    meeting = meetings[meeting_id]
    _meeting(meeting, members, _can_review(meeting, project, members))


st.title("📝 Meetings")
try:
    project = widgets.project_picker(key="meetings_project")
    if project is not None:
        _meetings_page(project)
except ApiError as error:
    session.show_error(error)
