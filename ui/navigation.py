"""Which screens a visitor can open. Kept free of Streamlit calls so it's unit-testable."""

from dataclasses import dataclass
from typing import Any

from ui.views import ROLE_ADMIN

DAILY = "My day"
WORK = "Projects"
KNOWLEDGE = "Knowledge"
SETTINGS = "Administration"


@dataclass(frozen=True)
class Screen:
    path: str  # relative to ui/app.py, as st.Page expects
    title: str
    icon: str
    section: str = ""
    default: bool = False


LOGIN = Screen("screens/login.py", "Sign in", ":material/lock:", default=True)
HOME = Screen("screens/home.py", "Home", ":material/home:", DAILY, default=True)
ASSISTANT = Screen("screens/assistant.py", "Assistant", ":material/forum:", DAILY)
STANDUP = Screen("screens/standup.py", "Stand-up", ":material/edit_calendar:", DAILY)
PROJECTS = Screen("screens/projects.py", "Projects", ":material/folder:", WORK)
TASKS = Screen("screens/tasks.py", "Tasks", ":material/task_alt:", WORK)
MEETINGS = Screen("screens/meetings.py", "Meetings", ":material/groups:", WORK)
REPORTS = Screen("screens/reports.py", "Reports", ":material/monitoring:", WORK)
DOCUMENTS = Screen("screens/documents.py", "Documents", ":material/description:", KNOWLEDGE)
ADMIN = Screen("screens/admin.py", "Users", ":material/manage_accounts:", SETTINGS)

MEMBER_SCREENS = [HOME, ASSISTANT, STANDUP, PROJECTS, TASKS, MEETINGS, REPORTS, DOCUMENTS]


def screens_for(user: dict[str, Any] | None) -> list[Screen]:
    """Signed-out visitors only see login; the Users screen is listed only for admins."""
    if user is None:
        return [LOGIN]
    if user["role"] == ROLE_ADMIN:
        return [*MEMBER_SCREENS, ADMIN]
    return MEMBER_SCREENS


def by_section(screens: list[Screen]) -> dict[str, list[Screen]]:
    """Screens grouped under their sidebar heading, keeping their order."""
    sections: dict[str, list[Screen]] = {}
    for screen in screens:
        sections.setdefault(screen.section, []).append(screen)
    return sections
