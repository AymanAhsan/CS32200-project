"""Catalogue filtering and sorting for the Smart Bookstore."""

from core import account_rules, config
from core import models as m
from core.models import Book
from core.store import Store, StoreError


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

    def rate_book(
        self, book: Book, user_id: str | None, stars: int, text: str
    ) -> tuple[str | None, m.RegisteredCustomer | None]:
        """Save a rating and return the comment status and any account change."""
        with self.store.locked():
            user = self.store.get_user(user_id)
            if user_id is not None and (
                user is None
                or isinstance(user, m.RegisteredCustomer)
                and user.is_suspended()
            ):
                raise StoreError("Your session has ended. Please try again.")
            purchaser = self.store.is_purchaser(user_id, book)
            rating = m.Rating(user_id, book.book_id, stars, purchaser)
            weight = config.PURCHASER_WEIGHT if purchaser else 1.0
            ratings = self.store.load_ratings(book)
            ratings.append(rating)
            lists = account_rules.reclassify_book(
                book.book_id, ratings, self.store.load("lists")
            )

            comment = None
            customer = None
            if text.strip():
                comment = m.Comment(user_id, book.book_id, text.strip())
                customer = account_rules.assess_comment(
                    comment, self.store.load_taboo().words, user
                )

            self.store.commit_review(rating, weight, lists, comment, customer)
            return comment.status if comment else None, customer
