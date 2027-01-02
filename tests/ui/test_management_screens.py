"""Projects, Tasks and Users: the pages, and the content of the pop-ups they open.

AppTest can open a pop-up but not click inside it, so pop-up content is tested through the
plain function that draws it (see `fakes.popup`).
"""

from datetime import timedelta
from typing import Any

from streamlit.testing.v1 import AppTest

from tests.ui.fakes import (
    ADMIN,
    EMPLOYEE,
    MANAGER,
    OUTSIDER,
    PROJECT,
    FakeClient,
    account,
    member,
    popup,
    screen,
    task,
)
from ui import views
from ui.api_client import ApiError
from ui.navigation import ADMIN as USERS_SCREEN
from ui.navigation import PROJECTS, TASKS
from ui.session import FLASH_KEY


def _run(path: str, fake: FakeClient, user: dict[str, Any], **state: Any) -> AppTest:
    at = screen(path, fake, user)
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception, at.exception
    return at


def _labels(elements: Any) -> list[str]:
    return [element.label for element in elements]


def _widget(elements: Any, label: str) -> Any:
    return next(element for element in elements if element.label == label)


def _texts(at: AppTest) -> list[str]:
    return [element.value for element in [*at.markdown, *at.caption]]


# --- projects -----------------------------------------------------------------------------------


def _open_project(fake: FakeClient, user: dict[str, Any]) -> AppTest:
    return _run(PROJECTS.path, fake, user, open_project=PROJECT["id"])


def test_projects_start_as_cards_that_open_and_close() -> None:
    at = _run(PROJECTS.path, FakeClient(), MANAGER)
    assert at.title[0].value == "Projects"
    assert "1 of 4 tasks done · :red[1 overdue]" in _texts(at)

    at.button(key=f"project_{PROJECT['id']}").click().run()
    assert at.title[0].value == "Apollo"

    _widget(at.button, "← All projects").click().run()
    assert at.title[0].value == "Projects"


def test_only_managers_can_create_projects() -> None:
    assert "New project" in _labels(_run(PROJECTS.path, FakeClient(), MANAGER).button)
    assert "New project" not in _labels(_run(PROJECTS.path, FakeClient(), EMPLOYEE).button)


def test_manager_sees_overview_members_and_settings() -> None:
    at = _open_project(FakeClient(), MANAGER)
    assert _labels(at.metric) == ["Tasks", "In progress", "Blocked", "Overdue", "Due soon"]
    assert _labels(at.tabs) == ["Overview", "Members (2)", "Activity", "Settings"]
    assert "Fix fuel valve" in _labels(at.button)  # the overdue task, one click away
    assert _labels(at.button).count("Manage") == 2


def test_employee_can_read_a_project_but_not_manage_it() -> None:
    at = _open_project(FakeClient(), EMPLOYEE)
    assert _labels(at.tabs) == ["Overview", "Members (2)", "Activity"]
    assert not {"Add member", "Manage", "Archive"} & set(_labels(at.button))
    assert "**Al**" in _texts(at)


def test_a_project_that_is_no_longer_visible_falls_back_to_the_cards() -> None:
    at = _run(PROJECTS.path, FakeClient(), EMPLOYEE, open_project=999)
    assert at.title[0].value == "Projects"


def _archived_project_client() -> FakeClient:
    fake = FakeClient()
    archived = {**PROJECT, "archived_at": "2026-12-20T10:00:00Z"}
    fake.list_projects = lambda include_archived=False: [archived]  # type: ignore[method-assign]
    return fake


def test_a_manager_can_restore_an_archived_project() -> None:
    fake = _archived_project_client()
    at = _open_project(fake, MANAGER)
    assert "Settings" not in _labels(at.tabs)
    assert "View tasks" not in _labels(at.button)

    _widget(at.button, "Restore").click().run()

    assert fake.called("restore_project") == [(PROJECT["id"],)]


def test_employees_are_not_offered_restore() -> None:
    at = _open_project(_archived_project_client(), EMPLOYEE)
    assert "Restore" not in _labels(at.button)


def test_create_project_sends_the_form_fields() -> None:
    fake = FakeClient()
    at = popup("ui.project_widgets", "new_project_form", fake, MANAGER)
    _widget(at.button, "Create project").click().run()
    assert at.warning[0].value == "Give the project a name."

    _widget(at.text_input, "Name").input("Gemini")
    _widget(at.button, "Create project").click().run()
    [(fields,)] = fake.called("create_project")
    assert fields["name"] == "Gemini"


def test_add_member_offers_only_people_not_in_the_project() -> None:
    fake = FakeClient()
    at = popup("ui.people_widgets", "add_member_form", fake, MANAGER, PROJECT["id"])
    assert _widget(at.selectbox, "Person").options == ["Ola (ola@example.com)"]
    assert at.radio(key=f"add_role_{OUTSIDER['id']}").options == ["Member"]  # an employee

    _widget(at.button, "Add to project").click().run()

    assert fake.called("add_member") == [(PROJECT["id"], OUTSIDER["id"], "MEMBER")]
    assert at.session_state[FLASH_KEY] == "Ola added as Member."


def test_a_member_role_can_be_changed() -> None:
    fake = FakeClient()
    row = member(MANAGER, "MANAGER")
    at = popup("ui.people_widgets", "member_form", fake, ADMIN, PROJECT["id"], row)
    assert _widget(at.button, "Save role").disabled

    at.radio[0].set_value("MEMBER").run()
    _widget(at.button, "Save role").click().run()

    assert fake.called("change_member_role") == [(PROJECT["id"], MANAGER["id"], "MEMBER")]


def test_removing_a_member_needs_confirmation() -> None:
    fake = FakeClient()
    row = member(EMPLOYEE, "MEMBER")
    at = popup("ui.people_widgets", "member_form", fake, MANAGER, PROJECT["id"], row)
    assert _widget(at.button, "Remove").disabled

    at.checkbox[0].check().run()
    _widget(at.button, "Remove").click().run()

    assert fake.called("remove_member") == [(PROJECT["id"], EMPLOYEE["id"])]


# --- task lists ---------------------------------------------------------------------------------


def test_my_tasks_lists_only_my_work() -> None:
    fake = FakeClient(user=EMPLOYEE, tasks=[task(), task(id=8, assignee_id=MANAGER["id"])])
    at = _run(TASKS.path, fake, EMPLOYEE)
    keys = [button.key for button in at.button]
    assert "open_7" in keys
    assert "open_8" not in keys


def test_filters_reach_the_api_and_the_menu_says_they_are_on() -> None:
    fake = FakeClient()
    at = _run(TASKS.path, fake, MANAGER, task_scope="Project tasks")
    at.checkbox(key="filter_overdue").check().run()
    _, filters = fake.called("list_tasks")[-1]
    assert filters["overdue"] is True
    assert any(p.proto.popover.label == "Filters (1)" for p in at.get("popover"))


def test_the_board_has_a_column_per_status() -> None:
    fake = FakeClient(tasks=[task(), task(id=8, title="B", status="BLOCKED")])
    at = _run(TASKS.path, fake, MANAGER, task_scope="Project tasks")
    _widget(at.radio, "View").set_value("Board").run()
    assert not at.exception, at.exception
    assert ":red-background[Blocked] 1" in _texts(at)
    assert ":green-background[Completed] 0" in _texts(at)


def test_long_lists_are_shown_in_steps() -> None:
    fake = FakeClient(tasks=[task(id=number) for number in range(1, 21)])
    at = _run(TASKS.path, fake, MANAGER, task_scope="Project tasks")
    assert sum((b.key or "").startswith("open_") for b in at.button) == 15
    _widget(at.button, "Show more (5)").click().run()
    assert sum((b.key or "").startswith("open_") for b in at.button) == 20


def test_clicking_a_task_opens_its_details() -> None:
    at = _run(TASKS.path, FakeClient(user=EMPLOYEE), EMPLOYEE)
    at.button(key="open_7").click().run()
    assert not at.exception, at.exception
    assert at.subheader[0].value == "#7 Write launch checklist"


def test_my_tasks_are_grouped_by_urgency() -> None:
    today = views.today()
    tasks = [
        task(id=1, due_date=str(today - timedelta(days=2))),
        task(id=2, due_date=str(today)),
        task(id=3, due_date=str(today + timedelta(days=30))),
        task(id=4, due_date=None),
        task(id=5, due_date=str(today - timedelta(days=9)), status="COMPLETED"),
    ]
    at = _run(TASKS.path, FakeClient(user=EMPLOYEE, tasks=tasks), EMPLOYEE)
    texts = _texts(at)
    headings = [text for text in texts if text.startswith("###")]
    assert [heading.split(" :")[0] for heading in headings] == [
        "### Overdue",
        "### Next 7 days",
        "### Later",
        "### No due date",
    ]
    assert at.expander[0].label == "Completed (1)"
    assert ":red[2 days late]" in texts
    assert ":orange[Today]" in texts


def test_the_next_step_is_one_click_away() -> None:
    tasks = [task(status="IN_PROGRESS"), task(id=8, status="COMPLETED")]
    fake = FakeClient(user=EMPLOYEE, tasks=tasks)
    at = _run(TASKS.path, fake, EMPLOYEE)
    assert "next_8" not in [button.key for button in at.button]
    at.button(key="next_7").click().run()
    assert fake.called("change_task_status") == [(7, "COMPLETED", None)]


def test_tasks_can_be_searched_by_title() -> None:
    fake = FakeClient(user=EMPLOYEE, tasks=[task(), task(id=8, title="Order the valves")])
    at = _run(TASKS.path, fake, EMPLOYEE)
    at.text_input(key="task_search").input("VALVES order").run()
    keys = [button.key for button in at.button]
    assert "open_8" in keys
    assert "open_7" not in keys

    at.text_input(key="task_search").input("nothing like this").run()
    assert at.info[0].value.startswith("No tasks match")


# --- one task -----------------------------------------------------------------------------------


def _details(fake: FakeClient, user: dict[str, Any]) -> AppTest:
    return popup("ui.task_widgets", "task_details", fake, user, fake.tasks[0]["id"])


def test_assignee_moves_task_along_allowed_transitions() -> None:
    fake = FakeClient(user=EMPLOYEE)
    at = _details(fake, EMPLOYEE)
    assert _labels(at.tabs) == ["Update", "History"]  # employees can't edit or archive
    assert _widget(at.selectbox, "New status").options == ["In progress", "Blocked"]

    _widget(at.button, "Update status").click().run()

    assert fake.called("change_task_status") == [(7, "IN_PROGRESS", None)]


def test_manager_can_edit_a_task() -> None:
    fake = FakeClient()
    at = _details(fake, MANAGER)
    assert _labels(at.tabs) == ["Update", "Edit", "History"]
    _widget(at.text_input, "Title").input("New title")
    _widget(at.button, "Save changes").click().run()
    assert fake.called("update_task") == [(7, {"title": "New title"})]


def test_other_peoples_tasks_are_read_only_for_employees() -> None:
    fake = FakeClient(user=EMPLOYEE, tasks=[task(assignee_id=MANAGER["id"])])
    at = _details(fake, EMPLOYEE)
    assert _labels(at.tabs) == ["History"]
    assert at.dataframe[0].value["To"].tolist() == ["To do"]


def test_archived_tasks_are_read_only_even_for_managers() -> None:
    fake = FakeClient(tasks=[task(archived_at="2026-12-20T10:00:00Z")])
    assert _labels(_details(fake, MANAGER).tabs) == ["History"]


# --- users --------------------------------------------------------------------------------------


def test_admin_sees_all_users_and_cannot_edit_their_own_account() -> None:
    at = _run(USERS_SCREEN.path, FakeClient(), ADMIN)
    texts = _texts(at)
    assert "3 people · 1 employee · 1 project manager · 1 admin" in texts
    assert {"ada@example.com", "pat@example.com", "al@example.com"} <= set(texts)
    edit_keys = [b.key for b in at.button if b.label == "Edit"]
    assert edit_keys == [f"edit_{MANAGER['id']}", f"edit_{EMPLOYEE['id']}"]


def test_admin_changes_another_users_role() -> None:
    fake = FakeClient()
    at = popup("ui.people_widgets", "user_form", fake, ADMIN, account(EMPLOYEE))
    _widget(at.selectbox, "Account role").set_value("PROJECT_MANAGER")
    _widget(at.button, "Save").click().run()
    assert fake.called("update_user") == [(EMPLOYEE["id"], {"role": "PROJECT_MANAGER"})]


def test_refused_actions_show_the_api_reason() -> None:
    fake = FakeClient(update_error=ApiError(422, "Cannot remove the last admin"))
    at = popup("ui.people_widgets", "user_form", fake, ADMIN, account(MANAGER))
    _widget(at.selectbox, "Account role").set_value("EMPLOYEE")
    _widget(at.button, "Save").click().run()
    assert at.error[0].value == "Cannot remove the last admin"
    assert FLASH_KEY not in at.session_state


def _deactivate(fake: FakeClient, person: dict[str, Any]) -> AppTest:
    at = popup("ui.people_widgets", "user_form", fake, ADMIN, account(person))
    _widget(at.checkbox, "Active (can sign in)").uncheck()
    _widget(at.button, "Save").click().run()
    assert not at.exception
    return at


def test_deactivating_someone_with_open_tasks_asks_first() -> None:
    fake = FakeClient(work_left={"open_tasks": 4, "only_manager_of": []})
    at = _deactivate(fake, MANAGER)
    assert at.warning[0].value == f"{MANAGER['full_name']} has 4 open tasks. Deactivate anyway?"
    assert fake.called("update_user") == []

    _widget(at.button, "Deactivate anyway").click().run()
    assert fake.called("update_user") == [(MANAGER["id"], {"is_active": False})]


def test_the_only_manager_of_a_project_cannot_be_deactivated_anyway() -> None:
    fake = FakeClient(
        work_left={"open_tasks": 4, "only_manager_of": ["Customer Portal"]},
        update_error=ApiError(422, "Pat is the only manager of Customer Portal."),
    )
    at = _deactivate(fake, MANAGER)
    assert at.error[0].value == "Pat is the only manager of Customer Portal."
    assert "Deactivate anyway" not in _labels(at.button)


def test_deactivating_someone_without_work_needs_no_confirmation() -> None:
    fake = FakeClient()
    at = _deactivate(fake, EMPLOYEE)
    assert not at.warning
    assert fake.called("update_user") == [(EMPLOYEE["id"], {"is_active": False})]


def test_keeping_the_account_active_drops_the_warning() -> None:
    fake = FakeClient(work_left={"open_tasks": 1, "only_manager_of": []})
    at = _deactivate(fake, EMPLOYEE)
    _widget(at.checkbox, "Active (can sign in)").check()
    _widget(at.button, "Save").click().run()
    assert not at.warning
    assert fake.called("update_user") == []
