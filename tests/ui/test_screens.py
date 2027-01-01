"""Login, Assistant and Documents screens, plus routing and view helpers."""

from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from tests.ui.fakes import (
    ADMIN,
    EMPLOYEE,
    MANAGER,
    UI_DIR,
    FakeClient,
    action,
    chat_message,
    document,
    screen,
)
from ui import navigation, views
from ui.api_client import ApiError
from ui.navigation import ASSISTANT, DOCUMENTS, LOGIN, screens_for
from ui.session import CLIENT_KEY, USER_KEY

# --- routing ------------------------------------------------------------------------------------


def test_signed_out_visitors_can_only_open_login() -> None:
    assert screens_for(None) == [LOGIN]


def test_admin_screen_is_listed_only_for_admins() -> None:
    assert navigation.ADMIN not in screens_for(MANAGER)
    assert navigation.ADMIN not in screens_for(EMPLOYEE)
    assert screens_for(ADMIN)[-1] == navigation.ADMIN


def test_every_screen_file_exists() -> None:
    assert all((UI_DIR / s.path).is_file() for s in [LOGIN, *screens_for(ADMIN)])


# --- login --------------------------------------------------------------------------------------


def _submit_login(at: AppTest, email: str, password: str) -> None:
    at.text_input[0].input(email)
    at.text_input[1].input(password)
    at.button[0].click().run()


def test_login_screen_offers_sign_in_and_registration() -> None:
    at = screen(LOGIN.path, FakeClient()).run()
    assert not at.exception
    assert at.title[0].value == "WorkMind AI"
    assert [tab.label for tab in at.tabs] == ["Sign in", "Create account"]


def test_successful_login_stores_the_user() -> None:
    fake = FakeClient()
    at = screen(LOGIN.path, fake).run()
    _submit_login(at, "pat@example.com ", "secret-pass")

    assert fake.called("login") == [("pat@example.com", "secret-pass")]
    assert at.session_state[USER_KEY] == MANAGER


def test_failed_login_shows_the_api_message() -> None:
    fake = FakeClient(login_error=ApiError(401, "Incorrect email or password"))
    at = screen(LOGIN.path, fake).run()
    _submit_login(at, "pat@example.com", "nope")

    assert at.error[0].value == "Incorrect email or password"
    assert USER_KEY not in at.session_state


# --- assistant ----------------------------------------------------------------------------------


def test_first_question_starts_a_conversation_and_shows_the_answer() -> None:
    fake = FakeClient()
    at = screen(ASSISTANT.path, fake, MANAGER).run()
    at.chat_input[0].set_value("When do we deploy?").run()

    assert not at.exception
    assert fake.called("start_conversation") == [()]
    assert fake.called("send_message") == [(42, "When do we deploy?")]
    assert at.selectbox[0].value == 42  # the new conversation is now selected
    # AppTest keeps the pre-rerun echo of the question as a stale trailing element; only
    # the conversation loaded after the rerun matters here.
    stored = [m.markdown[0].value for m in at.chat_message[:2]]
    assert stored == ["When do we deploy?", "Fridays [1]."]
    assert "[1] handbook.pdf · page 3" in at.chat_message[1].expander[0].markdown[0].value


def test_new_chat_shows_examples_and_loads_nothing() -> None:
    fake = FakeClient(conversations=[{"id": 5, "title": "Old chat"}])
    at = screen(ASSISTANT.path, fake, MANAGER).run()

    assert at.selectbox[0].value == views.NEW_CHAT
    assert at.selectbox[0].options == ["New chat", "Old chat"]
    assert "What are my overdue tasks?" in [b.label for b in at.button]
    assert fake.called("conversation_messages") == []


def test_clicking_an_example_asks_it() -> None:
    fake = FakeClient()
    at = screen(ASSISTANT.path, fake, MANAGER).run()
    at.button[0].click().run()
    assert fake.called("send_message") == [(42, "What are my overdue tasks?")]


def test_admins_get_examples_about_the_whole_company() -> None:
    at = screen(ASSISTANT.path, FakeClient(), ADMIN).run()
    assert at.button[0].label == "Who has the most open tasks?"


def _with_proposal(status: str) -> AppTest:
    reply = chat_message("ASSISTANT", "Please confirm.", actions=[action(status=status)])
    fake = FakeClient(conversations=[{"id": 5, "title": "Tasks"}], messages=[reply])
    at = screen(ASSISTANT.path, fake, EMPLOYEE).run()
    at.selectbox[0].set_value(5).run()
    return at


def test_pending_proposal_can_be_confirmed() -> None:
    at = _with_proposal("PENDING")
    fake: FakeClient = at.session_state[CLIENT_KEY]

    assert "from TODO to IN_PROGRESS" in at.chat_message[0].markdown[1].value
    at.button(key="confirm_30").click().run()

    assert fake.called("confirm_action") == [(30,)]
    assert not at.exception


def test_pending_proposal_can_be_rejected() -> None:
    at = _with_proposal("PENDING")
    fake: FakeClient = at.session_state[CLIENT_KEY]

    at.button(key="reject_30").click().run()

    assert fake.called("reject_action") == [(30,)]


def test_resolved_proposal_shows_its_outcome_without_buttons() -> None:
    at = _with_proposal("CONFIRMED")

    assert at.chat_message[0].caption[0].value == "Confirmed"
    assert not [b for b in at.button if b.key and b.key.startswith("confirm_")]


def test_assistant_error_is_shown() -> None:
    fake = FakeClient()
    fake.send_message = _raise(ApiError(503, "The AI service is unavailable"))  # type: ignore[method-assign]
    at = screen(ASSISTANT.path, fake, MANAGER).run()
    at.chat_input[0].set_value("hello").run()

    assert at.error[0].value == "The AI service is unavailable"


def test_expired_session_signs_the_user_out_and_clears_state() -> None:
    fake = FakeClient()
    fake.list_conversations = _raise(ApiError(401, "Token expired"))  # type: ignore[method-assign]
    at = screen(ASSISTANT.path, fake, MANAGER)
    at.session_state["leftover"] = "previous user's data"
    at.run()

    assert USER_KEY not in at.session_state
    assert "leftover" not in at.session_state
    assert fake.called("logout") == [()]


def test_action_badges() -> None:
    assert views.action_badge({"status": "PENDING"}) == "Waiting for your OK"
    assert views.action_badge({"status": "SOMETHING_NEW"}) == "Something new"


def _raise(error: ApiError):
    def _fail(*_: Any, **__: Any) -> Any:
        raise error

    return _fail


# --- documents ----------------------------------------------------------------------------------


def _documents_screen(fake: FakeClient, user: dict[str, Any]) -> AppTest:
    at = screen(DOCUMENTS.path, fake, user).run()
    assert not at.exception
    return at


def test_manager_sees_uploader_and_document_table() -> None:
    at = _documents_screen(FakeClient(documents=[document()]), MANAGER)
    assert at.title[0].value == "Documents"
    assert "**handbook.pdf**" in [m.value for m in at.markdown]
    assert {"Upload", "Re-index", "Delete"} <= {b.label for b in at.button}


def test_employee_can_view_but_not_manage() -> None:
    at = _documents_screen(FakeClient(documents=[document()]), EMPLOYEE)
    assert "**handbook.pdf**" in [m.value for m in at.markdown]
    assert len(at.button) == 0


def test_failed_documents_show_the_reason() -> None:
    failed = document(status="FAILED", error="No text could be extracted")
    at = _documents_screen(FakeClient(documents=[failed]), EMPLOYEE)
    assert ":red-background[Failed]" in [m.value for m in at.markdown]
    assert "No text could be extracted" in [c.value for c in at.caption]


def _upload_script(names: list[str]) -> None:
    from types import SimpleNamespace

    from ui import document_widgets

    files = [SimpleNamespace(name=name, getvalue=lambda: b"text") for name in names]
    document_widgets.upload_all(10, files)


def test_a_refused_file_does_not_stop_the_others() -> None:
    fake = FakeClient(refused_files=["empty.txt"])
    at = AppTest.from_function(_upload_script, kwargs={"names": ["empty.txt", "notes.txt"]})
    at.session_state[CLIENT_KEY] = fake
    at.run()
    assert fake.called("upload_document") == [(10, "notes.txt")]
    assert at.error[0].value == "empty.txt: The file is empty"


def test_processing_documents_show_refresh_notice() -> None:
    at = _documents_screen(FakeClient(documents=[document(status="PROCESSING")]), EMPLOYEE)
    assert any("Refreshing" in caption.value for caption in at.caption)


def test_empty_project_says_so() -> None:
    at = _documents_screen(FakeClient(), EMPLOYEE)
    assert at.info[0].value.startswith("No documents in this project yet.")


# --- view helpers -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("size", "expected"), [(512, "512 B"), (2048, "2.0 KB"), (5 * 1024**2, "5.0 MB")]
)
def test_human_size(size: int, expected: str) -> None:
    assert views.human_size(size) == expected


def test_source_label_variants() -> None:
    base = {"number": 2, "document_name": "notes.md", "page": None, "section": None}
    assert views.source_label(base) == "[2] notes.md"
    assert views.source_label({**base, "section": "Deploy"}) == "[2] notes.md · Deploy"
    assert views.source_label({**base, "page": 4}) == "[2] notes.md · page 4"


def test_changed_fields_keeps_only_edits() -> None:
    original = {"name": "Apollo", "status": "ACTIVE", "id": 1}
    edited = {"name": "Apollo", "status": "ON_HOLD"}
    assert views.changed_fields(original, edited) == {"status": "ON_HOLD"}


def test_allowed_transitions_match_backend_rules() -> None:
    from app.models.task import TaskStatus

    for status, targets in views.ALLOWED_TRANSITIONS.items():
        task = _task_in(TaskStatus(status))
        expected = [t.value for t in TaskStatus if t.value != status and task.can_transition_to(t)]
        assert sorted(targets) == sorted(expected), status


def _task_in(status: Any) -> Any:
    from app.models.task import Task

    return Task(status=status)
