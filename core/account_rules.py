
"""Business rules for the Smart Bookstore.

Business logic lives here. Store is the only module that reads or writes
the data files.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace

from core import config
from core import models as m
from core.store import Store

NO_ORDER = "no_order"
TO_ORDER = "to_order"


# ---------------------------------------------------------------------------
# Purchase rules
# ---------------------------------------------------------------------------

def compute_cost(subtotal: float, customer: m.RegisteredCustomer):
    """Return the merchandise discount and insufficient-balance fine."""

    if isinstance(customer, m.VIPCustomer):
        cost = customer.apply_discount(subtotal)
    else:
        cost = subtotal

    return (
        round(subtotal - cost, 2),
        config.FINE if cost > customer.balance else 0.0,
    )

def check_promotion(customer: m.RegisteredCustomer):
    """Promote an active RC to VC after more than 3 purchases or more than $200 paid.

    The customer object is updated in place and returned.
    """

    if customer.status != m.ACTIVE:
        return customer

    if isinstance(customer, m.VIPCustomer):
        return customer

    if not isinstance(customer, m.RegisteredCustomer):
        return customer

    eligible = (
        customer.purchase_count > config.PROMOTION_PURCHASES
        or customer.amount_paid > config.PROMOTION_AMOUNT
    )

    if eligible:
        customer.__class__ = m.VIPCustomer

    return customer

def reopen_account(customer: m.RegisteredCustomer):
    """Return a fresh active record if its suspension can be lifted."""

    if not customer.is_suspended():
        raise ValueError("This account is already active.")

    if customer.suspend_reason == m.BALANCE:
        if customer.balance <= 0:
            raise ValueError("The balance must be above $0 before reopening.")

        return replace(customer, status=m.ACTIVE, suspend_reason=None)

    if customer.suspend_reason == m.WARNINGS:
        return replace(
            customer,
            status=m.ACTIVE,
            suspend_reason=None,
            warnings=0,
        )

    raise ValueError("This account has an unknown suspension reason.")

# ---------------------------------------------------------------------------
# Rating and book-order rules
# ---------------------------------------------------------------------------

def classify_book(ratings: Iterable[m.Rating]) -> str | None:
    """Classify a book using its weighted average rating.

    A purchaser's rating counts PURCHASER_WEIGHT times.
    More than LIST_MIN_RATINGS ratings are required.
    """

    ratings = list(ratings)

    if len(ratings) <= config.LIST_MIN_RATINGS:
        return None

    weighted_total = 0.0
    total_weight = 0.0

    for rating in ratings:
        weight = (
            config.PURCHASER_WEIGHT
            if rating.is_purchaser
            else 1.0
        )

        weighted_total += rating.stars * weight
        total_weight += weight

    if total_weight == 0:
        return None

    average = weighted_total / total_weight

    if average < config.NO_ORDER_BELOW:
        return NO_ORDER

    if average > config.TO_ORDER_ABOVE:
        return TO_ORDER

    return None


def update_lists(book: m.Book, store: Store | None = None) -> m.BookLists:
    """Remove a book from both lists and put it on its correct list."""

    store = store or Store()

    with store.locked():
        ratings = store.load_ratings(book)
        classification = classify_book(ratings)
        lists = store.load("lists")

        lists.no_order = [
            book_id for book_id in lists.no_order
            if book_id != book.book_id
        ]

        lists.to_order = [
            book_id for book_id in lists.to_order
            if book_id != book.book_id
        ]

        if classification == NO_ORDER:
            lists.no_order.append(book.book_id)

        elif classification == TO_ORDER:
            lists.to_order.append(book.book_id)

        store.save_lists(lists)

    return lists


# ---------------------------------------------------------------------------
# Taboo word rules
# ---------------------------------------------------------------------------

def _get_taboo_words(
    words: Iterable[str] | None = None,
    store: Store | None = None,
) -> set[str]:
    """Get a normalized set of taboo words."""

    if words is None:
        store = store or Store()
        words = store.load_taboo().words

    return {
        word.strip().casefold()
        for word in words
        if word.strip()
    }


def _word_tokens(text: str) -> list[str]:
    """Extract words while ignoring punctuation and capitalization."""

    return re.findall(r"\b[\w']+\b", text, flags=re.UNICODE)


def count_in(
    text: str,
    words: Iterable[str] | None = None,
    store: Store | None = None,
) -> int:
    """Count taboo word occurrences, ignoring upper/lower case."""

    taboo = _get_taboo_words(words, store)

    return sum(
        1 for word in _word_tokens(text)
        if word.casefold() in taboo
    )


def filter_text(
    text: str,
    words: Iterable[str] | None = None,
    store: Store | None = None,
) -> tuple[str, bool]:
    """Replace taboo words with asterisks or block the text.

    More than MAX_TABOO_WORDS occurrences blocks the comment.
    Exactly MAX_TABOO_WORDS occurrences are masked instead.
    """

    taboo = _get_taboo_words(words, store)

    if count_in(text, taboo) > config.MAX_TABOO_WORDS:
        return text, True

    def replace(match: re.Match) -> str:
        word = match.group(0)

        if word.casefold() in taboo:
            return "*" * len(word)

        return word

    filtered = re.sub(
        r"\b[\w']+\b",
        replace,
        text,
        flags=re.UNICODE,
    )

    return filtered, False


# ---------------------------------------------------------------------------
# Comment moderation and warnings
# ---------------------------------------------------------------------------

def moderate(
    comment: m.Comment,
    store: Store | None = None,
) -> str:
    """Moderate a comment and apply warnings to its author.

    - Allowed comments are masked and saved.
    - Blocked visitor comments are discarded.
    - Blocked registered customer comments give one warning.
    - More than MAX_WARNINGS warnings suspends an RC.
    - More than MAX_WARNINGS warnings demotes a VC to RC.
    """

    store = store or Store()

    with store.locked():
        taboo = store.load_taboo().words
        hits = Counter(
            word.casefold()
            for word in _word_tokens(comment.text)
            if word.casefold() in taboo
        )

        filtered_text, blocked = filter_text(comment.text, taboo)

        comment.taboo_hits = dict(hits)

        if not blocked:
            comment.text = filtered_text
            comment.status = m.SHOWN
            store.save_comment(comment)
            return m.SHOWN

        comment.status = m.BLOCKED

        # Visitors have no account to receive a warning.
        if comment.user_id is None:
            return m.BLOCKED

        author = store.get_user(comment.user_id)

        if author is None:
            return m.BLOCKED

        if not isinstance(author, m.RegisteredCustomer):
            return m.BLOCKED

        author.warnings += 1

        if author.warnings > config.MAX_WARNINGS:

            if isinstance(author, m.VIPCustomer):
                author.__class__ = m.RegisteredCustomer
                author.warnings = 0
                author.purchase_count = 0
                author.amount_paid = 0.0

            else:
                author.status = m.SUSPENDED
                author.suspend_reason = m.WARNINGS

        store.save_user(author)

        return m.BLOCKED
