from dataclasses import dataclass, field
from typing import Any

import pytest

from app.ai.llm import (
    FakeLLM,
    GeminiClient,
    GeminiSettings,
    LLMRequest,
    UnconfiguredLLM,
)
from app.ai.prompts import SourceText, build_rag_prompt, cited_source_numbers
from app.core.errors import LLMUnavailableError

SETTINGS = GeminiSettings(api_key="k", model="gemini-test", timeout_seconds=5, max_retries=3)
REQUEST = LLMRequest(system="be brief", prompt="hello")


class ApiError(Exception):
    """Shaped like google.genai.errors.APIError: carries an HTTP status in `code`."""

    def __init__(self, code: int) -> None:
        super().__init__(f"HTTP {code}")
        self.code = code


@dataclass
class _Response:
    text: str | None


@dataclass
class _Models:
    outcomes: list[Any]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def generate_content(self, **kwargs: Any) -> _Response:
        self.calls.append(kwargs)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return _Response(outcome)


@dataclass
class _SdkClient:
    models: _Models


def _gemini(*outcomes: Any) -> tuple[GeminiClient, _Models, list[float]]:
    models = _Models(list(outcomes))
    sleeps: list[float] = []
    return GeminiClient(_SdkClient(models), SETTINGS, sleep=sleeps.append), models, sleeps


# --- GeminiClient adapter -----------------------------------------------------------------------


def test_gemini_passes_model_system_prompt_and_returns_text() -> None:
    client, models, _ = _gemini("  The answer [1]  ")
    assert client.generate(REQUEST) == "The answer [1]"
    call = models.calls[0]
    assert call["model"] == "gemini-test"
    assert call["contents"] == "hello"
    assert call["config"].system_instruction == "be brief"


def test_gemini_retries_transient_errors_with_backoff() -> None:
    client, models, sleeps = _gemini(ApiError(503), TimeoutError(), "ok")
    assert client.generate(REQUEST) == "ok"
    assert len(models.calls) == 3
    assert sleeps == [1.0, 2.0]


def test_gemini_gives_up_after_max_retries() -> None:
    client, models, _ = _gemini(ApiError(429), ApiError(429), ApiError(429))
    with pytest.raises(LLMUnavailableError, match="rate-limited"):
        client.generate(REQUEST)
    assert len(models.calls) == SETTINGS.max_retries


def test_a_used_up_daily_limit_is_reported_without_retrying() -> None:
    error = ApiError(429)
    error.args = ("quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier",)
    client, models, sleeps = _gemini(error)
    with pytest.raises(LLMUnavailableError, match="limit for this model is used up"):
        client.generate(REQUEST)
    assert len(models.calls) == 1
    assert sleeps == []


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (ApiError(401), "API key"),
        (ApiError(403), "API key"),
        (ApiError(404), "model was not found"),
        (ApiError(400), "unavailable"),
        (ValueError("boom"), "unavailable"),
    ],
)
def test_gemini_does_not_retry_permanent_errors(error: Exception, message: str) -> None:
    client, models, sleeps = _gemini(error)
    with pytest.raises(LLMUnavailableError, match=message):
        client.generate(REQUEST)
    assert len(models.calls) == 1
    assert sleeps == []


@pytest.mark.parametrize("text", [None, "", "   "])
def test_gemini_empty_response_is_an_error(text: str | None) -> None:
    client, _, _ = _gemini(text)
    with pytest.raises(LLMUnavailableError, match="empty"):
        client.generate(REQUEST)


# --- stand-ins ----------------------------------------------------------------------------------


def test_unconfigured_llm_explains_how_to_fix() -> None:
    with pytest.raises(LLMUnavailableError, match="GEMINI_API_KEY"):
        UnconfiguredLLM().generate(REQUEST)


def test_fake_llm_records_requests_and_repeats_last_response() -> None:
    fake = FakeLLM(responses=["one", "two"])
    assert [fake.generate(REQUEST) for _ in range(3)] == ["one", "two", "two"]
    assert fake.requests == [REQUEST] * 3
    assert FakeLLM(respond=lambda r: r.prompt.upper()).generate(REQUEST) == "HELLO"


# --- prompts ------------------------------------------------------------------------------------


def test_rag_prompt_numbers_sources_with_locations() -> None:
    prompt = build_rag_prompt(
        "When do we deploy?",
        [
            SourceText("guide.pdf", page=2, section=None, text="Deploys happen Friday."),
            SourceText("notes.md", page=None, section="Release", text="Use Helm."),
            SourceText("plain.txt", page=None, section=None, text="Hi."),
        ],
    )
    assert "[1] guide.pdf (page 2)\nDeploys happen Friday." in prompt
    assert "[2] notes.md (section 'Release')\nUse Helm." in prompt
    assert "[3] plain.txt\nHi." in prompt
    assert prompt.index("SOURCES>>>") < prompt.index("Question: When do we deploy?")


def test_cited_source_numbers_ignores_out_of_range() -> None:
    assert cited_source_numbers("Friday [1][3], see [7] and [0].", source_count=3) == {1, 3}
    assert cited_source_numbers("No citations here.", source_count=3) == set()
