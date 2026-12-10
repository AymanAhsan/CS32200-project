"""Merge keyword and picture search scores (UC-04).

Rule from the design report: scale each score list so its best score is 1, add
the two scaled scores for each book (a book missing from one list scores 0 there)
and keep only books whose total is above 0, best first.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TypeVar

from core.models import Book

T = TypeVar("T")


def scale(results: Sequence[tuple[T, float]]) -> list[tuple[T, float]]:
    """Divide every score by the list's best score, so the best becomes 1.

    A list whose best score is 0 or below adds nothing, so it scales to [].
    """
    best = max((score for _, score in results), default=0.0)
    if best <= 0:
        return []
    return [(item, score / best) for item, score in results]


def combine(
    keyword: Sequence[tuple[Book, float]],
    picture: Sequence[tuple[Book, float]],
    limit: int = 20,
) -> list[tuple[Book, float]]:
    """Books ranked by scaled keyword score + scaled picture score (> 0 only)."""
    totals: dict[str, float] = {}
    books: dict[str, Book] = {}
    for results in (scale(keyword), scale(picture)):
        for book, score in results:
            books[book.book_id] = book
            totals[book.book_id] = totals.get(book.book_id, 0.0) + score
    ranked = sorted(
        (book_id for book_id, total in totals.items() if total > 0),
        key=lambda book_id: (-totals[book_id], books[book_id].title),
    )
    return [(books[book_id], totals[book_id]) for book_id in ranked[:limit]]
