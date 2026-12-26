"""Meetings, Reports and Stand-up screens, driven with AppTest and a fake API client."""

from datetime import date
from typing import Any

from streamlit.testing.v1 import AppTest

from tests.ui.fakes import (
    EMPLOYEE,
    MANAGER,
    PROJECT,
    REPORT,
    FakeClient,
    action_item,
    meeting,
    screen,
    standup,
)
from ui import views
from ui.api_client import ApiError
from ui.navigation import MEETINGS, REPORTS, STANDUP
from ui.session import FLASH_KEY


def _run(path: str, fake: FakeClient, user: dict[str, Any]) -> AppTest:
    at = screen(path, fake, user).run()
    assert not at.exception, at.exception
    return at


def _button(at: AppTest, label: str) -> Any:
    return next(b for b in at.button if b.label == label)


def _widget(elements: Any, label: str) -> Any:
    return next(element for element in elements if element.label == label)


# --- meetings -----------------------------------------------------------------------------------


def test_empty_project_invites_notes_and_submits_them() -> None:
    fake = FakeClient()
    at = _run(MEETINGS.path, fake, MANAGER)
    _widget(at.text_input, "Meeting title").input("Launch sync")
    _widget(at.text_area, "Notes").input("Al books the pad.")
    _button(at, "Analyze notes").click().run()

    assert fake.called("submit_meeting") == [(PROJECT["id"], "Launch sync", "Al books the pad.")]
    assert "Review the proposed action items" in at.session_state[FLASH_KEY]


def test_notes_need_a_title_and_text() -> None:
    fake = FakeClient()
    at = _run(MEETINGS.path, fake, MANAGER)
    _button(at, "Analyze notes").click().run()
    assert at.warning[0].value == "Add a title and the notes first."
    assert fake.called("submit_meeting") == []


def test_reviewer_edits_and_creates_tasks() -> None:
    fake = FakeClient(meetings=[meeting()])
    at = _run(MEETINGS.path, fake, MANAGER)
    assert at.tabs[0].label == "Action items (1 to review)"
    assert any("From the notes" in caption.value for caption in at.caption)

    _widget(at.text_input, "Title").input("Book pad 39A")
    _widget(at.date_input, "Due date").set_value(date(2027, 1, 12))
    _button(at, "Create tasks for selected").click().run()

    changes = {"title": "Book pad 39A", "due_date": date(2027, 1, 12)}
    assert fake.called("update_action_item") == [(60, 50, changes)]
    assert fake.called("confirm_action_items") == [(60, [50])]
    assert at.session_state[FLASH_KEY] == "Tasks created."


def test_reviewer_rejects_only_the_kept_items() -> None:
    items = [action_item(), action_item(id=51, title="Order cake", owner_id=None)]
    fake = FakeClient(meetings=[meeting(action_items=items)])
    at = _run(MEETINGS.path, fake, MANAGER)

    at.checkbox(key="keep_50").uncheck()
    _button(at, "Reject selected").click().run()

    assert fake.called("reject_action_items") == [(60, [51])]
    assert fake.called("update_action_item") == []


def test_notes_can_be_added_when_there_are_meetings_already() -> None:
    fake = FakeClient(meetings=[meeting()])
    at = _run(MEETINGS.path, fake, MANAGER)
    _button(at, "Add notes").click().run()
    _widget(at.text_input, "Meeting title").input("Retro")
    _widget(at.text_area, "Notes").input("Went well.")
    _button(at, "Analyze notes").click().run()
    assert not at.exception, at.exception
    assert fake.called("submit_meeting") == [(PROJECT["id"], "Retro", "Went well.")]
    assert at.selectbox(key="selected_meeting").value == 60  # back on the meeting it created


def test_nothing_selected_asks_for_a_choice() -> None:
    fake = FakeClient(meetings=[meeting()])
    at = _run(MEETINGS.path, fake, MANAGER)
    at.checkbox(key="keep_50").uncheck()
    _button(at, "Create tasks for selected").click().run()
    assert at.warning[0].value == "Select at least one action item."
    assert fake.called("confirm_action_items") == []


def test_other_members_see_proposals_read_only() -> None:
    at = _run(MEETINGS.path, FakeClient(meetings=[meeting()]), EMPLOYEE)
    assert "Waiting for review" in at.info[0].value
    assert not [b for b in at.button if b.label == "Create tasks for selected"]
    assert at.dataframe[0].value["Owner"].tolist() == ["Al"]


def test_reviewed_items_show_their_task() -> None:
    done = action_item(status="CONFIRMED", task_id=99)
    at = _run(MEETINGS.path, FakeClient(meetings=[meeting(action_items=[done])]), MANAGER)
    row = at.dataframe[0].value.iloc[0]
    assert (row["Status"], row["Task"]) == ("Task created", "#99")


def test_failed_confirm_shows_the_api_message() -> None:
    fake = FakeClient(meetings=[meeting()])

    def _refuse(meeting_id: int, item_ids: list[int]) -> dict:
        raise ApiError(422, "due_date cannot be in the past")

    fake.confirm_action_items = _refuse  # type: ignore[method-assign]
    at = _run(MEETINGS.path, fake, MANAGER)
    _button(at, "Create tasks for selected").click().run()
    assert at.error[0].value == "due_date cannot be in the past"


# --- reports ------------------------------------------------------------------------------------


def test_report_shows_numbers_and_summary() -> None:
    fake = FakeClient()
    at = _run(REPORTS.path, fake, MANAGER)
    assert "Generate a report" in at.info[0].value

    _button(at, "Generate report").click().run()

    assert fake.called("project_report") == [(PROJECT["id"],)]
    assert [m.label for m in at.metric][:2] == ["Tasks", "To do"]
    assert "Apollo is mostly on track." in [m.value for m in at.markdown]
    assert [t.label for t in at.tabs] == ["Blocked (1)", "Overdue (1)", "Due soon (0)"]


def test_report_without_narrative_explains_why() -> None:
    report = {**REPORT, "narrative": None, "narrative_error": "AI is down"}
    at = _run(REPORTS.path, FakeClient(report=report), MANAGER)
    _button(at, "Generate report").click().run()
    assert at.warning[0].value == "No written summary this time: AI is down"


def test_report_markdown_has_the_numbers() -> None:
    text = views.report_markdown("Apollo", REPORT)
    assert text.startswith("# Apollo status report (2026-12-24)")
    assert "- Tasks: 4 (25.0% complete)" in text
    assert text.endswith("Apollo is mostly on track.\n")


# --- stand-up -----------------------------------------------------------------------------------


def test_draft_fills_the_editor_and_saves() -> None:
    fake = FakeClient()
    at = _run(STANDUP.path, fake, EMPLOYEE)
    assert "haven't saved" in at.caption[-1].value

    _button(at, "Draft with AI").click().run()
    editor = _widget(at.text_area, "Your stand-up")
    assert editor.value == "**Yesterday**\n- Tested the valve"

    editor.input("Edited stand-up")
    _button(at, "Save stand-up").click().run()
    assert fake.called("save_standup") == [("Edited stand-up",)]
    assert at.session_state[FLASH_KEY] == "Stand-up saved."


def test_plain_draft_is_flagged() -> None:
    draft = {"standup_date": "2026-12-24", "draft": "x", "ai_generated": False, "facts": {}}
    at = _run(STANDUP.path, FakeClient(draft=draft), EMPLOYEE)
    _button(at, "Draft with AI").click().run()
    assert "plain draft" in at.info[0].value


def test_empty_standup_is_not_saved() -> None:
    fake = FakeClient()
    at = _run(STANDUP.path, fake, EMPLOYEE)
    _button(at, "Save stand-up").click().run()
    assert at.warning[0].value == "Write something first."
    assert fake.called("save_standup") == []


def test_recent_standups_are_listed() -> None:
    at = _run(STANDUP.path, FakeClient(standups=[standup()]), EMPLOYEE)
    assert at.expander[0].label.startswith("23 Dec 2026")
