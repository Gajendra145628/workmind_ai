"""Per-project FAISS indexes persisted to disk.

PostgreSQL is the source of truth: each vector's id is its `document_chunks.id`, and an index can
always be rebuilt from the stored chunk text. Each project has its own index file, so search can
be restricted to exactly the projects a user may read.

Layout:  <index_dir>/project_<id>.faiss  and  project_<id>.json  (embedding model id + dimension)
"""

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path

import faiss
import numpy as np

from app.core.errors import IndexUnavailableError
from app.kb.embedder import Vectors


@dataclass(frozen=True)
class VectorHit:
    chunk_id: int
    score: float


class FaissVectorStore:
    def __init__(self, index_dir: Path, *, dimension: int, model_id: str) -> None:
        self._dir = index_dir
        self._dimension = dimension
        self._model_id = model_id
        self._indexes: dict[int, faiss.IndexIDMap2] = {}
        self._lock = threading.RLock()

    def add(self, project_id: int, ids: list[int], vectors: Vectors) -> None:
        if not ids:
            return
        self._check_shape(ids, vectors)
        with self._lock:
            index = self._load(project_id)
            index.add_with_ids(vectors, np.asarray(ids, dtype=np.int64))
            self._save(project_id, index)

    def remove(self, project_id: int, ids: list[int]) -> None:
        if not ids:
            return
        with self._lock:
            index = self._load(project_id)
            index.remove_ids(np.asarray(ids, dtype=np.int64))
            self._save(project_id, index)

    def replace_all(self, project_id: int, ids: list[int], vectors: Vectors) -> None:
        """Discard the project's index and build a fresh one (used by rebuilds)."""
        self._check_shape(ids, vectors)
        with self._lock:
            index = self._new_index()
            if ids:
                index.add_with_ids(vectors, np.asarray(ids, dtype=np.int64))
            self._save(project_id, index)

    def search(self, project_ids: list[int], query: Vectors, k: int) -> list[VectorHit]:
        """Top-k hits across the given projects, best first."""
        hits: list[VectorHit] = []
        with self._lock:
            for project_id in project_ids:
                hits.extend(self._search_one(project_id, query, k))
        return sorted(hits, key=lambda hit: hit.score, reverse=True)[:k]

    def count(self, project_id: int) -> int:
        with self._lock:
            return int(self._load(project_id).ntotal)

    def _search_one(self, project_id: int, query: Vectors, k: int) -> list[VectorHit]:
        index = self._load(project_id)
        if index.ntotal == 0:
            return []
        scores, ids = index.search(query.reshape(1, -1), min(k, index.ntotal))
        return [
            VectorHit(chunk_id=int(chunk_id), score=float(score))
            for chunk_id, score in zip(ids[0], scores[0], strict=True)
            if chunk_id != -1
        ]

    def _load(self, project_id: int) -> faiss.IndexIDMap2:
        if project_id in self._indexes:
            return self._indexes[project_id]
        index_path, meta_path = self._paths(project_id)
        if index_path.exists():
            self._check_metadata(project_id, meta_path)
            index = faiss.read_index(str(index_path))
        else:
            index = self._new_index()
        self._indexes[project_id] = index
        return index

    def _save(self, project_id: int, index: faiss.IndexIDMap2) -> None:
        """Write to temp files then rename, so a crash never leaves a half-written index."""
        self._dir.mkdir(parents=True, exist_ok=True)
        index_path, meta_path = self._paths(project_id)
        metadata = {"model_id": self._model_id, "dimension": self._dimension}
        _atomic_write(meta_path, json.dumps(metadata).encode("utf-8"))
        tmp_index = index_path.with_suffix(".faiss.tmp")
        faiss.write_index(index, str(tmp_index))
        os.replace(tmp_index, index_path)
        self._indexes[project_id] = index

    def _check_metadata(self, project_id: int, meta_path: Path) -> None:
        stored = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        if stored.get("model_id") != self._model_id or stored.get("dimension") != self._dimension:
            raise IndexUnavailableError(
                f"The index for project {project_id} was built with a different embedding model "
                f"({stored.get('model_id')}); rebuild it from the database."
            )

    def _check_shape(self, ids: list[int], vectors: Vectors) -> None:
        if vectors.shape != (len(ids), self._dimension):
            raise ValueError(
                f"expected vectors of shape ({len(ids)}, {self._dimension}), got {vectors.shape}"
            )

    def _new_index(self) -> faiss.IndexIDMap2:
        return faiss.IndexIDMap2(faiss.IndexFlatIP(self._dimension))

    def _paths(self, project_id: int) -> tuple[Path, Path]:
        stem = self._dir / f"project_{project_id}"
        return stem.with_suffix(".faiss"), stem.with_suffix(".json")


def _atomic_write(path: Path, content: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(content)
    os.replace(tmp, path)
