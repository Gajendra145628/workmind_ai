"""Admin: every user account, with role changes and (de)activation. Admins only.

Admins can't change their own role or deactivate themselves (the API refuses it), so the
system can never be left without an admin by accident.
"""

from typing import Any

import streamlit as st

from ui import session, views, widgets
from ui.api_client import ApiError

User = dict[str, Any]


def _summary(users: list[User]) -> None:
    columns = st.columns(4)
    columns[0].metric("Users", len(users))
    for column, role in zip(columns[1:], views.USER_ROLES, strict=True):
        column.metric(views.humanize(role), sum(user["role"] == role for user in users))


def _edit_user_form(target: User, admin: User) -> None:
    if target["id"] == admin["id"]:
        st.info("This is your own account. Ask another admin to change your role or status.")
        return
    with st.form("edit_user"):
        edited = {
            "role": st.selectbox(
                "Role",
                views.USER_ROLES,
                index=views.USER_ROLES.index(target["role"]),
                format_func=views.humanize,
            ),
            "is_active": st.checkbox("Active (can sign in)", value=target["is_active"]),
        }
        if st.form_submit_button("Save", type="primary"):
            _save_user(target, edited)


def _save_user(target: User, edited: dict[str, Any]) -> None:
    changes = views.changed_fields(target, edited)
    if not changes:
        st.info("Nothing changed.")
        return
    widgets.run_action(
        lambda: session.client().update_user(target["id"], changes),
        f"{target['full_name']} updated.",
    )


st.title("🛡️ Admin · Users")
try:
    admin = session.current_user()
    users = session.client().list_users()
    _summary(users)
    st.dataframe(views.user_rows(users), hide_index=True, use_container_width=True)
    st.subheader("Change a user")
    accounts = views.by_id(users)
    target_id = st.selectbox(
        "User",
        list(accounts),
        format_func=lambda i: f"{accounts[i]['full_name']} ({accounts[i]['email']})",
        key="admin_user",
    )
    if target_id is not None:
        _edit_user_form(accounts[target_id], admin)
except ApiError as error:
    session.show_error(error)
