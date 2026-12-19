"""Sign in, or create an account (new accounts are employees; an admin can promote them)."""

import streamlit as st

from ui import session
from ui.api_client import ApiError

st.title("🧠 WorkMind AI")
st.caption("Your team's documents, tasks and knowledge in one place.")

sign_in_tab, register_tab = st.tabs(["Sign in", "Create account"])

with sign_in_tab, st.form("sign_in"):
    email = st.text_input("Email")
    password = st.text_input("Password", type="password")
    if st.form_submit_button("Sign in", type="primary"):
        try:
            session.sign_in(email.strip(), password)
        except ApiError as error:
            st.error(error.message)
        else:
            st.rerun()

with register_tab, st.form("register"):
    full_name = st.text_input("Full name")
    new_email = st.text_input("Email", key="register_email")
    new_password = st.text_input("Password (at least 8 characters)", type="password")
    if st.form_submit_button("Create account"):
        try:
            session.client().register(new_email.strip(), full_name.strip(), new_password)
            session.sign_in(new_email.strip(), new_password)
        except ApiError as error:
            st.error(error.message)
        else:
            st.rerun()
