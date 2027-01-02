from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, Field

from app.models.document import Document, DocumentChunk, DocumentStatus
from app.schemas.common import RequestModel

QUERY_MAX_LENGTH = 1000
DEFAULT_TOP_K = 5
MAX_TOP_K = 20


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    filename: str
    extension: str
    size_bytes: int
    status: DocumentStatus
    error: str | None
    chunk_count: int
    uploaded_by: int | None
    created_at: datetime
    updated_at: datetime


class IndexRebuildResult(BaseModel):
    project_id: int
    chunks_indexed: int


class SearchRequest(RequestModel):
    query: str = Field(min_length=1, max_length=QUERY_MAX_LENGTH)
    project_id: int | None = Field(
        default=None, description="Limit to one project; default is every project you can read"
    )
    k: int = Field(default=DEFAULT_TOP_K, ge=1, le=MAX_TOP_K)


class SearchResult(BaseModel):
    chunk_id: int
    document_id: int
    document_name: str
    project_id: int
    page: int | None
    section: str | None
    text: str
    score: float

    @classmethod
    def from_chunk(cls, chunk: DocumentChunk, document: Document, *, score: float) -> Self:
        return cls(
            chunk_id=chunk.id,
            document_id=document.id,
            document_name=document.filename,
            project_id=chunk.project_id,
            page=chunk.page,
            section=chunk.section,
            text=chunk.text,
            score=round(score, 4),
        )
