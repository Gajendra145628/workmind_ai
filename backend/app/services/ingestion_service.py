"""Turns an uploaded document into searchable chunks: parse → chunk → embed → index.

Runs after the upload request has returned (FastAPI background task), with its own DB session.
Outcome is recorded on the document: READY with a chunk count, or FAILED with a reason.
"""

import logging

from sqlalchemy.orm import Session

from app.core.errors import DocumentParseError
from app.kb import indexing
from app.kb.chunker import Chunk, chunk_sections
from app.kb.parsers import parse_document
from app.kb.runtime import KnowledgeBase
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.repositories.document_repository import DocumentRepository

logger = logging.getLogger(__name__)
ERROR_MAX_LENGTH = 2000
UNEXPECTED_FAILURE = "Unexpected error while indexing the document; see server logs"
INTERRUPTED = "Indexing was interrupted by a restart; re-index the document to try again"


class IngestionService:
    def __init__(self, db: Session, kb: KnowledgeBase) -> None:
        self._db = db
        self._kb = kb
        self._documents = DocumentRepository(db)

    def ingest(self, document_id: int) -> None:
        document = self._documents.find(document_id)
        if document is None:  # deleted before processing started; nothing to do
            return
        try:
            path = self._kb.files.path_for(document.storage_path)
            chunks = chunk_sections(parse_document(path, document.extension))
            self._store_chunks(document, chunks)
        except DocumentParseError as exc:
            self._mark_failed(document_id, exc.message)
        except Exception:
            logger.exception("document ingestion failed", extra={"document_id": document_id})
            self._mark_failed(document_id, UNEXPECTED_FAILURE)

    def _store_chunks(self, document: Document, chunks: list[Chunk]) -> None:
        rows = [_to_row(document, chunk) for chunk in chunks]
        self._db.add_all(rows)
        self._db.flush()  # assigns chunk ids, which become the vector ids
        chunk_ids = [row.id for row in rows]
        indexing.index_chunks(self._kb, document.project_id, chunk_ids, [row.text for row in rows])
        document.status = DocumentStatus.READY
        document.chunk_count = len(rows)
        document.error = None
        try:
            self._db.commit()
        except Exception:
            self._kb.vectors.remove(document.project_id, chunk_ids)
            raise

    def _mark_failed(self, document_id: int, reason: str) -> None:
        self._db.rollback()
        document = self._documents.find(document_id)
        if document is None:
            return
        document.status = DocumentStatus.FAILED
        document.error = reason[:ERROR_MAX_LENGTH]
        document.chunk_count = 0
        self._db.commit()


def fail_interrupted_documents(db: Session) -> int:
    """Release documents a previous process left PROCESSING, so they can be re-indexed.

    Call only at startup: it assumes this is the only API process, so nothing is indexing yet.
    """
    count = DocumentRepository(db).fail_processing(INTERRUPTED)
    db.commit()
    return count


def _to_row(document: Document, chunk: Chunk) -> DocumentChunk:
    return DocumentChunk(
        document_id=document.id,
        project_id=document.project_id,
        chunk_index=chunk.index,
        text=chunk.text,
        page=chunk.page,
        section=chunk.section,
    )
