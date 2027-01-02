"""Widget state across reruns: selections and typed text must not leak, jump or get lost."""

from datetime import date, timedelta
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from tests.ui.fakes import (
    ADMIN,
    EMPLOYEE,
    MANAGER,
    OUTSIDER,
    PROJECT,
    UI_DIR,
    FakeClient,
    meeting,
    popup,
    screen,
    standup,
    task,
)
from ui import navigation, views
from ui.api_client import ApiError
from ui.navigation import ASSISTANT, HOME, MEETINGS, REPORTS, STANDUP
from ui.session import CLIENT_KEY, FLASH_KEY, USER_KEY


def _run(path: str, fake: FakeClient, user: dict[str, Any]) -> AppTest:
    at = screen(path, fake, user).run()
    assert not at.exception, at.exception
    return at


def _widget(elements: Any, label: str) -> Any:
    return next(element for element in elements if element.label == label)


def _fail(status_code: int, message: str) -> Any:
    def _raise(*_: Any, **__: Any) -> Any:
        raise ApiError(status_code, message)

    return _raise


# --- selections ---------------------------------------------------------------------------------


def _user_forms_script() -> None:
    import streamlit as st

    from tests.ui.fakes import EMPLOYEE, OUTSIDER, account
    from ui import people_widgets

    people = {person["id"]: account(person) for person in (EMPLOYEE, OUTSIDER)}
    people_widgets.user_form(people[st.session_state["editing"]])


def test_a_role_picked_for_one_user_does_not_carry_over_to_the_next() -> None:
    fake = FakeClient()
    at = AppTest.from_function(_user_forms_script)
    at.session_state[CLIENT_KEY] = fake
    at.session_state["editing"] = EMPLOYEE["id"]
    at.run()
    _widget(at.selectbox, "Account role").set_value("PROJECT_MANAGER").run()  # never saved

    at.session_state["editing"] = OUTSIDER["id"]
    at.run()

    assert _widget(at.selectbox, "Account role").value == "EMPLOYEE"
    _widget(at.button, "Save").click().run()
    assert fake.called("update_user") == []


def test_the_open_chat_stays_open_when_it_moves_up_the_list() -> None:
    fake = FakeClient(conversations=[{"id": 6, "title": "Newer"}, {"id": 5, "title": "Older"}])
    at = _run(ASSISTANT.path, fake, MANAGER)
    at.selectbox[0].set_value(5).run()

    fake.conversations.reverse()
    at.run()

    assert at.selectbox[0].value == 5


# --- typed text ---------------------------------------------------------------------------------


def test_meeting_notes_survive_a_failed_analysis_and_clear_after_a_success() -> None:
    fake = FakeClient()
    working = fake.submit_meeting
    fake.submit_meeting = _fail(503, "AI is down")  # type: ignore[method-assign]
    at = _run(MEETINGS.path, fake, MANAGER)
    _widget(at.text_input, "Meeting title").input("Sync")
    _widget(at.text_area, "Notes").input("Long notes")
    _widget(at.button, "Analyze notes").click().run()
    assert at.error[0].value == "AI is down"
    assert _widget(at.text_area, "Notes").value == "Long notes"

    fake.submit_meeting = working  # type: ignore[method-assign]
    _widget(at.button, "Analyze notes").click().run()
    assert _widget(at.text_area, "Notes").value == ""


def test_forms_do_not_clear_what_was_typed_before_the_api_accepts_it() -> None:
    """AppTest doesn't emulate `clear_on_submit`, so check that no form with text uses it."""
    screens = UI_DIR.rglob("*.py")
    clearing = [p.name for p in screens if "clear_on_submit=True" in p.read_text(encoding="utf-8")]
    assert clearing == []


def test_the_open_meeting_stays_open_when_another_is_added_and_resets_when_it_is_gone() -> None:
    fake = FakeClient(meetings=[meeting(), meeting(id=61, title="Older")])
    at = _run(MEETINGS.path, fake, MANAGER)
    at.selectbox(key="selected_meeting").set_value(61).run()

    fake.meetings.insert(0, meeting(id=62, title="Newest"))
    at.run()
    assert at.selectbox(key="selected_meeting").value == 61

    fake.meetings = [meeting()]
    at.run()
    assert at.selectbox(key="selected_meeting").value == 60


def test_todays_saved_standup_is_shown_for_editing() -> None:
    today = views.today().isoformat()
    fake = FakeClient(standups=[standup(standup_date=today, content="Already saved")])
    at = _run(STANDUP.path, fake, EMPLOYEE)
    assert _widget(at.text_area, "Your stand-up").value == "Already saved"


# --- client-side checks -------------------------------------------------------------------------


def test_blocking_a_task_asks_for_the_reason_first() -> None:
    fake = FakeClient(user=EMPLOYEE)
    at = popup("ui.task_widgets", "task_details", fake, EMPLOYEE, 7)
    _widget(at.selectbox, "New status").set_value("BLOCKED")
    _widget(at.button, "Update status").click().run()
    assert "what is blocking" in at.warning[0].value
    assert fake.called("change_task_status") == []


def test_employees_create_tasks_for_themselves_by_default() -> None:
    fake = FakeClient(user=EMPLOYEE)
    at = popup("ui.task_widgets", "new_task_form", fake, EMPLOYEE)
    _widget(at.text_input, "Title").input("Test the valve")
    _widget(at.button, "Create task").click().run()
    [(_, fields)] = fake.called("create_task")
    assert fields["assignee_id"] == EMPLOYEE["id"]


def test_editing_keeps_an_assignee_who_left_the_project() -> None:
    fake = FakeClient(tasks=[task(assignee_id=OUTSIDER["id"], status="COMPLETED")])
    at = popup("ui.task_widgets", "task_details", fake, MANAGER, 7)
    editor = _widget(at.selectbox, "Assignee")
    assert views.FORMER_MEMBER in editor.options
    assert editor.value == OUTSIDER["id"]


@pytest.mark.parametrize(
    ("start", "target", "text"),
    [
        ("2026-12-01", "2027-01-31", "01 Dec 2026 → 31 Jan 2027"),
        (None, "2027-01-31", "due 31 Jan 2027"),
        ("2026-12-01", None, "from 01 Dec 2026"),
        (None, None, ""),
    ],
)
def test_project_dates_say_which_date_is_meant(
    start: str | None, target: str | None, text: str
) -> None:
    assert views.project_dates({"start_date": start, "target_date": target}) == text


@pytest.mark.parametrize(
    ("offset", "text"),
    [(-1, "Yesterday"), (0, "Today"), (1, "Tomorrow"), (3, "Sun 27 Dec"), (14, "7 Jan")],
)
def test_dates_read_the_way_people_say_them(offset: int, text: str) -> None:
    today = date(2026, 12, 24)
    assert views.friendly_day(today + timedelta(days=offset), today) == text


def test_far_dates_keep_their_year() -> None:
    assert views.friendly_day(date(2027, 12, 1), date(2026, 12, 24)) == "1 Dec 2027"


def test_finished_work_is_never_called_late() -> None:
    finished = task(due_date="2026-12-20", status="COMPLETED")
    assert views.task_due_text(finished, date(2026, 12, 24)) == ":gray[20 Dec]"
    assert views.due_text("2026-12-23", date(2026, 12, 24)) == ":red[1 day late]"


def test_home_lists_your_projects() -> None:
    at = _run(HOME.path, FakeClient(), MANAGER)
    assert at.button(key=f"project_{PROJECT['id']}").label == "Apollo"


# --- session ------------------------------------------------------------------------------------


def _refresh_script() -> None:
    from ui import session

    session.refresh_user()


def _refreshed(fake: FakeClient) -> AppTest:
    at = AppTest.from_function(_refresh_script)
    at.session_state[CLIENT_KEY] = fake
    at.session_state[USER_KEY] = EMPLOYEE
    return at.run()


def test_a_role_change_shows_without_signing_in_again() -> None:
    promoted = {**EMPLOYEE, "role": "PROJECT_MANAGER"}
    assert _refreshed(FakeClient(user=promoted)).session_state[USER_KEY] == promoted


def test_a_brief_outage_does_not_sign_the_user_out() -> None:
    at = _refreshed(FakeClient(me_error=ApiError(0, "down")))
    assert at.session_state[USER_KEY] == EMPLOYEE


def test_an_expired_session_says_why_the_user_is_signed_out() -> None:
    at = _refreshed(FakeClient(me_error=ApiError(401, "expired")))
    assert USER_KEY not in at.session_state
    assert "session expired" in at.session_state[FLASH_KEY]


# --- home and formatting ------------------------------------------------------------------------


def test_home_shows_open_work() -> None:
    at = _run(HOME.path, FakeClient(), EMPLOYEE)
    assert [(m.label, m.value) for m in at.metric] == [
        ("To do", "2"),
        ("In progress", "1"),
        ("Blocked", "0"),
        ("Overdue", "1"),
    ]
    assert "Fix fuel valve" in [b.label for b in at.button]
    assert ":gray[Apollo]" in [m.value for m in at.markdown]


@pytest.mark.parametrize(
    ("user", "hint"), [(ADMIN, "Create the first one"), (EMPLOYEE, "Ask a project manager")]
)
def test_home_without_projects_says_what_to_do(user: dict[str, Any], hint: str) -> None:
    empty = {**FakeClient().dashboard_data, "projects": []}
    at = _run(HOME.path, FakeClient(dashboard_data=empty), user)
    assert hint in at.info[0].value


def test_times_are_shown_in_the_team_timezone(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(views.TIMEZONE_VARIABLE, "Asia/Kolkata")
    assert views.timestamp("2026-12-19T20:30:00Z") == "20 Dec 2026, 02:00"


def test_dollars_are_escaped_outside_code_only() -> None:
    assert views.plain_dollars("$5 and `$HOME`") == r"\$5 and `$HOME`"


def test_every_screen_has_a_sidebar_section() -> None:
    sections = navigation.by_section(navigation.screens_for(ADMIN))
    assert "" not in sections
    assert sum(map(len, sections.values())) == len(navigation.screens_for(ADMIN))


def test_managers_without_projects_are_sent_to_create_one() -> None:
    fake = FakeClient()
    fake.list_projects = lambda include_archived=False: []  # type: ignore[method-assign]
    at = _run(REPORTS.path, fake, MANAGER)
    assert "Create the first one" in at.info[0].value
