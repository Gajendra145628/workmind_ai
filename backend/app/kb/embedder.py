"""Text → vector. Vectors are float32 and L2-normalised, so inner product = cosine similarity."""

import hashlib
import re
from functools import cached_property
from typing import Protocol

import numpy as np
import numpy.typing as npt

Vectors = npt.NDArray[np.float32]

HASHING_DIMENSION = 384
TOKEN = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    @property
    def dimension(self) -> int: ...

    @property
    def model_id(self) -> str:
        """Identifies the model so an index built with a different one can be detected."""
        ...

    def embed(self, texts: list[str]) -> Vectors: ...


class SentenceTransformerEmbedder:
    """Local embedding model; downloaded once to the Hugging Face cache on first use."""

    def __init__(self, model_name: str) -> None:
        self._model_name = model_name

    @property
    def model_id(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return int(self._model.get_sentence_embedding_dimension())

    def embed(self, texts: list[str]) -> Vectors:
        vectors = self._model.encode(
            texts, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False
        )
        return np.asarray(vectors, dtype=np.float32)

    @cached_property
    def _model(self):  # type: ignore[no-untyped-def]  # vendor type stays inside this class
        from sentence_transformers import SentenceTransformer  # heavy import, load lazily

        return SentenceTransformer(self._model_name, device="cpu")


class HashingEmbedder:
    """Deterministic bag-of-words hashing. No model download; texts sharing words score higher.

    Good enough for tests and offline demos, not for real semantic search.
    """

    def __init__(self, dimension: int = HASHING_DIMENSION) -> None:
        self._dimension = dimension

    @property
    def model_id(self) -> str:
        return f"hashing-{self._dimension}"

    @property
    def dimension(self) -> int:
        return self._dimension

    def embed(self, texts: list[str]) -> Vectors:
        vectors = np.zeros((len(texts), self._dimension), dtype=np.float32)
        for row, text in enumerate(texts):
            for token in TOKEN.findall(text.lower()):
                vectors[row, self._bucket(token)] += 1.0
        return _normalise(vectors)

    def _bucket(self, token: str) -> int:
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        return int.from_bytes(digest, "big") % self._dimension


def _normalise(vectors: Vectors) -> Vectors:
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (vectors / norms).astype(np.float32)
