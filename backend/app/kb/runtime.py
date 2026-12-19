"""Builds the knowledge-base components once per process from settings."""

from dataclasses import dataclass
from functools import lru_cache

from app.core.config import Settings, get_settings
from app.kb.embedder import Embedder, HashingEmbedder, SentenceTransformerEmbedder
from app.kb.file_store import LocalFileStore
from app.kb.vector_store import FaissVectorStore


@dataclass(frozen=True)
class KnowledgeBase:
    embedder: Embedder
    vectors: FaissVectorStore
    files: LocalFileStore


def build_knowledge_base(settings: Settings, embedder: Embedder) -> KnowledgeBase:
    return KnowledgeBase(
        embedder=embedder,
        vectors=FaissVectorStore(
            settings.index_dir, dimension=embedder.dimension, model_id=embedder.model_id
        ),
        files=LocalFileStore(settings.uploads_dir),
    )


def build_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "hashing":
        return HashingEmbedder()
    return SentenceTransformerEmbedder(settings.embedding_model)


@lru_cache
def get_knowledge_base() -> KnowledgeBase:
    settings = get_settings()
    return build_knowledge_base(settings, build_embedder(settings))
