"""Catalogue filtering and sorting for the Smart Bookstore."""

from core.models import Book
from core.store import Store


class Catalog:
    def __init__(self, store: Store | None = None):
        self.store = store if store is not None else Store()

    def browse(
        self,
        category: str | None = None,
        author: str | None = None,
        year: int | None = None,
    ) -> list[Book]:
        books = self.store.load("books")

        if category:
            books = [
                book
                for book in books
                if book.category.casefold() == category.casefold()
            ]

        if author:
            books = [
                book for book in books if book.author.casefold() == author.casefold()
            ]

        if year is not None:
            books = [
                book for book in books if book.pub_date and book.pub_date.year == year
            ]

        return sorted(books, key=lambda book: book.title.casefold())

    def get_book(self, book_id: str) -> Book | None:
        return self.store.get_book(book_id)

    def categories(self) -> list[str]:
        return sorted({book.category for book in self.store.load("books")})

    def authors(self) -> list[str]:
        return sorted({book.author for book in self.store.load("books")})

    def years(self) -> list[int]:
        return sorted(
            {
                book.pub_date.year
                for book in self.store.load("books")
                if book.pub_date is not None
            },
            reverse=True,
        )
