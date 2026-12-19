"""Per-browser-session state: the API client (holding the token) and the signed-in user.

Everything lives in `st.session_state`, so each browser tab has its own login and nothing is
written to disk. Tests put a fake client under `CLIENT_KEY` before the app runs.
"""

import os
from typing import Any

import streamlit as st

from ui.api_client import ApiError, WorkMindClient

CLIENT_KEY = "api_client"
USER_KEY = "user"
DEFAULT_API_URL = "http://localhost:8001"


def client() -> WorkMindClient:
    if CLIENT_KEY not in st.session_state:
        api_url = os.environ.get("WORKMIND_API_URL", DEFAULT_API_URL)
        st.session_state[CLIENT_KEY] = WorkMindClient.connect(api_url)
    return st.session_state[CLIENT_KEY]


def current_user() -> dict[str, Any] | None:
    return st.session_state.get(USER_KEY)


def sign_in(email: str, password: str) -> None:
    st.session_state[USER_KEY] = client().login(email, password)


def sign_out() -> None:
    client().logout()
    st.session_state.pop(USER_KEY, None)


def show_error(error: ApiError) -> None:
    """Show an API error; an expired token signs the user out so they can log in again."""
    if error.is_unauthorized and current_user() is not None:
        sign_out()
        st.warning("Your session expired. Please sign in again.")
        st.rerun()
    st.error(error.message)
