"""Which screens a visitor can open. Kept free of Streamlit calls so it's unit-testable."""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Screen:
    path: str  # relative to ui/app.py, as st.Page expects
    title: str
    icon: str
    default: bool = False


LOGIN = Screen("screens/login.py", "Sign in", "🔐", default=True)
ASK = Screen("screens/ask.py", "Ask documents", "💬", default=True)
DOCUMENTS = Screen("screens/documents.py", "Documents", "📄")


def screens_for(user: dict[str, Any] | None) -> list[Screen]:
    return [LOGIN] if user is None else [ASK, DOCUMENTS]
