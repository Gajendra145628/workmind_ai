from typing import Self

from pydantic import BaseModel, Field

from app.schemas.common import RequestModel
from app.schemas.document import QUERY_MAX_LENGTH, SearchResult


class AskRequest(RequestModel):
    question: str = Field(min_length=1, max_length=QUERY_MAX_LENGTH)
    project_id: int | None = Field(
        default=None, description="Limit to one project; default is every project you can read"
    )


class AnswerSource(BaseModel):
    number: int = Field(description="The [n] used for this source in the answer")
    cited: bool = Field(description="Whether the answer actually cites this source")
    document_id: int
    document_name: str
    project_id: int
    page: int | None
    section: str | None
    excerpt: str
    score: float

    @classmethod
    def from_result(cls, number: int, result: SearchResult, *, cited: bool) -> Self:
        return cls(
            number=number,
            cited=cited,
            document_id=result.document_id,
            document_name=result.document_name,
            project_id=result.project_id,
            page=result.page,
            section=result.section,
            excerpt=result.text,
            score=result.score,
        )


class AskResponse(BaseModel):
    answer: str
    grounded: bool = Field(description="True when the answer cites at least one source")
    sources: list[AnswerSource]
