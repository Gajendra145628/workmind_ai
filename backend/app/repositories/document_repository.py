from collections.abc import Iterator, Sequence

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.models.document import Document, DocumentChunk, DocumentStatus

REBUILD_BATCH_SIZE = 256


class DocumentRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def find(self, document_id: int) -> Document | None:
        return self._db.get(Document, document_id)

    def list_for_project(self, project_id: int) -> list[Document]:
        query = (
            select(Document)
            .where(Document.project_id == project_id)
            .order_by(Document.created_at.desc(), Document.id.desc())
        )
        return list(self._db.scalars(query))

    def find_by_checksum(self, project_id: int, checksum: str) -> Document | None:
        query = select(Document).where(
            Document.project_id == project_id, Document.checksum == checksum
        )
        return self._db.scalars(query).first()

    def fail_processing(self, reason: str) -> int:
        """Mark every PROCESSING document FAILED; returns how many there were."""
        query = (
            update(Document)
            .where(Document.status == DocumentStatus.PROCESSING)
            .values(status=DocumentStatus.FAILED, error=reason)
            .returning(Document.id)
        )
        return len(self._db.scalars(query).all())

    def chunk_ids(self, document_id: int) -> list[int]:
        query = select(DocumentChunk.id).where(DocumentChunk.document_id == document_id)
        return list(self._db.scalars(query))

    def delete_chunks(self, document_id: int) -> None:
        self._db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))

    def iter_project_chunks(self, project_id: int) -> Iterator[list[tuple[int, str]]]:
        """(id, text) of every chunk of the project's READY documents, in batches."""
        query = (
            select(DocumentChunk.id, DocumentChunk.text)
            .join(Document)
            .where(
                DocumentChunk.project_id == project_id,
                Document.status == DocumentStatus.READY,
            )
            .order_by(DocumentChunk.id)
            .execution_options(yield_per=REBUILD_BATCH_SIZE)
        )
        for partition in self._db.execute(query).tuples().partitions():
            yield list(partition)

    def ready_chunks_by_id(
        self, chunk_ids: Sequence[int], project_ids: Sequence[int]
    ) -> dict[int, tuple[DocumentChunk, Document]]:
        """Resolve vector hits to chunks, keeping only READY documents in allowed projects."""
        query = (
            select(DocumentChunk, Document)
            .join(Document)
            .where(
                DocumentChunk.id.in_(chunk_ids),
                DocumentChunk.project_id.in_(project_ids),
                Document.status == DocumentStatus.READY,
            )
        )
        return {chunk.id: (chunk, document) for chunk, document in self._db.execute(query).tuples()}
