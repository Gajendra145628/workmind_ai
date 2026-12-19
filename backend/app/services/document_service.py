"""Document upload, listing, deletion and re-indexing.

Permissions: any project member can list and view documents; only project managers (and admins)
upload, delete, re-index or rebuild. Indexing itself runs later, in IngestionService.

Consistency rule: the database is committed first, then the FAISS index is updated. If the index
update fails, the index only holds stale vectors whose chunks no longer exist; search ignores
those, and a rebuild removes them.
"""

import logging

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError
from app.kb import indexing
from app.kb.file_store import validate_upload
from app.kb.runtime import KnowledgeBase
from app.models.document import Document, DocumentStatus
from app.models.user import User
from app.repositories.document_repository import DocumentRepository
from app.services import audit_service
from app.services.project_access import ProjectAccess

logger = logging.getLogger(__name__)
BYTES_PER_MB = 1024 * 1024


class DocumentService:
    def __init__(self, db: Session, actor: User, kb: KnowledgeBase) -> None:
        self._db = db
        self._actor = actor
        self._kb = kb
        self._access = ProjectAccess(db, actor)
        self._documents = DocumentRepository(db)

    def upload(self, project_id: int, filename: str, content: bytes) -> Document:
        """Validate and store the file; the caller schedules ingestion for the returned id."""
        self._access.writable_managed_project(project_id)
        upload = validate_upload(filename, content, max_upload_bytes())
        if self._documents.find_by_checksum(project_id, upload.checksum) is not None:
            raise ConflictError("This file has already been uploaded to the project")
        storage_path = self._kb.files.save(project_id, upload.extension, upload.content)
        document = Document(
            project_id=project_id,
            filename=upload.filename,
            extension=upload.extension,
            size_bytes=len(upload.content),
            checksum=upload.checksum,
            storage_path=storage_path,
            status=DocumentStatus.PROCESSING,
            uploaded_by=self._actor.id,
        )
        self._db.add(document)
        self._db.flush()
        self._audit("document.uploaded", document, {"filename": document.filename})
        self._commit_or_remove_file(storage_path)
        return document

    def list_for_project(self, project_id: int) -> list[Document]:
        self._access.viewable_project(project_id)
        return self._documents.list_for_project(project_id)

    def get(self, document_id: int) -> Document:
        document = self._documents.find(document_id)
        if document is None or not self._can_view(document.project_id):
            raise NotFoundError(f"Document {document_id} not found")
        return document

    def delete(self, document_id: int) -> None:
        document = self._managed_document(document_id)
        chunk_ids = self._documents.chunk_ids(document.id)
        self._audit("document.deleted", document, {"filename": document.filename})
        self._db.delete(document)
        self._db.commit()
        self._remove_vectors(document.project_id, chunk_ids)
        self._kb.files.delete(document.storage_path)

    def prepare_reindex(self, document_id: int) -> Document:
        """Drop the document's chunks and mark it PROCESSING; the caller schedules ingestion."""
        document = self._managed_document(document_id)
        if document.status == DocumentStatus.PROCESSING:
            raise ConflictError("The document is already being processed")
        chunk_ids = self._documents.chunk_ids(document.id)
        self._documents.delete_chunks(document.id)
        document.status = DocumentStatus.PROCESSING
        document.error = None
        document.chunk_count = 0
        self._audit("document.reindex_requested", document, {})
        self._db.commit()
        self._remove_vectors(document.project_id, chunk_ids)
        return document

    def rebuild_project_index(self, project_id: int) -> int:
        """Re-embed every stored chunk and replace the project's index. Returns the chunk count."""
        self._access.managed_project(project_id)
        count = rebuild_index_from_database(self._db, self._kb, project_id)
        audit_service.record(
            self._db,
            actor_id=self._actor.id,
            action="index.rebuilt",
            entity_type="project",
            entity_id=project_id,
            details={"chunks": count},
        )
        self._db.commit()
        return count

    def _managed_document(self, document_id: int) -> Document:
        document = self.get(document_id)
        self._access.writable_managed_project(document.project_id)
        return document

    def _can_view(self, project_id: int) -> bool:
        try:
            self._access.viewable_project(project_id)
        except NotFoundError:
            return False
        return True

    def _commit_or_remove_file(self, storage_path: str) -> None:
        try:
            self._db.commit()
        except Exception:
            self._kb.files.delete(storage_path)
            raise

    def _remove_vectors(self, project_id: int, chunk_ids: list[int]) -> None:
        try:
            self._kb.vectors.remove(project_id, chunk_ids)
        except Exception:
            logger.exception(
                "could not remove vectors; rebuild the index to clean up",
                extra={"project_id": project_id, "chunks": len(chunk_ids)},
            )

    def _audit(self, action: str, document: Document, details: dict) -> None:
        audit_service.record(
            self._db,
            actor_id=self._actor.id,
            action=action,
            entity_type="document",
            entity_id=document.id,
            details={"project_id": document.project_id, **details},
        )


def rebuild_index_from_database(db: Session, kb: KnowledgeBase, project_id: int) -> int:
    """Shared by the API and the ops script. No permission checks: callers do those."""
    batches = DocumentRepository(db).iter_project_chunks(project_id)
    return indexing.rebuild_project_index(kb, project_id, batches)


def max_upload_bytes() -> int:
    return get_settings().max_upload_mb * BYTES_PER_MB
