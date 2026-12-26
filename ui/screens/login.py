"""Sign in, or create an account (new accounts are employees; an admin can promote them)."""

import streamlit as st

from ui import session
from ui.api_client import ApiError

MIN_PASSWORD_LENGTH = 8


def _sign_in_form() -> None:
    with st.form("sign_in"):
        email = st.text_input("Email")
        password = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in", type="primary", use_container_width=True):
            _sign_in(email.strip(), password)


def _sign_in(email: str, password: str) -> None:
    if not email or not password:
        st.warning("Enter your email and password.")
        return
    try:
        session.sign_in(email, password)
    except ApiError as error:
        st.error(error.message)
    else:
        st.rerun()


def _register_form() -> None:
    with st.form("register"):
        full_name = st.text_input("Full name")
        email = st.text_input("Email", key="register_email")
        password = st.text_input(
            f"Password (at least {MIN_PASSWORD_LENGTH} characters)", type="password"
        )
        repeated = st.text_input("Repeat password", type="password")
        if st.form_submit_button("Create account", type="primary", use_container_width=True):
            problem = _registration_problem(full_name, password, repeated)
            if problem:
                st.warning(problem)
            else:
                _register(full_name.strip(), email.strip(), password)
    st.caption("New accounts start as Employee. An admin can change your role.")


def _registration_problem(full_name: str, password: str, repeated: str) -> str:
    """What to fix before the form can be sent, or an empty string."""
    if not full_name.strip():
        return "Enter your full name."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"The password needs at least {MIN_PASSWORD_LENGTH} characters."
    if password != repeated:
        return "The two passwords don't match."
    return ""


def _register(full_name: str, email: str, password: str) -> None:
    try:
        session.client().register(email, full_name, password)
        session.sign_in(email, password)
    except ApiError as error:
        st.error(error.message)
    else:
        st.rerun()


_, center, _ = st.columns([1, 1.3, 1])
with center:
    st.title("WorkMind AI")
    st.caption("Your team's documents, tasks and knowledge in one place.")
    sign_in_tab, register_tab = st.tabs(["Sign in", "Create account"])
    with sign_in_tab:
        _sign_in_form()
    with register_tab:
        _register_form()
