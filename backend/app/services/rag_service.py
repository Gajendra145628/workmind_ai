"""Question answering over the documents a user may read (retrieval-augmented generation).

1. Retrieve the most similar chunks, scoped to the user's projects (SearchService).
2. Drop weak matches below `rag_min_score`. If nothing is left, answer "not found" without
   calling the model at all: no grounding means no answer, and no API quota spent.
3. Ask the model to answer only from the numbered sources and cite them.
4. Return the answer with the sources, marking which ones the answer actually cited.
"""

from sqlalchemy.orm import Session

from app.ai.llm import LLMClient, LLMRequest
from app.ai.prompts import (
    NO_ANSWER,
    RAG_SYSTEM_PROMPT,
    SourceText,
    build_rag_prompt,
    cited_source_numbers,
)
from app.core.config import get_settings
from app.kb.runtime import KnowledgeBase
from app.models.user import User
from app.schemas.document import SearchRequest, SearchResult
from app.schemas.rag import AnswerSource, AskRequest, AskResponse
from app.services.search_service import SearchService


class RagService:
    def __init__(self, db: Session, actor: User, kb: KnowledgeBase, llm: LLMClient) -> None:
        self._search = SearchService(db, actor, kb)
        self._llm = llm

    def ask(self, request: AskRequest) -> AskResponse:
        sources = self._retrieve(request)
        if not sources:
            return AskResponse(answer=NO_ANSWER, grounded=False, sources=[])
        answer = self._llm.generate(
            LLMRequest(
                system=RAG_SYSTEM_PROMPT,
                prompt=build_rag_prompt(request.question, [_to_source_text(s) for s in sources]),
            )
        )
        cited = cited_source_numbers(answer, len(sources))
        return AskResponse(
            answer=answer,
            grounded=bool(cited),
            sources=[
                AnswerSource.from_result(number, result, cited=number in cited)
                for number, result in enumerate(sources, start=1)
            ],
        )

    def _retrieve(self, request: AskRequest) -> list[SearchResult]:
        settings = get_settings()
        results = self._search.search(
            SearchRequest(
                query=request.question, project_id=request.project_id, k=settings.rag_top_k
            )
        )
        return [result for result in results if result.score >= settings.rag_min_score]


def _to_source_text(result: SearchResult) -> SourceText:
    return SourceText(
        document_name=result.document_name,
        page=result.page,
        section=result.section,
        text=result.text,
    )
