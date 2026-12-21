"""Projects, Tasks and Admin screens, driven with AppTest and a fake API client."""

from typing import Any

from streamlit.testing.v1 import AppTest

from tests.ui.fakes import ADMIN, EMPLOYEE, MANAGER, OUTSIDER, PROJECT, FakeClient, screen, task
from ui.api_client import ApiError
from ui.navigation import ADMIN as ADMIN_SCREEN
from ui.navigation import PROJECTS, TASKS
from ui.session import FLASH_KEY


def _run(path: str, fake: FakeClient, user: dict[str, Any]) -> AppTest:
    at = screen(path, fake, user).run()
    assert not at.exception, at.exception
    return at


def _labels(elements: Any) -> list[str]:
    return [element.label for element in elements]


def _button(at: AppTest, label: str) -> Any:
    return next(b for b in at.button if b.label == label)


# --- projects -----------------------------------------------------------------------------------


def test_manager_sees_progress_create_form_and_settings() -> None:
    at = _run(PROJECTS.path, FakeClient(), MANAGER)

    assert at.subheader[0].value == "Apollo"
    assert _labels(at.metric) == ["Tasks", "In progress", "Blocked", "Overdue", "Due soon"]
    assert at.error[0].value == "Overdue: Fix fuel valve"
    assert "New project" in _labels(at.expander)
    assert _labels(at.tabs) == ["Members", "Settings"]


def test_employee_sees_progress_and_members_only() -> None:
    at = _run(PROJECTS.path, FakeClient(), EMPLOYEE)

    assert "New project" not in _labels(at.expander)
    assert _labels(at.tabs) == ["Members"]
    assert at.dataframe[0].value["Name"].tolist() == ["Pat", "Al"]
    assert not [b for b in at.button if b.label == "Archive"]


def test_add_member_offers_only_people_not_in_the_project() -> None:
    fake = FakeClient()
    at = _run(PROJECTS.path, fake, MANAGER)

    person = next(s for s in at.selectbox if s.label == "Person")
    assert person.options == ["Ola (ola@example.com)"]
    _button(at, "Add").click().run()

    assert fake.called("add_member") == [(PROJECT["id"], OUTSIDER["id"], "MEMBER")]
    assert at.session_state[FLASH_KEY] == "Ola added as Member."


def test_create_project_sends_the_form_fields() -> None:
    fake = FakeClient()
    at = _run(PROJECTS.path, fake, MANAGER)
    next(t for t in at.text_input if t.label == "Name").input("Gemini")
    _button(at, "Create project").click().run()

    [(fields,)] = fake.called("create_project")
    assert fields["name"] == "Gemini"


# --- tasks --------------------------------------------------------------------------------------


def _project_tasks(fake: FakeClient, user: dict[str, Any]) -> AppTest:
    at = _run(TASKS.path, fake, user)
    at.radio[0].set_value("Project tasks").run()
    assert not at.exception, at.exception
    return at


def test_my_tasks_lists_only_my_work() -> None:
    fake = FakeClient(user=EMPLOYEE, tasks=[task(), task(id=8, assignee_id=MANAGER["id"])])
    at = _run(TASKS.path, fake, EMPLOYEE)

    assert at.dataframe[0].value["ID"].tolist() == [7]
    assert "**Change status**" in [m.value for m in at.markdown]


def test_assignee_moves_task_along_allowed_transitions() -> None:
    fake = FakeClient(user=EMPLOYEE)
    at = _project_tasks(fake, EMPLOYEE)

    new_status = next(s for s in at.selectbox if s.label == "New status")
    assert new_status.options == ["In progress", "Blocked"]
    _button(at, "Update status").click().run()

    assert fake.called("change_task_status") == [(7, "IN_PROGRESS", None)]


def test_employee_cannot_edit_or_archive_tasks() -> None:
    at = _project_tasks(FakeClient(user=EMPLOYEE), EMPLOYEE)
    assert "Edit or archive" not in _labels(at.expander)


def test_manager_can_edit_and_filters_reach_the_api() -> None:
    fake = FakeClient()
    at = _project_tasks(fake, MANAGER)
    assert "Edit or archive" in _labels(at.expander)

    at.checkbox[0].check().run()  # "Overdue only"

    _, filters = fake.called("list_tasks")[-1]
    assert filters["overdue"] is True


def test_other_peoples_tasks_are_read_only_for_employees() -> None:
    fake = FakeClient(user=EMPLOYEE, tasks=[task(assignee_id=MANAGER["id"])])
    at = _project_tasks(fake, EMPLOYEE)
    assert "**Change status**" not in [m.value for m in at.markdown]
    assert at.dataframe[-1].value["To"].tolist() == ["To do"]  # history still visible


# --- admin --------------------------------------------------------------------------------------


def test_admin_sees_all_users_with_role_counts() -> None:
    at = _run(ADMIN_SCREEN.path, FakeClient(), ADMIN)

    assert at.dataframe[0].value["Email"].tolist() == [
        "ada@example.com",
        "pat@example.com",
        "al@example.com",
    ]
    assert [m.value for m in at.metric] == ["3", "1", "1", "1"]


def test_admin_cannot_edit_their_own_account() -> None:
    at = _run(ADMIN_SCREEN.path, FakeClient(), ADMIN)
    assert "your own account" in at.info[0].value


def test_admin_changes_another_users_role() -> None:
    fake = FakeClient()
    at = _run(ADMIN_SCREEN.path, fake, ADMIN)
    at.selectbox(key="admin_user").set_value(EMPLOYEE["id"]).run()
    next(s for s in at.selectbox if s.label == "Role").set_value("PROJECT_MANAGER")
    _button(at, "Save").click().run()

    assert fake.called("update_user") == [(EMPLOYEE["id"], {"role": "PROJECT_MANAGER"})]


def test_refused_actions_show_the_api_reason() -> None:
    fake = FakeClient()

    def _refuse(user_id: int, changes: dict[str, Any]) -> dict[str, Any]:
        raise ApiError(422, "Cannot remove the last admin")

    fake.update_user = _refuse  # type: ignore[method-assign]
    at = _run(ADMIN_SCREEN.path, fake, ADMIN)
    at.selectbox(key="admin_user").set_value(MANAGER["id"]).run()
    next(s for s in at.selectbox if s.label == "Role").set_value("EMPLOYEE")
    _button(at, "Save").click().run()

    assert at.error[0].value == "Cannot remove the last admin"
    assert FLASH_KEY not in at.session_state
