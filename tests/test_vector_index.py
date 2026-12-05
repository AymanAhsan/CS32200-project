import numpy as np
import pytest

from core.store import Store
from core.vector_index import VectorIndex


@pytest.fixture
def index():
    vectors = [
        [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0],
        [1.0, 1.0, 0.0],
        [-1.0, 0.0, 0.0],
    ]
    return VectorIndex(vectors, ["east", "north", "north_east", "west"])


def test_results_are_best_first_with_cosine_scores(index):
    results = index.search([2.0, 0.0, 0.0], k=4)

    assert [doc_id for doc_id, _ in results] == ["east", "north_east", "north", "west"]
    scores = [score for _, score in results]
    assert scores == pytest.approx([1.0, 1 / np.sqrt(2), 0.0, -1.0])


def test_scores_ignore_vector_length(index):
    short = index.search([1.0, 1.0, 0.0], k=1)
    long = index.search([50.0, 50.0, 0.0], k=1)

    assert short == long
    assert short[0][0] == "north_east"
    assert short[0][1] == pytest.approx(1.0)


def test_k_limits_results_and_larger_k_returns_everything(index):
    assert len(index.search([1, 0, 0], k=2)) == 2
    assert len(index.search([1, 0, 0], k=100)) == 4


def test_zero_or_negative_k_returns_nothing(index):
    assert index.search([1, 0, 0], k=0) == []
    assert index.search([1, 0, 0], k=-1) == []


def test_empty_index_returns_nothing():
    empty = VectorIndex(np.zeros((0, 3)), [])

    assert len(empty) == 0
    assert empty.search([1, 0, 0], k=3) == []


def test_zero_query_and_zero_rows_score_zero_without_errors():
    index = VectorIndex([[0.0, 0.0], [1.0, 0.0]], ["blank", "x"])

    assert index.search([0.0, 0.0], k=2) == [("blank", 0.0), ("x", 0.0)]
    assert index.search([1.0, 0.0], k=2) == [("x", pytest.approx(1.0)), ("blank", 0.0)]


def test_ties_keep_saved_order():
    index = VectorIndex([[1, 0], [1, 0], [1, 0]], ["a", "b", "c"])

    assert [doc_id for doc_id, _ in index.search([1, 0], k=3)] == ["a", "b", "c"]


def test_scores_are_plain_floats(index):
    _, score = index.search([1, 0, 0], k=1)[0]

    assert type(score) is float


def test_wrong_query_dimension_is_rejected(index):
    with pytest.raises(ValueError, match="dimensions"):
        index.search([1.0, 0.0], k=1)


def test_mismatched_ids_or_shape_are_rejected():
    with pytest.raises(ValueError, match="one id"):
        VectorIndex([[1.0, 0.0]], ["a", "b"])
    with pytest.raises(ValueError, match="2-D"):
        VectorIndex([1.0, 0.0], ["a", "b"])


def test_load_reads_vectors_saved_through_store(tmp_path):
    store = Store(tmp_path)
    store.save_vectors("rag", np.array([[0.0, 1.0], [1.0, 0.0]]), ["c1", "c2"])

    index = VectorIndex.load(store, "rag")

    assert index is not None
    assert index.search([1.0, 0.1], k=1)[0][0] == "c2"


def test_load_returns_none_when_index_not_built(tmp_path):
    assert VectorIndex.load(Store(tmp_path), "covers") is None
