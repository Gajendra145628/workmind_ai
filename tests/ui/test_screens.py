"""Streamlit screens driven headlessly with AppTest and a fake API client."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from ui import views
from ui.api_client import ApiError
from ui.navigation import ASK, DOCUMENTS, LOGIN, screens_for
from ui.session import CLIENT_KEY, USER_KEY

# Streamlit 1.41 AppTest does not run pages behind st.navigation, so each screen is tested
# on its own and the routing rule is tested through screens_for().
UI_DIR = Path(__file__).resolve().parents[2] / "ui"
TIMEOUT_SECONDS = 30

MANAGER = {"id": 1, "email": "pat@example.com", "full_name": "Pat", "role": "PROJECT_MANAGER"}
EMPLOYEE = {"id": 2, "email": "al@example.com", "full_name": "Al", "role": "EMPLOYEE"}
PROJECT = {"id": 10, "name": "Apollo", "archived_at": None}


def _document(**overrides: Any) -> dict[str, Any]:
    document = {
        "id": 5,
        "filename": "handbook.pdf",
        "status": "READY",
        "chunk_count": 12,
        "size_bytes": 2048,
        "created_at": "2026-12-19T10:30:00Z",
        "error": None,
    }
    return {**document, **overrides}


@dataclass
class FakeClient:
    """Stands in for WorkMindClient; records calls instead of making HTTP requests."""

    user: dict[str, Any] = field(default_factory=lambda: MANAGER)
    documents: list[dict[str, Any]] = field(default_factory=list)
    login_error: ApiError | None = None
    calls: list[tuple[str, tuple[Any, ...]]] = field(default_factory=list)

    def login(self, email: str, password: str) -> dict[str, Any]:
        self.calls.append(("login", (email, password)))
        if self.login_error:
            raise self.login_error
        return self.user

    def logout(self) -> None:
        self.calls.append(("logout", ()))

    def list_projects(self) -> list[dict[str, Any]]:
        return [PROJECT]

    def list_members(self, project_id: int) -> list[dict[str, Any]]:
        return [
            {"user_id": MANAGER["id"], "project_role": "MANAGER"},
            {"user_id": EMPLOYEE["id"], "project_role": "MEMBER"},
        ]

    def list_documents(self, project_id: int) -> list[dict[str, Any]]:
        return self.documents

    def ask(self, question: str, project_id: int | None) -> dict[str, Any]:
        self.calls.append(("ask", (question, project_id)))
        source = {
            "number": 1,
            "cited": True,
            "document_name": "handbook.pdf",
            "page": 3,
            "section": None,
            "excerpt": "We deploy on Fridays.",
        }
        return {"answer": "Fridays [1].", "grounded": True, "sources": [source]}


def _screen(path: str, fake: FakeClient, user: dict[str, Any] | None = None) -> AppTest:
    at = AppTest.from_file(str(UI_DIR / path), default_timeout=TIMEOUT_SECONDS)
    at.session_state[CLIENT_KEY] = fake
    if user is not None:
        at.session_state[USER_KEY] = user
    return at


# --- routing ------------------------------------------------------------------------------------


def test_signed_out_visitors_can_only_open_login() -> None:
    assert screens_for(None) == [LOGIN]
    assert screens_for(EMPLOYEE) == [ASK, DOCUMENTS]
    assert all((UI_DIR / screen.path).is_file() for screen in (LOGIN, ASK, DOCUMENTS))


# --- login --------------------------------------------------------------------------------------


def _submit_login(at: AppTest, email: str, password: str) -> None:
    at.text_input[0].input(email)
    at.text_input[1].input(password)
    at.button[0].click().run()


def test_login_screen_offers_sign_in_and_registration() -> None:
    at = _screen(LOGIN.path, FakeClient()).run()
    assert not at.exception
    assert at.title[0].value == "🧠 WorkMind AI"
    assert [tab.label for tab in at.tabs] == ["Sign in", "Create account"]


def test_successful_login_stores_the_user() -> None:
    fake = FakeClient()
    at = _screen(LOGIN.path, fake).run()
    _submit_login(at, "pat@example.com ", "secret-pass")

    assert ("login", ("pat@example.com", "secret-pass")) in fake.calls
    assert at.session_state[USER_KEY] == MANAGER


def test_failed_login_shows_the_api_message() -> None:
    fake = FakeClient(login_error=ApiError(401, "Incorrect email or password"))
    at = _screen(LOGIN.path, fake).run()
    _submit_login(at, "pat@example.com", "nope")

    assert at.error[0].value == "Incorrect email or password"
    assert USER_KEY not in at.session_state


# --- ask ----------------------------------------------------------------------------------------


def test_question_shows_answer_with_cited_sources() -> None:
    fake = FakeClient()
    at = _screen(ASK.path, fake, MANAGER).run()
    at.chat_input[0].set_value("When do we deploy?").run()

    assert not at.exception
    assert ("ask", ("When do we deploy?", None)) in fake.calls
    assert [m.markdown[0].value for m in at.chat_message] == ["When do we deploy?", "Fridays [1]."]
    assert "[1] handbook.pdf · page 3" in at.chat_message[1].expander[0].markdown[0].value


def test_expired_session_signs_the_user_out() -> None:
    fake = FakeClient()
    fake.list_projects = _raise(ApiError(401, "Token expired"))  # type: ignore[method-assign]
    at = _screen(ASK.path, fake, MANAGER).run()

    assert USER_KEY not in at.session_state
    assert ("logout", ()) in fake.calls


def _raise(error: ApiError):
    def _fail(*_: Any) -> Any:
        raise error

    return _fail


# --- documents ----------------------------------------------------------------------------------


def _documents_screen(fake: FakeClient, user: dict[str, Any]) -> AppTest:
    at = _screen(DOCUMENTS.path, fake, user).run()
    assert not at.exception
    return at


def test_manager_sees_uploader_and_document_table() -> None:
    at = _documents_screen(FakeClient(documents=[_document()]), MANAGER)
    assert at.title[0].value == "📄 Documents"
    assert len(at.get("file_uploader")) == 1
    assert at.dataframe[0].value["Name"].tolist() == ["handbook.pdf"]
    assert at.expander[0].label == "Manage a document"


def test_employee_can_view_but_not_manage() -> None:
    at = _documents_screen(FakeClient(documents=[_document()]), EMPLOYEE)
    assert len(at.get("file_uploader")) == 0
    assert len(at.dataframe) == 1
    assert len(at.expander) == 0


def test_failed_documents_show_the_reason() -> None:
    failed = _document(status="FAILED", error="No text could be extracted")
    at = _documents_screen(FakeClient(documents=[failed]), EMPLOYEE)
    row = at.dataframe[0].value.iloc[0]
    assert (row["Status"], row["Problem"]) == ("🔴 Failed", "No text could be extracted")


def test_processing_documents_show_refresh_notice() -> None:
    at = _documents_screen(FakeClient(documents=[_document(status="PROCESSING")]), EMPLOYEE)
    assert any("Refreshing" in caption.value for caption in at.caption)


def test_empty_project_says_so() -> None:
    at = _documents_screen(FakeClient(), EMPLOYEE)
    assert at.info[0].value == "No documents in this project yet."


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
