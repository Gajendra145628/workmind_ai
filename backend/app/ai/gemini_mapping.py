"""Conversion between our chat types (`app.ai.messages`) and google-genai SDK types.

Only `GeminiClient` imports this module, so SDK types never leak into the agent or services.
"""

from collections.abc import Sequence
from typing import Any

from google.genai import types

from app.ai.messages import (
    AssistantMessage,
    ChatMessage,
    ChatRequest,
    ToolCall,
    ToolResultMessage,
    ToolSpec,
    UserMessage,
)

USER_ROLE = "user"
MODEL_ROLE = "model"


def to_config(request: ChatRequest) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=request.system,
        temperature=request.temperature,
        tools=[_to_tool(request.tools)] if request.tools else None,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )


def to_contents(messages: Sequence[ChatMessage]) -> list[types.Content]:
    """Map messages to Gemini contents; consecutive tool results share one content block."""
    contents: list[types.Content] = []
    for message in messages:
        content = _to_content(message)
        if _continues_tool_results(contents, message):
            contents[-1].parts = [*(contents[-1].parts or []), *(content.parts or [])]
        else:
            contents.append(content)
    return contents


def to_assistant_message(response: Any) -> AssistantMessage:
    parts = _response_parts(response)
    text = "".join(part.text for part in parts if part.text and not part.thought)
    calls = tuple(_to_tool_call(part) for part in parts if part.function_call)
    return AssistantMessage(text=text.strip(), tool_calls=calls)


def _to_tool(specs: Sequence[ToolSpec]) -> types.Tool:
    return types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name=spec.name,
                description=spec.description,
                parameters_json_schema=spec.parameters,
            )
            for spec in specs
        ]
    )


def _to_content(message: ChatMessage) -> types.Content:
    if isinstance(message, UserMessage):
        return types.Content(role=USER_ROLE, parts=[types.Part.from_text(text=message.text)])
    if isinstance(message, ToolResultMessage):
        part = types.Part.from_function_response(name=message.tool_name, response=message.result)
        return types.Content(role=USER_ROLE, parts=[part])
    return types.Content(role=MODEL_ROLE, parts=_assistant_parts(message))


def _assistant_parts(message: AssistantMessage) -> list[types.Part]:
    parts = [types.Part.from_text(text=message.text)] if message.text else []
    parts.extend(
        types.Part(
            function_call=types.FunctionCall(name=call.name, args=call.arguments),
            thought_signature=call.signature,
        )
        for call in message.tool_calls
    )
    return parts


def _continues_tool_results(contents: list[types.Content], message: ChatMessage) -> bool:
    if not contents or not isinstance(message, ToolResultMessage):
        return False
    previous_parts = contents[-1].parts or []
    return bool(previous_parts) and all(part.function_response for part in previous_parts)


def _response_parts(response: Any) -> list[types.Part]:
    candidates = response.candidates or []
    if not candidates or candidates[0].content is None:
        return []
    return list(candidates[0].content.parts or [])


def _to_tool_call(part: types.Part) -> ToolCall:
    call = part.function_call
    return ToolCall(
        name=call.name or "", arguments=dict(call.args or {}), signature=part.thought_signature
    )
