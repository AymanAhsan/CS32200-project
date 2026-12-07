"""BM25 keyword search for the bookstore catalogue."""

import re

from rank_bm25 import BM25Okapi

from core.store import Store


def tokenize(text: str) -> list[str]:
    """Convert text into lowercase searchable words."""
    return re.findall(r"\w+", text.casefold())


class KeywordSearch:
    """Rank books using BM25 keyword relevance."""

    def __init__(self, store=None):
        self.store = store or Store()
        self.books = self.store.load("books")

        self.documents = [
            tokenize(
                " ".join(
                    [
                        book.title,
                        book.title,
                        book.author,
                        book.author,
                        book.category,
                        book.description or "",
                    ]
                )
            )
            for book in self.books
        ]

        self.index = BM25Okapi(self.documents) if self.documents else None

    def search(self, query: str, limit: int = 10):
        """Return matching books and relevance scores."""
        tokens = tokenize(query)

        if not tokens or self.index is None:
            return []

        scores = self.index.get_scores(tokens)

        results = [
            (book, float(score)) for book, score in zip(self.books, scores) if score > 0
        ]

        results.sort(
            key=lambda result: result[1],
            reverse=True,
        )

        return results[:limit]
