"""Language-model boundary.

Services depend on the `LLMClient` protocol only. `GeminiClient` adapts the google-genai SDK to it;
`FakeLLM` lets tests (and offline demos) run without network access or API quota.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.core.errors import LLMUnavailableError

logger = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})
BACKOFF_BASE_SECONDS = 1.0


@dataclass(frozen=True)
class LLMRequest:
    system: str
    prompt: str
    temperature: float = 0.2


class LLMClient(Protocol):
    def generate(self, request: LLMRequest) -> str:
        """Return the model's text. Raises LLMUnavailableError if the model can't answer."""
        ...


@dataclass(frozen=True)
class GeminiSettings:
    api_key: str
    model: str
    timeout_seconds: float
    max_retries: int


class GeminiClient:
    """`sdk_client` is a `google.genai.Client` (or a stand-in with the same `models` API)."""

    def __init__(
        self,
        sdk_client: Any,
        settings: GeminiSettings,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = sdk_client
        self._model = settings.model
        self._max_retries = settings.max_retries
        self._sleep = sleep

    @classmethod
    def from_settings(cls, settings: GeminiSettings) -> "GeminiClient":
        from google import genai  # imported lazily so the SDK only loads when Gemini is used

        sdk_client = genai.Client(
            api_key=settings.api_key,
            http_options={"timeout": int(settings.timeout_seconds * 1000)},
        )
        return cls(sdk_client, settings)

    def generate(self, request: LLMRequest) -> str:
        for attempt in range(1, self._max_retries + 1):
            try:
                return self._generate_once(request)
            except Exception as exc:  # classified below and re-raised, never swallowed
                if not _is_retryable(exc) or attempt == self._max_retries:
                    raise _as_unavailable(exc) from exc
                delay = BACKOFF_BASE_SECONDS * 2 ** (attempt - 1)
                logger.warning(
                    "gemini call failed; retrying",
                    extra={"attempt": attempt, "delay_s": delay, "error": str(exc)},
                )
                self._sleep(delay)
        raise AssertionError("unreachable")  # pragma: no cover

    def _generate_once(self, request: LLMRequest) -> str:
        from google.genai import types

        response = self._client.models.generate_content(
            model=self._model,
            contents=request.prompt,
            config=types.GenerateContentConfig(
                system_instruction=request.system, temperature=request.temperature
            ),
        )
        text = (response.text or "").strip()
        if not text:
            raise LLMUnavailableError("The language model returned an empty response")
        return text


class UnconfiguredLLM:
    """Stands in when no API key is set, so non-AI features keep working."""

    def generate(self, request: LLMRequest) -> str:
        raise LLMUnavailableError(
            "The AI assistant is not configured: set GEMINI_API_KEY in .env and restart the API"
        )


@dataclass
class FakeLLM:
    """Deterministic stand-in. Returns `responses` in order (the last one repeats), or calls
    `respond` if given. Every request is recorded in `requests` for assertions."""

    responses: list[str] = field(default_factory=lambda: ["This is a fake answer [1]."])
    respond: Callable[[LLMRequest], str] | None = None
    requests: list[LLMRequest] = field(default_factory=list)

    def generate(self, request: LLMRequest) -> str:
        self.requests.append(request)
        if self.respond is not None:
            return self.respond(request)
        index = min(len(self.requests) - 1, len(self.responses) - 1)
        return self.responses[index]


def _status_code(exc: Exception) -> int | None:
    code: Any = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    return code if isinstance(code, int) else None


def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, LLMUnavailableError):
        return False
    status = _status_code(exc)
    if status is not None:
        return status in RETRYABLE_STATUS_CODES
    return (
        isinstance(exc, TimeoutError | ConnectionError) or "timeout" in type(exc).__name__.lower()
    )


def _as_unavailable(exc: Exception) -> LLMUnavailableError:
    if isinstance(exc, LLMUnavailableError):
        return exc
    status = _status_code(exc)
    if status == 429:
        return LLMUnavailableError("The AI service is rate-limited right now; try again shortly")
    if status in (401, 403):
        return LLMUnavailableError("The AI service rejected the API key; check GEMINI_API_KEY")
    if status == 404:
        return LLMUnavailableError("The configured Gemini model was not found; check GEMINI_MODEL")
    return LLMUnavailableError("The AI service is unavailable right now; try again shortly")
