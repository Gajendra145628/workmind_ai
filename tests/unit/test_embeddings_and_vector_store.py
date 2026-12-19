from pathlib import Path

import numpy as np
import pytest

from app.core.errors import IndexUnavailableError
from app.kb.embedder import HashingEmbedder, SentenceTransformerEmbedder
from app.kb.vector_store import FaissVectorStore

DIM = 384


@pytest.fixture
def embedder() -> HashingEmbedder:
    return HashingEmbedder(DIM)


@pytest.fixture
def store(tmp_path: Path) -> FaissVectorStore:
    return FaissVectorStore(tmp_path, dimension=DIM, model_id="hashing-384")


# --- embedder -----------------------------------------------------------------------------------


def test_hashing_embedder_is_deterministic_and_normalised(embedder: HashingEmbedder) -> None:
    first, second = embedder.embed(["Deploy with Kubernetes", "Deploy with Kubernetes"])
    assert first.dtype == np.float32 and first.shape == (DIM,)
    assert np.allclose(first, second)
    assert np.isclose(np.linalg.norm(first), 1.0)


def test_hashing_embedder_scores_shared_words_higher(embedder: HashingEmbedder) -> None:
    query, related, unrelated = embedder.embed(
        ["database migration plan", "the database migration runs nightly", "lunch menu on friday"]
    )
    assert query @ related > query @ unrelated


def test_hashing_embedder_handles_empty_text(embedder: HashingEmbedder) -> None:
    assert not embedder.embed([""]).any()


@pytest.mark.live
def test_sentence_transformer_understands_meaning() -> None:
    """Learning test for the real model (downloads ~90 MB on first run)."""
    model = SentenceTransformerEmbedder("sentence-transformers/all-MiniLM-L6-v2")
    query, paraphrase, unrelated = model.embed(
        ["How do we deploy the app?", "Release process for shipping the service", "Office party"]
    )
    assert model.dimension == DIM
    assert query @ paraphrase > query @ unrelated


# --- vector store -------------------------------------------------------------------------------


def test_add_and_search_returns_best_first(
    store: FaissVectorStore, embedder: HashingEmbedder
) -> None:
    texts = ["kubernetes deployment guide", "holiday calendar", "kubernetes cluster sizing"]
    store.add(1, [10, 11, 12], embedder.embed(texts))
    hits = store.search([1], embedder.embed(["kubernetes deployment"])[0], k=2)
    assert [h.chunk_id for h in hits] == [10, 12]
    assert hits[0].score > hits[1].score


def test_search_is_limited_to_requested_projects(
    store: FaissVectorStore, embedder: HashingEmbedder
) -> None:
    store.add(1, [1], embedder.embed(["secret roadmap for project one"]))
    store.add(2, [2], embedder.embed(["secret roadmap for project two"]))
    query = embedder.embed(["secret roadmap"])[0]
    assert {h.chunk_id for h in store.search([1], query, k=5)} == {1}
    assert {h.chunk_id for h in store.search([1, 2], query, k=5)} == {1, 2}
    assert store.search([3], query, k=5) == []  # project with no index yet


def test_remove_and_count(store: FaissVectorStore, embedder: HashingEmbedder) -> None:
    store.add(1, [1, 2, 3], embedder.embed(["a", "b", "c"]))
    store.remove(1, [2])
    assert store.count(1) == 2
    assert 2 not in {h.chunk_id for h in store.search([1], embedder.embed(["b"])[0], k=5)}


def test_index_persists_across_instances(
    tmp_path: Path, store: FaissVectorStore, embedder: HashingEmbedder
) -> None:
    store.add(7, [42], embedder.embed(["persist me"]))
    reopened = FaissVectorStore(tmp_path, dimension=DIM, model_id="hashing-384")
    assert [h.chunk_id for h in reopened.search([7], embedder.embed(["persist me"])[0], k=1)] == [
        42
    ]


def test_replace_all_discards_old_vectors(
    store: FaissVectorStore, embedder: HashingEmbedder
) -> None:
    store.add(1, [1, 2], embedder.embed(["old", "stale"]))
    store.replace_all(1, [3], embedder.embed(["fresh"]))
    assert store.count(1) == 1
    store.replace_all(1, [], np.zeros((0, DIM), dtype=np.float32))
    assert store.count(1) == 0


def test_index_from_another_model_is_refused(
    tmp_path: Path, store: FaissVectorStore, embedder: HashingEmbedder
) -> None:
    store.add(1, [1], embedder.embed(["x"]))
    other_model = FaissVectorStore(tmp_path, dimension=DIM, model_id="some-other-model")
    with pytest.raises(IndexUnavailableError, match="rebuild"):
        other_model.count(1)


def test_shape_mismatch_is_rejected(store: FaissVectorStore) -> None:
    with pytest.raises(ValueError, match="shape"):
        store.add(1, [1, 2], np.zeros((1, DIM), dtype=np.float32))
