"""Embed text and write it to the vector index. Services call these instead of numpy/faiss."""

from collections.abc import Iterable

import numpy as np

from app.kb.runtime import KnowledgeBase

ChunkBatch = list[tuple[int, str]]  # (chunk id, text)


def index_chunks(
    kb: KnowledgeBase, project_id: int, chunk_ids: list[int], texts: list[str]
) -> None:
    kb.vectors.add(project_id, chunk_ids, kb.embedder.embed(texts))


def rebuild_project_index(kb: KnowledgeBase, project_id: int, batches: Iterable[ChunkBatch]) -> int:
    """Re-embed all chunks (streamed in batches) and replace the project's index."""
    ids: list[int] = []
    vector_batches = []
    for batch in batches:
        ids.extend(chunk_id for chunk_id, _ in batch)
        vector_batches.append(kb.embedder.embed([text for _, text in batch]))
    if vector_batches:
        vectors = np.vstack(vector_batches)
    else:
        vectors = np.zeros((0, kb.embedder.dimension), dtype=np.float32)
    kb.vectors.replace_all(project_id, ids, vectors)
    return len(ids)


def search_projects(
    kb: KnowledgeBase, project_ids: list[int], query: str, k: int
) -> list[tuple[int, float]]:
    """(chunk id, cosine score) pairs, best first, across the given projects."""
    query_vector = kb.embedder.embed([query])[0]
    return [(hit.chunk_id, hit.score) for hit in kb.vectors.search(project_ids, query_vector, k)]
