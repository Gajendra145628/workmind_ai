"""HTTP client for the WorkMind API, the UI's only boundary to the backend.

Pages never touch httpx directly: they call `WorkMindClient` methods, get plain dicts back,
and handle a single error type, `ApiError`, whose message is safe to show to the user.
"""

from collections.abc import Mapping
from typing import Any

import httpx

API_PREFIX = "/api/v1"
DEFAULT_TIMEOUT_SECONDS = 30.0
# Answers wait on retrieval plus the language model (with retries), so allow longer.
ASK_TIMEOUT_SECONDS = 120.0
NETWORK_ERROR_MESSAGE = "Can't reach the WorkMind API. Is the backend running?"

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

    def logout(self) -> None:
        self.token = None

    # --- projects -------------------------------------------------------------------------------

    def list_projects(self) -> list[Json]:
        return self._request("GET", "/projects")

    def list_members(self, project_id: int) -> list[Json]:
        return self._request("GET", f"/projects/{project_id}/members")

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

    # --- AI -------------------------------------------------------------------------------------

    def ask(self, question: str, project_id: int | None = None) -> Json:
        body = {"question": question, "project_id": project_id}
        return self._request("POST", "/rag/ask", json=body, timeout=ASK_TIMEOUT_SECONDS)

    # --- plumbing -------------------------------------------------------------------------------

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = self._http.request(
                method, API_PREFIX + path, headers=self._auth_headers(), **kwargs
            )
        except httpx.HTTPError as exc:
            raise ApiError(0, NETWORK_ERROR_MESSAGE) from exc
        if response.is_error:
            raise ApiError(response.status_code, _error_message(response))
        return response.json() if response.content else None

    def _auth_headers(self) -> Mapping[str, str]:
        return {"Authorization": f"Bearer {self.token}"} if self.token else {}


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
    message = item.get("msg", "invalid value")
    return f"{field}: {message}" if field else message
