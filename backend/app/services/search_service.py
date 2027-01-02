"""Semantic search over documents the user is allowed to read.

Scoping happens twice: only the user's project indexes are searched, and every hit is checked
again against those projects when it is resolved from the database (defence in depth).
"""

from sqlalchemy.orm import Session

from app.kb import indexing
from app.kb.runtime import KnowledgeBase
from app.models.user import User
from app.repositories.document_repository import DocumentRepository
from app.schemas.document import SearchRequest, SearchResult
from app.services.project_access import ProjectAccess
from app.services.project_service import ProjectService


class SearchService:
    def __init__(self, db: Session, actor: User, kb: KnowledgeBase) -> None:
        self._db = db
        self._actor = actor
        self._kb = kb

    def search(self, request: SearchRequest) -> list[SearchResult]:
        project_ids = self._searchable_project_ids(request.project_id)
        if not project_ids:
            return []
        hits = indexing.search_projects(self._kb, project_ids, request.query, request.k)
        resolved = DocumentRepository(self._db).ready_chunks_by_id(
            [chunk_id for chunk_id, _ in hits], project_ids
        )
        return [
            SearchResult.from_chunk(*resolved[chunk_id], score=score)
            for chunk_id, score in hits
            if chunk_id in resolved
        ]

    def _searchable_project_ids(self, project_id: int | None) -> list[int]:
        if project_id is not None:
            return [ProjectAccess(self._db, self._actor).viewable_project(project_id).id]
        projects = ProjectService(self._db, self._actor).list_visible(include_archived=True)
        return [project.id for project in projects]
