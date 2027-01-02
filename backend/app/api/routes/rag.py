from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession, KnowledgeBaseDep, LLMDep
from app.schemas.rag import AskRequest, AskResponse
from app.services.rag_service import RagService
from app.services.search_service import SearchService

router = APIRouter(prefix="/rag", tags=["rag"])


@router.post("/ask", response_model=AskResponse)
def ask(
    request: AskRequest, user: CurrentUser, db: DbSession, kb: KnowledgeBaseDep, llm: LLMDep
) -> AskResponse:
    """Answer a question from the documents you can read, with numbered source references.

    Returns 503 (`llm_unavailable`) if the AI service is down or not configured; documents,
    tasks and every other feature keep working.
    """
    return RagService(SearchService(db, user, kb), llm).ask(request)
