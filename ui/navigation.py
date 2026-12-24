"""Which screens a visitor can open. Kept free of Streamlit calls so it's unit-testable."""

from dataclasses import dataclass
from typing import Any

from ui.views import ROLE_ADMIN


@dataclass(frozen=True)
class Screen:
    path: str  # relative to ui/app.py, as st.Page expects
    title: str
    icon: str
    default: bool = False


LOGIN = Screen("screens/login.py", "Sign in", "🔐", default=True)
ASSISTANT = Screen("screens/assistant.py", "Assistant", "💬", default=True)
STANDUP = Screen("screens/standup.py", "Stand-up", "🗓️")
PROJECTS = Screen("screens/projects.py", "Projects", "📁")
TASKS = Screen("screens/tasks.py", "Tasks", "✅")
MEETINGS = Screen("screens/meetings.py", "Meetings", "📝")
REPORTS = Screen("screens/reports.py", "Reports", "📊")
DOCUMENTS = Screen("screens/documents.py", "Documents", "📄")
ADMIN = Screen("screens/admin.py", "Admin", "🛡️")

MEMBER_SCREENS = [ASSISTANT, STANDUP, PROJECTS, TASKS, MEETINGS, REPORTS, DOCUMENTS]


def screens_for(user: dict[str, Any] | None) -> list[Screen]:
    """Signed-out visitors only see login; the Admin screen is listed only for admins."""
    if user is None:
        return [LOGIN]
    if user["role"] == ROLE_ADMIN:
        return [*MEMBER_SCREENS, ADMIN]
    return MEMBER_SCREENS
