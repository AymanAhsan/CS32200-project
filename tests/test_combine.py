"""Combined keyword + picture search scoring (UC-04)."""

import pytest

from core.models import Book
from core.search.combine import combine, scale


def book(book_id: str, title: str | None = None) -> Book:
    return Book(book_id, title or book_id, "Author", "Fiction", None, "", 10.0)


A, B, C, D = (
    book("a", "Alpha"),
    book("b", "Beta"),
    book("c", "Gamma"),
    book("d", "Delta"),
)


def test_scale_makes_the_best_score_one():
    assert scale([(A, 4.0), (B, 2.0), (C, 1.0)]) == [(A, 1.0), (B, 0.5), (C, 0.25)]


def test_scale_of_an_empty_or_non_positive_list_adds_nothing():
    assert scale([]) == []
    assert scale([(A, 0.0), (B, -0.2)]) == []


def test_scores_are_scaled_then_added():
    # Raw scales differ (BM25 ~ 8, cosine ~ 0.3); after scaling both best = 1.
    keyword = [(A, 8.0), (B, 4.0)]
    picture = [(B, 0.30), (C, 0.15)]
    result = combine(keyword, picture)
    assert [(b.book_id, round(s, 3)) for b, s in result] == [
        ("b", 1.5),  # 0.5 + 1.0
        ("a", 1.0),  # 1.0 + 0 (missing from picture)
        ("c", 0.5),  # 0 + 0.5 (missing from keyword)
    ]


def test_missing_score_counts_as_zero():
    result = combine([(A, 2.0)], [(B, 1.0)])
    assert {b.book_id: s for b, s in result} == {"a": 1.0, "b": 1.0}


def test_only_totals_above_zero_are_kept():
    result = combine([(A, 5.0), (D, 0.0)], [(B, 0.4), (C, -0.1)])
    assert [b.book_id for b, _ in result] == ["a", "b"]


def test_one_empty_list_ranks_by_the_other():
    assert [b.book_id for b, _ in combine([], [(C, 0.2), (A, 0.4)])] == ["a", "c"]
    assert combine([], []) == []


def test_ties_break_by_title_and_limit_applies():
    result = combine([(C, 1.0), (A, 1.0), (B, 1.0)], [], limit=2)
    assert [b.title for b, _ in result] == ["Alpha", "Beta"]


@pytest.mark.parametrize("limit", [0, 1, 3])
def test_limit(limit):
    assert len(combine([(A, 3.0), (B, 2.0), (C, 1.0)], [], limit=limit)) == limit
