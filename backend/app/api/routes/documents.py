from fastapi import APIRouter, BackgroundTasks, UploadFile, status

from app.api.deps import CurrentUser, DbSession, IngestionRunnerDep, KnowledgeBaseDep
from app.schemas.document import (
    DocumentRead,
    IndexRebuildResult,
    SearchRequest,
    SearchResult,
)
from app.services.document_service import DocumentService, max_upload_bytes
from app.services.search_service import SearchService

router = APIRouter(tags=["documents"])


@router.post(
    "/projects/{project_id}/documents",
    response_model=DocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def upload_document(
    project_id: int,
    file: UploadFile,
    background: BackgroundTasks,
    user: CurrentUser,
    db: DbSession,
    kb: KnowledgeBaseDep,
    run_ingestion: IngestionRunnerDep,
) -> DocumentRead:
    """Project managers only. PDF, DOCX, TXT or MD. Returns immediately with status PROCESSING;
    poll the document until it is READY (or FAILED, with a reason in `error`)."""
    # Read one byte past the limit so oversized files are detected without reading them fully.
    content = file.file.read(max_upload_bytes() + 1)
    document = DocumentService(db, user, kb).upload(project_id, file.filename or "", content)
    background.add_task(run_ingestion, document.id)
    return DocumentRead.model_validate(document)


@router.get("/projects/{project_id}/documents", response_model=list[DocumentRead])
def list_documents(
    project_id: int, user: CurrentUser, db: DbSession, kb: KnowledgeBaseDep
) -> list[DocumentRead]:
    documents = DocumentService(db, user, kb).list_for_project(project_id)
    return [DocumentRead.model_validate(d) for d in documents]


@router.post("/projects/{project_id}/documents/rebuild-index", response_model=IndexRebuildResult)
def rebuild_index(
    project_id: int, user: CurrentUser, db: DbSession, kb: KnowledgeBaseDep
) -> IndexRebuildResult:
    """Project managers only. Re-embeds every stored chunk; use after changing the model."""
    count = DocumentService(db, user, kb).rebuild_project_index(project_id)
    return IndexRebuildResult(project_id=project_id, chunks_indexed=count)


@router.get("/documents/{document_id}", response_model=DocumentRead)
def get_document(
    document_id: int, user: CurrentUser, db: DbSession, kb: KnowledgeBaseDep
) -> DocumentRead:
    return DocumentRead.model_validate(DocumentService(db, user, kb).get(document_id))


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    document_id: int, user: CurrentUser, db: DbSession, kb: KnowledgeBaseDep
) -> None:
    DocumentService(db, user, kb).delete(document_id)


@router.post(
    "/documents/{document_id}/reindex",
    response_model=DocumentRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def reindex_document(
    document_id: int,
    background: BackgroundTasks,
    user: CurrentUser,
    db: DbSession,
    kb: KnowledgeBaseDep,
    run_ingestion: IngestionRunnerDep,
) -> DocumentRead:
    document = DocumentService(db, user, kb).prepare_reindex(document_id)
    background.add_task(run_ingestion, document.id)
    return DocumentRead.model_validate(document)


@router.post("/search", response_model=list[SearchResult])
def search_documents(
    request: SearchRequest, user: CurrentUser, db: DbSession, kb: KnowledgeBaseDep
) -> list[SearchResult]:
    """Semantic search over READY documents in projects you can read, best match first."""
    return SearchService(db, user, kb).search(request)
