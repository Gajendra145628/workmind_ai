from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_ingestion_runner
from app.core.config import get_settings
from app.kb.embedder import SentenceTransformerEmbedder
from app.kb.runtime import KnowledgeBase, build_knowledge_base, get_knowledge_base
from app.main import app
from app.models.audit import AuditLog
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.models.project import Project
from app.models.user import User
from app.services.ingestion_service import IngestionService
from tests.conftest import Team
from tests.fixtures.documents import make_docx, make_pdf

API = "/api/v1"
Headers = Callable[[User], dict[str, str]]

ARCHITECTURE_MD = (
    "# Architecture\nThe API is built with FastAPI and talks to PostgreSQL.\n\n"
    "# Deployment\nWe deploy to Kubernetes every Friday using Helm charts.\n"
)


def _upload(
    client: TestClient,
    project_id: int,
    user: User,
    headers_for: Headers,
    filename: str = "architecture.md",
    content: bytes = ARCHITECTURE_MD.encode(),
):
    return client.post(
        f"{API}/projects/{project_id}/documents",
        files={"file": (filename, content)},
        headers=headers_for(user),
    )


def _chunk_count(db: Session, document_id: int) -> int:
    query = select(func.count()).where(DocumentChunk.document_id == document_id)
    return db.scalar(query) or 0


# --- upload and ingestion -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("filename", "content", "expected_page", "expected_section"),
    [
        ("arch.md", ARCHITECTURE_MD.encode(), None, "Deployment"),
        ("arch.txt", b"We deploy to Kubernetes every Friday.", None, None),
        ("arch.pdf", make_pdf(["Intro", "We deploy to Kubernetes every Friday."]), 2, None),
        (
            "arch.docx",
            make_docx([("heading", "Deployment"), ("para", "We deploy to Kubernetes weekly.")]),
            None,
            "Deployment",
        ),
    ],
)
def test_upload_indexes_each_format_with_source_reference(
    kb_client: TestClient,
    db: Session,
    kb: KnowledgeBase,
    team: Team,
    headers_for: Headers,
    filename: str,
    content: bytes,
    expected_page: int | None,
    expected_section: str | None,
) -> None:
    resp = _upload(kb_client, team.project.id, team.manager, headers_for, filename, content)
    assert resp.status_code == 202
    assert resp.json()["status"] == "PROCESSING"  # indexing happens after the response

    doc = kb_client.get(f"{API}/documents/{resp.json()['id']}", headers=headers_for(team.alice))
    assert doc.json()["status"] == "READY", doc.json()
    chunks = doc.json()["chunk_count"]
    assert chunks > 0
    assert chunks == _chunk_count(db, doc.json()["id"]) == kb.vectors.count(team.project.id)

    results = kb_client.post(
        f"{API}/search", json={"query": "deploy kubernetes"}, headers=headers_for(team.alice)
    ).json()
    assert results[0]["document_name"] == filename
    assert (results[0]["page"], results[0]["section"]) == (expected_page, expected_section)


def test_only_managers_upload(kb_client: TestClient, team: Team, headers_for: Headers) -> None:
    assert _upload(kb_client, team.project.id, team.alice, headers_for).status_code == 403
    assert _upload(kb_client, team.project.id, team.outsider, headers_for).status_code == 404
    assert _upload(kb_client, team.project.id, team.admin, headers_for).status_code == 202


def test_upload_to_archived_project_is_refused(
    kb_client: TestClient, db: Session, team: Team, headers_for: Headers
) -> None:
    kb_client.post(f"{API}/projects/{team.project.id}/archive", headers=headers_for(team.manager))
    assert _upload(kb_client, team.project.id, team.manager, headers_for).status_code == 422


@pytest.mark.parametrize(
    ("filename", "content", "expected"),
    [
        ("malware.exe", b"MZ", 415),
        ("fake.pdf", b"not a pdf", 415),
        ("empty.md", b"", 415),
    ],
)
def test_invalid_uploads_are_rejected_and_nothing_is_stored(
    kb_client: TestClient,
    db: Session,
    team: Team,
    headers_for: Headers,
    filename: str,
    content: bytes,
    expected: int,
) -> None:
    resp = _upload(kb_client, team.project.id, team.manager, headers_for, filename, content)
    assert resp.status_code == expected
    assert db.scalar(select(func.count()).select_from(Document)) == 0


def test_oversized_upload_is_rejected(
    kb_client: TestClient, team: Team, headers_for: Headers, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    big = b"a " * (1024 * 1024)
    resp = _upload(kb_client, team.project.id, team.manager, headers_for, "big.txt", big)
    assert resp.status_code == 413


def test_duplicate_upload_is_rejected(
    kb_client: TestClient, team: Team, headers_for: Headers
) -> None:
    assert _upload(kb_client, team.project.id, team.manager, headers_for).status_code == 202
    again = _upload(kb_client, team.project.id, team.manager, headers_for, filename="copy.md")
    assert again.status_code == 409


@pytest.mark.parametrize(
    ("filename", "content", "reason"),
    [
        ("broken.pdf", b"%PDF-1.4 truncated garbage", "Could not read PDF"),
        ("blank.md", b"   \n\n  ", "no extractable text"),
    ],
)
def test_unparseable_document_is_marked_failed_with_reason(
    kb_client: TestClient,
    db: Session,
    team: Team,
    headers_for: Headers,
    filename: str,
    content: bytes,
    reason: str,
) -> None:
    resp = _upload(kb_client, team.project.id, team.manager, headers_for, filename, content)
    doc = kb_client.get(f"{API}/documents/{resp.json()['id']}", headers=headers_for(team.manager))
    assert doc.json()["status"] == "FAILED"
    assert reason in doc.json()["error"]
    assert _chunk_count(db, resp.json()["id"]) == 0


def test_upload_is_audited(
    kb_client: TestClient, db: Session, team: Team, headers_for: Headers
) -> None:
    _upload(kb_client, team.project.id, team.manager, headers_for)
    audit = db.scalar(select(AuditLog).where(AuditLog.action == "document.uploaded"))
    assert audit is not None and audit.details["filename"] == "architecture.md"


# --- listing ------------------------------------------------------------------------------------


def test_members_list_documents_outsiders_cannot(
    kb_client: TestClient, team: Team, headers_for: Headers
) -> None:
    _upload(kb_client, team.project.id, team.manager, headers_for)
    url = f"{API}/projects/{team.project.id}/documents"
    listed = kb_client.get(url, headers=headers_for(team.bob)).json()
    assert [d["filename"] for d in listed] == ["architecture.md"]
    assert kb_client.get(url, headers=headers_for(team.outsider)).status_code == 404
    doc_url = f"{API}/documents/{listed[0]['id']}"
    assert kb_client.get(doc_url, headers=headers_for(team.outsider)).status_code == 404


# --- delete, re-index, rebuild ------------------------------------------------------------------


def test_delete_removes_rows_vectors_and_file(
    kb_client: TestClient, db: Session, kb: KnowledgeBase, team: Team, headers_for: Headers
) -> None:
    document_id = _upload(kb_client, team.project.id, team.manager, headers_for).json()["id"]
    stored_file = kb.files.path_for(db.get(Document, document_id).storage_path)
    assert stored_file.exists()

    url = f"{API}/documents/{document_id}"
    assert kb_client.delete(url, headers=headers_for(team.alice)).status_code == 403
    assert kb_client.delete(url, headers=headers_for(team.manager)).status_code == 204

    assert db.get(Document, document_id) is None
    assert _chunk_count(db, document_id) == 0
    assert kb.vectors.count(team.project.id) == 0
    assert not stored_file.exists()
    assert db.scalar(select(AuditLog).where(AuditLog.action == "document.deleted"))


def test_reindex_replaces_chunks(
    kb_client: TestClient, db: Session, kb: KnowledgeBase, team: Team, headers_for: Headers
) -> None:
    document_id = _upload(kb_client, team.project.id, team.manager, headers_for).json()["id"]
    old_ids = set(
        db.scalars(select(DocumentChunk.id).where(DocumentChunk.document_id == document_id))
    )

    resp = kb_client.post(
        f"{API}/documents/{document_id}/reindex", headers=headers_for(team.manager)
    )
    assert resp.status_code == 202

    new_ids = set(
        db.scalars(select(DocumentChunk.id).where(DocumentChunk.document_id == document_id))
    )
    assert new_ids and new_ids.isdisjoint(old_ids)
    assert db.get(Document, document_id).status == DocumentStatus.READY
    assert kb.vectors.count(team.project.id) == len(new_ids)


def test_reindex_while_processing_is_refused(
    kb_client: TestClient, db: Session, team: Team, headers_for: Headers
) -> None:
    document_id = _upload(kb_client, team.project.id, team.manager, headers_for).json()["id"]
    db.get(Document, document_id).status = DocumentStatus.PROCESSING
    db.commit()
    url = f"{API}/documents/{document_id}/reindex"
    assert kb_client.post(url, headers=headers_for(team.manager)).status_code == 409


def test_rebuild_restores_a_lost_index(
    kb_client: TestClient, kb: KnowledgeBase, team: Team, headers_for: Headers
) -> None:
    _upload(kb_client, team.project.id, team.manager, headers_for)
    expected = kb.vectors.count(team.project.id)
    kb.vectors.replace_all(team.project.id, [], kb.embedder.embed([])[:0])  # simulate a lost index
    assert kb.vectors.count(team.project.id) == 0

    url = f"{API}/projects/{team.project.id}/documents/rebuild-index"
    assert kb_client.post(url, headers=headers_for(team.alice)).status_code == 403
    resp = kb_client.post(url, headers=headers_for(team.manager))
    assert resp.json() == {"project_id": team.project.id, "chunks_indexed": expected}
    assert kb.vectors.count(team.project.id) == expected


# --- search scoping -----------------------------------------------------------------------------


def _search(client: TestClient, user: User, headers_for: Headers, **body: object) -> list[dict]:
    resp = client.post(f"{API}/search", json=body, headers=headers_for(user))
    assert resp.status_code == 200, resp.json()
    return resp.json()


def test_search_never_returns_other_projects_documents(
    kb_client: TestClient,
    team: Team,
    make_project: Callable[..., Project],
    headers_for: Headers,
) -> None:
    """The core access rule for RAG: identical content in a project you're not in stays hidden."""
    secret = make_project(team.manager, name="Secret")
    _upload(kb_client, team.project.id, team.manager, headers_for, "open.md", b"launch plan alpha")
    _upload(kb_client, secret.id, team.manager, headers_for, "secret.md", b"launch plan alpha!")

    alice_sees = {
        r["document_name"] for r in _search(kb_client, team.alice, headers_for, query="launch plan")
    }
    assert alice_sees == {"open.md"}
    manager_sees = {
        r["document_name"]
        for r in _search(kb_client, team.manager, headers_for, query="launch plan")
    }
    assert manager_sees == {"open.md", "secret.md"}
    assert _search(kb_client, team.outsider, headers_for, query="launch plan") == []

    by_project = kb_client.post(
        f"{API}/search",
        json={"query": "launch plan", "project_id": secret.id},
        headers=headers_for(team.alice),
    )
    assert by_project.status_code == 404


def test_search_ignores_vectors_whose_chunks_are_gone(
    kb_client: TestClient, db: Session, team: Team, headers_for: Headers
) -> None:
    """Stale vectors (e.g. a failed cleanup) must never surface as results."""
    document_id = _upload(kb_client, team.project.id, team.manager, headers_for).json()["id"]
    db.query(DocumentChunk).filter(DocumentChunk.document_id == document_id).delete()
    db.commit()
    assert _search(kb_client, team.alice, headers_for, query="kubernetes deploy") == []


def test_search_respects_k(kb_client: TestClient, team: Team, headers_for: Headers) -> None:
    for n in range(3):
        _upload(
            kb_client,
            team.project.id,
            team.manager,
            headers_for,
            f"d{n}.md",
            f"deploy {n}".encode(),
        )
    assert len(_search(kb_client, team.alice, headers_for, query="deploy", k=2)) == 2


# --- failure handling ---------------------------------------------------------------------------


class _BrokenEmbedder:
    """Fails like a crashed model would, after chunks were already flushed to the DB."""

    def __init__(self, dimension: int) -> None:
        self.dimension = dimension
        self.model_id = "broken"

    def embed(self, texts: list[str]):
        raise RuntimeError("model crashed")


def test_unexpected_failure_leaves_no_partial_data(
    kb_client: TestClient, db: Session, kb: KnowledgeBase, team: Team, headers_for: Headers
) -> None:
    broken = replace(kb, embedder=_BrokenEmbedder(kb.embedder.dimension))
    app.dependency_overrides[get_ingestion_runner] = lambda: (
        lambda document_id: IngestionService(db, broken).ingest(document_id)
    )
    document_id = _upload(kb_client, team.project.id, team.manager, headers_for).json()["id"]

    document = db.get(Document, document_id)
    assert document.status == DocumentStatus.FAILED
    assert "Unexpected error" in document.error  # internal details stay in the logs
    assert _chunk_count(db, document_id) == 0
    assert kb.vectors.count(team.project.id) == 0


def test_ingesting_a_deleted_document_is_a_no_op(db: Session, kb: KnowledgeBase) -> None:
    IngestionService(db, kb).ingest(999_999)  # must not raise


@pytest.mark.live
def test_real_model_end_to_end(
    client: TestClient, db: Session, team: Team, headers_for: Headers, tmp_path: Path
) -> None:
    """Upload → parse → MiniLM embeddings → FAISS → semantic search (no shared keywords)."""
    settings = get_settings().model_copy(update={"data_dir": tmp_path})
    real_kb = build_knowledge_base(
        settings, SentenceTransformerEmbedder("sentence-transformers/all-MiniLM-L6-v2")
    )
    app.dependency_overrides[get_knowledge_base] = lambda: real_kb
    app.dependency_overrides[get_ingestion_runner] = lambda: (
        lambda document_id: IngestionService(db, real_kb).ingest(document_id)
    )
    content = (
        b"# Release process\nWe ship the service to production every Friday afternoon.\n\n"
        b"# Team lunch\nThe office orders pizza on Wednesdays.\n"
    )
    _upload(client, team.project.id, team.manager, headers_for, "handbook.md", content)
    results = _search(client, team.alice, headers_for, query="When do we deploy?")
    assert results[0]["section"] == "Release process"
