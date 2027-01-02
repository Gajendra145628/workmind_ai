"""Provider-neutral chat types for tool-calling conversations.

The agent and services speak only these types; `GeminiClient` converts them to and from the
google-genai SDK at the boundary, and `FakeLLM` scripts them in tests.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolSpec:
    """A tool the model may call. `parameters` is a JSON schema for the arguments object."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    """A tool invocation requested by the model.

    `signature` is an opaque token some models (Gemini 2.5+) attach to a call and expect back
    unchanged in the next request; callers just carry it along.
    """

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    signature: bytes | None = None


@dataclass(frozen=True)
class UserMessage:
    text: str


@dataclass(frozen=True)
class AssistantMessage:
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()

    @property
    def wants_tools(self) -> bool:
        return bool(self.tool_calls)


@dataclass(frozen=True)
class ToolResultMessage:
    tool_name: str
    result: dict[str, Any]


ChatMessage = UserMessage | AssistantMessage | ToolResultMessage


@dataclass(frozen=True)
class ChatRequest:
    system: str
    messages: tuple[ChatMessage, ...]
    tools: tuple[ToolSpec, ...] = ()
    temperature: float = 0.2
