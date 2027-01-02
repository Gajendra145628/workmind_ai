"""Accounts, roles and project members."""

from ui.views.text import Row, humanize, plural

ROLE_EMPLOYEE = "EMPLOYEE"
ROLE_PROJECT_MANAGER = "PROJECT_MANAGER"
ROLE_ADMIN = "ADMIN"
USER_ROLES = [ROLE_EMPLOYEE, ROLE_PROJECT_MANAGER, ROLE_ADMIN]
PROJECT_ROLE_MEMBER = "MEMBER"
PROJECT_ROLE_MANAGER = "MANAGER"
PROJECT_ROLES = [PROJECT_ROLE_MEMBER, PROJECT_ROLE_MANAGER]
_ROLE_COLOURS = {ROLE_PROJECT_MANAGER: "blue", ROLE_ADMIN: "violet", PROJECT_ROLE_MANAGER: "blue"}


def role_pill(role: str) -> str:
    """An account role or a project role; the ones with extra rights stand out."""
    return f":{_ROLE_COLOURS.get(role, 'gray')}-background[{humanize(role)}]"


def first_name(user: Row) -> str:
    return user["full_name"].split()[0]


def project_roles_for(account_role: str) -> list[str]:
    """The project roles someone may hold: employees can't be a project's manager."""
    return [PROJECT_ROLE_MEMBER] if account_role == ROLE_EMPLOYEE else PROJECT_ROLES


def active_pill(user: Row) -> str:
    return ":green-background[Active]" if user["is_active"] else ":gray-background[Deactivated]"


def deactivation_warning(user: Row, work: Row) -> str:
    """The question to ask first, or "" when there is nothing to ask.

    The API refuses to deactivate a project's only manager, so there is no question then either.
    """
    if not work["open_tasks"] or work["only_manager_of"]:
        return ""
    open_tasks = plural(work["open_tasks"], "open task")
    return f"{user['full_name']} has {open_tasks}. Deactivate anyway?"


def people_count(users: list[Row]) -> str:
    """e.g. `3 people · 1 employee · 1 project manager · 1 admin`."""
    counts = [
        plural(sum(user["role"] == role for user in users), humanize(role).lower())
        for role in USER_ROLES
    ]
    return " · ".join([f"{len(users)} people", *counts])


def names_by_id(members: list[Row]) -> dict[int, str]:
    return {member["user_id"]: member["full_name"] for member in members}
