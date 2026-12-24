"""Turning a model's JSON reply into a validated Pydantic object.

Even in JSON mode a model may wrap its answer in a Markdown code fence, so the fence is
stripped first. Anything that still isn't valid JSON of the expected shape raises
`LLMOutputError`, so callers never work with half-parsed model output.
"""

import re
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.ai.llm import LLMClient, LLMRequest, ResponseFormat
from app.core.errors import LLMOutputError

Model = TypeVar("Model", bound=BaseModel)

CODE_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)
BAD_OUTPUT_MESSAGE = "The AI returned an answer in an unexpected format; please try again"


def generate_structured(llm: LLMClient, request: LLMRequest, schema: type[Model]) -> Model:
    """Ask for JSON and validate it against `schema`."""
    json_request = LLMRequest(
        system=request.system,
        prompt=request.prompt,
        temperature=request.temperature,
        response_format=ResponseFormat.JSON,
    )
    return parse_json_reply(llm.generate(json_request), schema)


def parse_json_reply(reply: str, schema: type[Model]) -> Model:
    text = reply.strip()
    fenced = CODE_FENCE.match(text)
    if fenced:
        text = fenced.group(1)
    try:
        return schema.model_validate_json(text)
    except ValidationError as exc:
        raise LLMOutputError(BAD_OUTPUT_MESSAGE) from exc
