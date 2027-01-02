"""HTTP client for the WorkMind API, the UI's only boundary to the backend.

Pages never touch httpx directly: they call `WorkMindClient` methods, get plain dicts back,
and handle a single error type, `ApiError`, whose message is safe to show to the user.
"""

from collections.abc import Mapping
from datetime import date
from typing import Any

import httpx

API_PREFIX = "/api/v1"
DEFAULT_TIMEOUT_SECONDS = 30.0
# Calls that wait for the language model (with retries); an assistant turn may also run tools.
# The API itself retries a slow model for up to about three minutes; wait longer than that, or
# the user is told it failed while it still completes.
AI_TIMEOUT_SECONDS = 200.0
NETWORK_ERROR_MESSAGE = "Can't reach the WorkMind API. Is the backend running?"
TIMEOUT_MESSAGE = (
    "WorkMind is taking longer than expected. It may still finish: refresh before trying again."
)
VALUE_ERROR_PREFIX = "Value error, "  # Pydantic's prefix on custom messages

Json = dict[str, Any]


class ApiError(Exception):
    """A failed API call. `message` is human-readable; `status_code` is 0 for network errors."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message

    @property
    def is_unauthorized(self) -> bool:
        return self.status_code == httpx.codes.UNAUTHORIZED


class WorkMindClient:
    def __init__(self, http: httpx.Client, token: str | None = None) -> None:
        self._http = http
        self.token = token

    @classmethod
    def connect(cls, base_url: str) -> "WorkMindClient":
        return cls(httpx.Client(base_url=base_url, timeout=DEFAULT_TIMEOUT_SECONDS))

    # --- auth -----------------------------------------------------------------------------------

    def login(self, email: str, password: str) -> Json:
        """Sign in and remember the token. Returns the signed-in user."""
        token = self._request("POST", "/auth/login", data={"username": email, "password": password})
        self.token = token["access_token"]
        return token["user"]

    def register(self, email: str, full_name: str, password: str) -> Json:
        body = {"email": email, "full_name": full_name, "password": password}
        return self._request("POST", "/auth/register", json=body)

    def me(self) -> Json:
        return self._request("GET", "/users/me")

    def logout(self) -> None:
        self.token = None

    # --- projects -------------------------------------------------------------------------------

    def list_projects(self, include_archived: bool = False) -> list[Json]:
        params = {"include_archived": include_archived}
        return self._request("GET", "/projects", params=params)

    def create_project(self, fields: Json) -> Json:
        return self._request("POST", "/projects", json=fields)

    def update_project(self, project_id: int, changes: Json) -> Json:
        return self._request("PATCH", f"/projects/{project_id}", json=changes)

    def archive_project(self, project_id: int) -> Json:
        return self._request("POST", f"/projects/{project_id}/archive")

    def restore_project(self, project_id: int) -> Json:
        return self._request("POST", f"/projects/{project_id}/restore")

    def project_metrics(self, project_id: int) -> Json:
        return self._request("GET", f"/projects/{project_id}/metrics")

    def list_members(self, project_id: int) -> list[Json]:
        return self._request("GET", f"/projects/{project_id}/members")

    def add_member(self, project_id: int, user_id: int, project_role: str) -> Json:
        body = {"user_id": user_id, "project_role": project_role}
        return self._request("POST", f"/projects/{project_id}/members", json=body)

    def change_member_role(self, project_id: int, user_id: int, project_role: str) -> Json:
        body = {"project_role": project_role}
        return self._request("PATCH", f"/projects/{project_id}/members/{user_id}", json=body)

    def remove_member(self, project_id: int, user_id: int) -> None:
        self._request("DELETE", f"/projects/{project_id}/members/{user_id}")

    def dashboard(self) -> Json:
        """The signed-in user's open work, projects and recent updates."""
        return self._request("GET", "/me/dashboard")

    # --- tasks ----------------------------------------------------------------------------------

    def list_tasks(self, project_id: int, filters: Json | None = None) -> list[Json]:
        """`filters` uses the API's query names: status (a list), priority, assignee_id, overdue."""
        return self._request("GET", f"/projects/{project_id}/tasks", params=_query(filters))

    def my_tasks(self, filters: Json | None = None) -> list[Json]:
        return self._request("GET", "/me/tasks", params=_query(filters))

    def get_task(self, task_id: int) -> Json:
        return self._request("GET", f"/tasks/{task_id}")

    def create_task(self, project_id: int, fields: Json) -> Json:
        return self._request("POST", f"/projects/{project_id}/tasks", json=fields)

    def update_task(self, task_id: int, changes: Json) -> Json:
        return self._request("PATCH", f"/tasks/{task_id}", json=changes)

    def change_task_status(self, task_id: int, status: str, note: str | None = None) -> Json:
        body = {"status": status, "note": note}
        return self._request("POST", f"/tasks/{task_id}/status", json=body)

    def archive_task(self, task_id: int) -> Json:
        return self._request("POST", f"/tasks/{task_id}/archive")

    def task_history(self, task_id: int) -> list[Json]:
        return self._request("GET", f"/tasks/{task_id}/history")

    def list_work_updates(self, project_id: int) -> list[Json]:
        return self._request("GET", f"/projects/{project_id}/work-updates")

    def add_work_update(self, project_id: int, content: str, task_id: int | None = None) -> Json:
        body = {"content": content, "task_id": task_id}
        return self._request("POST", f"/projects/{project_id}/work-updates", json=body)

    # --- meetings -------------------------------------------------------------------------------

    def list_meetings(self, project_id: int) -> list[Json]:
        return self._request("GET", f"/projects/{project_id}/meetings")

    def submit_meeting(self, project_id: int, title: str, notes: str) -> Json:
        """Store the notes with an AI summary and proposed action items (no tasks yet)."""
        body = {"title": title, "notes": notes}
        path = f"/projects/{project_id}/meetings"
        return self._request("POST", path, json=body, timeout=AI_TIMEOUT_SECONDS)

    def update_action_item(self, meeting_id: int, item_id: int, changes: Json) -> Json:
        path = f"/meetings/{meeting_id}/action-items/{item_id}"
        return self._request("PATCH", path, json=changes)

    def confirm_action_items(self, meeting_id: int, item_ids: list[int]) -> Json:
        """Create a task for each item, all or nothing."""
        body = {"item_ids": item_ids}
        return self._request("POST", f"/meetings/{meeting_id}/confirm", json=body)

    def reject_action_items(self, meeting_id: int, item_ids: list[int]) -> Json:
        body = {"item_ids": item_ids}
        return self._request("POST", f"/meetings/{meeting_id}/reject", json=body)

    # --- reports and stand-ups ------------------------------------------------------------------

    def project_report(self, project_id: int) -> Json:
        path = f"/projects/{project_id}/report"
        return self._request("POST", path, timeout=AI_TIMEOUT_SECONDS)

    def draft_standup(self) -> Json:
        return self._request("POST", "/me/standup/draft", timeout=AI_TIMEOUT_SECONDS)

    def save_standup(self, content: str) -> Json:
        return self._request("POST", "/me/standup", json={"content": content})

    def my_standups(self) -> list[Json]:
        return self._request("GET", "/me/standups")

    # --- users ----------------------------------------------------------------------------------

    def list_users(self) -> list[Json]:
        """Admins only: full account details."""
        return self._request("GET", "/users")

    def user_directory(self) -> list[Json]:
        """Managers and admins: active users' names and emails, for adding project members."""
        return self._request("GET", "/users/directory")

    def open_work(self, user_id: int) -> Json:
        """Admins only: open tasks and projects nobody else manages."""
        return self._request("GET", f"/users/{user_id}/open-work")

    def update_user(self, user_id: int, changes: Json) -> Json:
        return self._request("PATCH", f"/users/{user_id}", json=changes)

    # --- documents ------------------------------------------------------------------------------

    def list_documents(self, project_id: int) -> list[Json]:
        return self._request("GET", f"/projects/{project_id}/documents")

    def upload_document(self, project_id: int, filename: str, content: bytes) -> Json:
        files = {"file": (filename, content)}
        return self._request("POST", f"/projects/{project_id}/documents", files=files)

    def delete_document(self, document_id: int) -> None:
        self._request("DELETE", f"/documents/{document_id}")

    def reindex_document(self, document_id: int) -> Json:
        return self._request("POST", f"/documents/{document_id}/reindex")

    # --- assistant ------------------------------------------------------------------------------

    def list_conversations(self) -> list[Json]:
        return self._request("GET", "/chat/conversations")

    def start_conversation(self) -> Json:
        return self._request("POST", "/chat/conversations", json={})

    def conversation_messages(self, conversation_id: int) -> list[Json]:
        return self._request("GET", f"/chat/conversations/{conversation_id}/messages")

    def send_message(self, conversation_id: int, content: str) -> Json:
        """The assistant's answer, with any sources it used and changes it proposed."""
        path = f"/chat/conversations/{conversation_id}/messages"
        return self._request("POST", path, json={"content": content}, timeout=AI_TIMEOUT_SECONDS)

    def confirm_action(self, action_id: int) -> Json:
        return self._request("POST", f"/actions/{action_id}/confirm")

    def reject_action(self, action_id: int) -> Json:
        return self._request("POST", f"/actions/{action_id}/reject")

    # --- plumbing -------------------------------------------------------------------------------

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        if "json" in kwargs:
            kwargs["json"] = _jsonable(kwargs["json"])
        try:
            response = self._http.request(
                method, API_PREFIX + path, headers=self._auth_headers(), **kwargs
            )
        except httpx.TimeoutException as exc:
            raise ApiError(0, TIMEOUT_MESSAGE) from exc
        except httpx.HTTPError as exc:
            raise ApiError(0, NETWORK_ERROR_MESSAGE) from exc
        if response.is_error:
            raise ApiError(response.status_code, _error_message(response))
        return response.json() if response.content else None

    def _auth_headers(self) -> Mapping[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}


def _jsonable(value: Any) -> Any:
    """Dates become ISO strings; dicts and lists are converted recursively."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


def _query(filters: Json | None) -> Json:
    """Drop unset filters (None, empty list, False) so the API applies its defaults."""
    return {
        key: _jsonable(value)
        for key, value in (filters or {}).items()
        if value is not None and value != [] and value is not False
    }


def _error_message(response: httpx.Response) -> str:
    """The API's `detail`: a string for domain errors, a list of field errors for 422s."""
    try:
        detail = response.json().get("detail")
    except ValueError:
        detail = None
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list) and detail:
        return "; ".join(_field_error(item) for item in detail)
    return f"Request failed ({response.status_code})"


def _field_error(item: Mapping[str, Any]) -> str:
    field = ".".join(str(part) for part in item.get("loc", [])[1:])
    message = item.get("msg", "invalid value").removeprefix(VALUE_ERROR_PREFIX)
    return f"{field}: {message}" if field else message
