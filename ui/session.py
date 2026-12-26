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
FLASH_KEY = "flash_message"
DEFAULT_API_URL = "http://localhost:8001"


def client() -> WorkMindClient:
    if CLIENT_KEY not in st.session_state:
        api_url = os.environ.get("WORKMIND_API_URL", DEFAULT_API_URL)
        st.session_state[CLIENT_KEY] = WorkMindClient.connect(api_url)
    return st.session_state[CLIENT_KEY]


def current_user() -> dict[str, Any] | None:
    return st.session_state.get(USER_KEY)


def refresh_user() -> None:
    """Reload the signed-in user, so a role change by an admin shows without signing in again."""
    if current_user() is None:
        return
    try:
        st.session_state[USER_KEY] = client().me()
    except ApiError as error:
        if error.is_unauthorized:
            show_error(error)
        # Otherwise the API is briefly unreachable: keep the user; the page reports the problem.


def sign_in(email: str, password: str) -> None:
    st.session_state[USER_KEY] = client().login(email, password)


def sign_out() -> None:
    """Forget the token and everything the previous user saw (chat history, selections)."""
    client().logout()
    for key in list(st.session_state.keys()):
        if key != CLIENT_KEY:
            del st.session_state[key]


def flash(message: str) -> None:
    """Queue a message to show after the next rerun (a toast shown before rerun is lost)."""
    st.session_state[FLASH_KEY] = message


def show_flash() -> None:
    message = st.session_state.pop(FLASH_KEY, None)
    if message:
        st.toast(message)


def show_error(error: ApiError) -> None:
    """Show an API error; an expired token signs the user out so they can log in again."""
    if error.is_unauthorized and current_user() is not None:
        sign_out()
        flash("Your session expired. Please sign in again.")
        st.rerun()
    st.error(error.message)
