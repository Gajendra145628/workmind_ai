"""The assistant's building blocks, without a database: tool schemas, the Gemini chat
mapping, FakeLLM scripting and the LangGraph loop (with a stub toolbox)."""

from dataclasses import dataclass, field
from typing import Any

import pytest
from google.genai import types
from pydantic import BaseModel, Field

from app.ai import gemini_mapping
from app.ai.agent import MAX_STEPS, STEP_LIMIT_ANSWER, Assistant
from app.ai.llm import FakeLLM, GeminiClient, GeminiSettings, UnconfiguredLLM
from app.ai.messages import (
    AssistantMessage,
    ChatRequest,
    ToolCall,
    ToolResultMessage,
    ToolSpec,
    UserMessage,
)
from app.ai.prompts import NO_PROJECTS, AssistantProfile, build_assistant_prompt
from app.ai.tool_schema import tool_parameters
from app.ai.tools import TOOL_SPECS
from app.core.errors import LLMUnavailableError
from app.models.task import TaskStatus

SETTINGS = GeminiSettings(api_key="k", model="gemini-test", timeout_seconds=5, max_retries=2)
SPEC = ToolSpec("get_my_tasks", "List my tasks", {"type": "object", "properties": {}})


# --- tool schemas --------------------------------------------------------------------------------


class _Args(BaseModel):
    task_id: int
    status: TaskStatus
    note: str | None = Field(default=None, description="Why")


def test_tool_parameters_inline_enums_and_flatten_optionals() -> None:
    schema = tool_parameters(_Args)

    assert "$defs" not in schema and "title" not in schema
    assert schema["required"] == ["task_id", "status"]
    assert schema["properties"]["status"] == {
        "enum": ["TODO", "IN_PROGRESS", "BLOCKED", "COMPLETED"],
        "type": "string",
    }
    assert schema["properties"]["note"] == {"type": "string", "default": None, "description": "Why"}


class _Titled(BaseModel):
    title: str


def test_a_field_named_title_is_kept() -> None:
    schema = tool_parameters(_Titled)
    assert schema["properties"] == {"title": {"type": "string"}}
    assert schema["required"] == ["title"]


def test_every_assistant_tool_declares_its_required_fields() -> None:
    for spec in TOOL_SPECS:
        params = spec.parameters
        assert set(params.get("required", [])) <= set(params["properties"]), spec.name


# --- Gemini mapping ------------------------------------------------------------------------------


def test_contents_group_consecutive_tool_results_and_keep_signatures() -> None:
    call = ToolCall("get_my_tasks", {"overdue": True}, signature=b"sig")
    contents = gemini_mapping.to_contents(
        [
            UserMessage("what's overdue?"),
            AssistantMessage(tool_calls=(call, ToolCall("get_project_tasks", {}))),
            ToolResultMessage("get_my_tasks", {"tasks": []}),
            ToolResultMessage("get_project_tasks", {"tasks": []}),
        ]
    )

    assert [content.role for content in contents] == ["user", "model", "user"]
    first_call = contents[1].parts[0]
    assert first_call.function_call.args == {"overdue": True}
    assert first_call.thought_signature == b"sig"
    assert [part.function_response.name for part in contents[2].parts] == [
        "get_my_tasks",
        "get_project_tasks",
    ]


def test_config_declares_tools_and_disables_automatic_calling() -> None:
    config = gemini_mapping.to_config(ChatRequest(system="sys", messages=(), tools=(SPEC,)))

    assert config.system_instruction == "sys"
    assert config.tools[0].function_declarations[0].name == "get_my_tasks"
    assert config.automatic_function_calling.disable is True
    assert gemini_mapping.to_config(ChatRequest(system="sys", messages=())).tools is None


def _response(*parts: types.Part) -> types.GenerateContentResponse:
    content = types.Content(role="model", parts=list(parts))
    return types.GenerateContentResponse(candidates=[types.Candidate(content=content)])


def test_reply_reads_text_and_tool_calls_but_skips_thoughts() -> None:
    reply = gemini_mapping.to_assistant_message(
        _response(
            types.Part(text="thinking…", thought=True),
            types.Part(text="Let me check."),
            types.Part(
                function_call=types.FunctionCall(name="get_my_tasks", args={"overdue": True}),
                thought_signature=b"sig",
            ),
        )
    )

    assert reply.text == "Let me check."
    assert reply.tool_calls == (ToolCall("get_my_tasks", {"overdue": True}, b"sig"),)


def test_reply_without_candidates_is_empty() -> None:
    reply = gemini_mapping.to_assistant_message(types.GenerateContentResponse(candidates=[]))

    assert reply == AssistantMessage()


@dataclass
class _Models:
    responses: list[Any]
    calls: list[dict[str, Any]] = field(default_factory=list)

    def generate_content(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        outcome = self.responses.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


@dataclass
class _SdkClient:
    models: _Models


class _RateLimited(Exception):
    code = 429


def test_gemini_chat_retries_then_maps_the_reply() -> None:
    models = _Models([_RateLimited(), _response(types.Part(text="Done."))])
    sleeps: list[float] = []
    client = GeminiClient(_SdkClient(models), SETTINGS, sleep=sleeps.append)

    reply = client.chat(ChatRequest(system="sys", messages=(UserMessage("hi"),), tools=(SPEC,)))

    assert reply == AssistantMessage(text="Done.")
    assert sleeps == [1.0]
    assert models.calls[-1]["model"] == "gemini-test"
    assert models.calls[-1]["contents"][0].parts[0].text == "hi"


def test_gemini_chat_empty_reply_is_an_error() -> None:
    client = GeminiClient(_SdkClient(_Models([_response()])), SETTINGS, sleep=lambda _: None)

    with pytest.raises(LLMUnavailableError, match="empty response"):
        client.chat(ChatRequest(system="sys", messages=(UserMessage("hi"),)))


def test_unconfigured_llm_refuses_to_chat() -> None:
    with pytest.raises(LLMUnavailableError, match="GEMINI_API_KEY"):
        UnconfiguredLLM().chat(ChatRequest(system="sys", messages=()))


def test_fake_llm_scripts_chat_replies_and_repeats_the_last() -> None:
    llm = FakeLLM(chat_replies=[AssistantMessage(text="one"), AssistantMessage(text="two")])
    request = ChatRequest(system="sys", messages=())

    assert [llm.chat(request).text for _ in range(3)] == ["one", "two", "two"]
    assert len(llm.chat_requests) == 3


# --- system prompt -------------------------------------------------------------------------------


def test_assistant_prompt_states_user_date_and_projects() -> None:
    profile = AssistantProfile("Alice", "EMPLOYEE", "2026-12-21", [(3, "Apollo"), (5, "Zeus")])

    prompt = build_assistant_prompt(profile)

    assert "Alice (role: EMPLOYEE). Today is 2026-12-21." in prompt
    assert "- 3: Apollo\n- 5: Zeus" in prompt


def test_assistant_prompt_without_projects() -> None:
    prompt = build_assistant_prompt(AssistantProfile("Bob", "EMPLOYEE", "2026-12-21", []))

    assert NO_PROJECTS in prompt


# --- LangGraph loop ------------------------------------------------------------------------------


@dataclass
class _StubToolbox:
    specs: tuple[ToolSpec, ...] = (SPEC,)
    sources: list = field(default_factory=list)
    action_ids: list[int] = field(default_factory=list)
    calls: list[ToolCall] = field(default_factory=list)

    def run(self, call: ToolCall) -> ToolResultMessage:
        self.calls.append(call)
        return ToolResultMessage(call.name, {"tasks": [{"id": 7, "title": "Fix login"}]})


def _assistant(llm: FakeLLM, toolbox: _StubToolbox | None = None) -> Assistant:
    return Assistant(llm, toolbox or _StubToolbox(), "system prompt")  # type: ignore[arg-type]


def test_agent_runs_requested_tools_and_feeds_results_back() -> None:
    llm = FakeLLM(
        chat_replies=[
            AssistantMessage(tool_calls=(ToolCall("get_my_tasks"),)),
            AssistantMessage(text="You have #7 Fix login."),
        ]
    )
    toolbox = _StubToolbox()

    reply = _assistant(llm, toolbox).reply(
        [UserMessage("earlier"), AssistantMessage("ok")], "mine?"
    )

    assert reply.text == "You have #7 Fix login."
    assert toolbox.calls == [ToolCall("get_my_tasks")]
    second = llm.chat_requests[1]
    assert second.system == "system prompt" and second.tools == (SPEC,)
    assert second.messages[:3] == (
        UserMessage("earlier"),
        AssistantMessage("ok"),
        UserMessage("mine?"),
    )
    assert second.messages[-1] == ToolResultMessage(
        "get_my_tasks", {"tasks": [{"id": 7, "title": "Fix login"}]}
    )


def test_agent_answers_directly_without_tools() -> None:
    llm = FakeLLM(chat_replies=[AssistantMessage(text="Hello!")])
    toolbox = _StubToolbox()

    assert _assistant(llm, toolbox).reply([], "hi").text == "Hello!"
    assert toolbox.calls == []


def test_agent_stops_after_the_step_limit() -> None:
    llm = FakeLLM(chat_replies=[AssistantMessage(tool_calls=(ToolCall("get_my_tasks"),))])

    reply = _assistant(llm).reply([], "loop forever")

    assert reply.text == STEP_LIMIT_ANSWER
    assert len(llm.chat_requests) == MAX_STEPS
