"""Brute-force cosine similarity search over saved vectors.

Picture search (CLIP) and chat retrieval (RAG) both store their vectors with
``Store.save_vectors`` and look them up here. NumPy is fast enough for a
catalogue of this size; the ``search(query_vec, k)`` interface stays the same
if this is ever swapped for FAISS.
"""

from collections.abc import Sequence

import numpy as np

from core.store import Store


class VectorIndex:
    """An in-memory index of row vectors, each with an id."""

    def __init__(
        self, vectors: np.ndarray | Sequence[Sequence[float]], ids: Sequence[str]
    ) -> None:
        matrix = np.asarray(vectors, dtype=np.float32)
        if matrix.size == 0:
            matrix = matrix.reshape(0, matrix.shape[-1] if matrix.ndim == 2 else 0)
        if matrix.ndim != 2:
            raise ValueError("Vectors must be a 2-D array with one row per id")
        if len(matrix) != len(ids):
            raise ValueError("Need exactly one id for each vector row")
        self.ids = list(ids)
        self.dim = matrix.shape[1]
        self._unit = _normalise_rows(matrix)

    @classmethod
    def load(cls, store: Store, name: str) -> "VectorIndex | None":
        """The index saved as index/<name>.npy, or None if it has not been built."""
        saved = store.load_vectors(name)
        if saved is None:
            return None
        vectors, ids = saved
        return cls(vectors, ids)

    def __len__(self) -> int:
        return len(self.ids)

    def search(
        self, query_vec: np.ndarray | Sequence[float], k: int
    ) -> list[tuple[str, float]]:
        """The k most similar ids with their cosine scores, best first.

        Scores range from -1 to 1. A zero vector (in the index or as the
        query) scores 0. Equal scores keep the order the vectors were saved in.
        """
        if k <= 0 or not self.ids:
            return []
        query = np.asarray(query_vec, dtype=np.float32).reshape(-1)
        if query.shape[0] != self.dim:
            raise ValueError(
                f"Query has {query.shape[0]} dimensions but the index has {self.dim}"
            )
        norm = float(np.linalg.norm(query))
        if norm == 0.0:
            scores = np.zeros(len(self.ids), dtype=np.float32)
        else:
            scores = self._unit @ (query / norm)
        order = np.argsort(-scores, kind="stable")[:k]
        return [(self.ids[i], float(scores[i])) for i in order]


def _normalise_rows(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0  # zero rows stay zero and score 0
    return matrix / norms
