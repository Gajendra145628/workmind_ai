"""Users: every account, with role changes and (de)activation. Admins only.

Admins can't change their own role or deactivate themselves (the API refuses it), so the
system can never be left without an admin by accident.
"""

from typing import Any

import streamlit as st

from ui import people_widgets, session, views, widgets
from ui.api_client import ApiError

User = dict[str, Any]
ROW_WIDTHS = [3, 2, 1.4, 1]


def _user_row(user: User, admin: User) -> None:
    person, role, state, action = widgets.list_row(f"user_{user['id']}", ROW_WIDTHS)
    person.markdown(f"**{user['full_name']}**")
    person.caption(user["email"])
    role.markdown(views.role_pill(user["role"]))
    state.markdown(views.active_pill(user))
    if user["id"] == admin["id"]:
        action.caption("You")
    elif action.button("Edit", key=f"edit_{user['id']}", use_container_width=True):
        people_widgets.open_user_editor(user)


widgets.page_header(
    "Users", "Account roles apply everywhere. Roles inside a project are set on the project."
)
try:
    admin = session.current_user()
    users = session.client().list_users()
    st.caption(views.people_count(users))
    with widgets.list_card("users"):
        widgets.list_heading(["Person", "Account role", "Status", ""], ROW_WIDTHS)
        for user in widgets.first_page(users, "users"):
            _user_row(user, admin)
    widgets.show_more_button(users, "users")
except ApiError as error:
    session.show_error(error)
