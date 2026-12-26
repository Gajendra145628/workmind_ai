"""Pop-ups about people: a project's members, and user accounts (admins)."""

from typing import Any

import streamlit as st

from ui import session, views, widgets

Member = dict[str, Any]
User = dict[str, Any]


# --- project members ----------------------------------------------------------------------------


@st.dialog("Add a member")
def add_member(project_id: int) -> None:
    with widgets.api_errors_shown():
        add_member_form(project_id)


def add_member_form(project_id: int) -> None:
    existing = {member["user_id"] for member in session.client().list_members(project_id)}
    people = {u["id"]: u for u in session.client().user_directory() if u["id"] not in existing}
    if not people:
        st.info("Everyone with an account is already in this project.")
        return
    labels = {i: f"{person['full_name']} ({person['email']})" for i, person in people.items()}
    person = people[widgets.remembered_select("Person", labels, "add_member_person")]
    role = _role_radio(person["role"], key=f"add_role_{person['id']}")
    if st.button("Add to project", type="primary"):
        widgets.run_action(
            lambda: session.client().add_member(project_id, person["id"], role),
            f"{person['full_name']} added as {views.humanize(role)}.",
        )


@st.dialog("Manage member")
def manage_member(project_id: int, member: Member) -> None:
    with widgets.api_errors_shown():
        member_form(project_id, member)


def member_form(project_id: int, member: Member) -> None:
    st.subheader(member["full_name"])
    joined = views.timestamp(member["created_at"])
    st.caption(f"{views.humanize(member['account_role'])} account · in this project since {joined}")
    _change_role(project_id, member)
    st.divider()
    _remove_member(project_id, member)


def _change_role(project_id: int, member: Member) -> None:
    current = member["project_role"]
    key = f"role_{project_id}_{member['user_id']}_{current}"
    role = _role_radio(member["account_role"], key, current)
    if st.button("Save role", type="primary", disabled=role == current):
        widgets.run_action(
            lambda: session.client().change_member_role(project_id, member["user_id"], role),
            f"{member['full_name']} is now {views.humanize(role)}.",
        )


def _role_radio(account_role: str, key: str, current: str = views.PROJECT_ROLE_MEMBER) -> str:
    """Only the roles this person may hold, so the API never has to refuse the choice."""
    roles = views.project_roles_for(account_role)
    role = st.radio(
        "Role in this project",
        roles,
        index=roles.index(current) if current in roles else 0,
        horizontal=True,
        format_func=views.humanize,
        key=key,
    )
    if account_role == views.ROLE_EMPLOYEE:
        st.caption("To make an employee a manager, an admin first changes their account role.")
    return role


def _remove_member(project_id: int, member: Member) -> None:
    confirmed = st.checkbox(f"Yes, remove {member['full_name']} from this project")
    if st.button("Remove", disabled=not confirmed):
        widgets.run_action(
            lambda: session.client().remove_member(project_id, member["user_id"]),
            f"{member['full_name']} removed.",
        )


# --- user accounts ------------------------------------------------------------------------------


@st.dialog("Edit user")
def edit_user(user: User) -> None:
    with widgets.api_errors_shown():
        user_form(user)


def user_form(user: User) -> None:
    st.subheader(user["full_name"])
    st.caption(user["email"])
    # Keyed per user: otherwise a role picked for one person carries over to the next.
    with st.form(f"edit_user_{user['id']}"):
        role = st.selectbox(
            "Account role",
            views.USER_ROLES,
            index=views.USER_ROLES.index(user["role"]),
            format_func=views.humanize,
        )
        is_active = st.checkbox("Active (can sign in)", value=user["is_active"])
        if st.form_submit_button("Save", type="primary"):
            _save_user(user, {"role": role, "is_active": is_active})


def _save_user(user: User, edited: dict[str, Any]) -> None:
    changes = views.changed_fields(user, edited)
    if not changes:
        st.info("Nothing changed.")
        return
    widgets.run_action(
        lambda: session.client().update_user(user["id"], changes), f"{user['full_name']} updated."
    )
