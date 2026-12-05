"""Home page top 3 (UC-02).

- RC/VC: every book the customer has not viewed or bought scores
  (history books in the same category) + (history books by the same author).
  The best three are shown; empty slots are filled with popular books.
- VS/SU: the three books with the most views + purchases.
- Unreadable history: show popular books and log the error.
"""

import logging
from collections import Counter

from core.models import RC, VC, Book, User
from core.store import Store, StoreError

log = logging.getLogger(__name__)

TOP_N = 3


class Recommender:
    def __init__(self, store: Store) -> None:
        self.store = store

    def top3(self, user: User | None) -> list[Book]:
        """Up to three books for the home page; fewer only if the catalogue is small."""
        popular = self.store.popular_books()
        if user is None or user.role not in (RC, VC):
            return popular[:TOP_N]
        try:
            views, orders = self.store.load_history(user.user_id)
        except StoreError:
            log.exception("Could not read history for %s", user.user_id)
            return popular[:TOP_N]

        seen = {a.book_id for a in views} | {
            book_id for order in orders for book_id in order.book_ids
        }
        history = [b for b in popular if b.book_id in seen]
        categories = Counter(b.category for b in history)
        authors = Counter(b.author for b in history)

        # popular is already ordered by views + purchases, so ties keep that order
        scored = [
            (categories[b.category] + authors[b.author], b)
            for b in popular
            if b.book_id not in seen
        ]
        picks = [b for score, b in sorted(scored, key=lambda s: -s[0]) if score > 0]
        picks = picks[:TOP_N]
        for book in popular:  # fill: unseen popular books first, then any
            if len(picks) == TOP_N:
                break
            if book not in picks and book.book_id not in seen:
                picks.append(book)
        for book in popular:
            if len(picks) == TOP_N:
                break
            if book not in picks:
                picks.append(book)
        return picks
