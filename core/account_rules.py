
"""Business rules for the Smart Bookstore.

Business logic lives here. Store is the only module that reads or writes
the data files.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, replace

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

def check_promotion(customer: m.RegisteredCustomer) -> m.RegisteredCustomer:
    """Return the updated membership after a completed purchase."""
    if customer.status != m.ACTIVE or isinstance(customer, m.VIPCustomer):
        return customer
    if (
        customer.purchase_count > config.PROMOTION_PURCHASES
        or customer.amount_paid > config.PROMOTION_AMOUNT
    ):
        return m.VIPCustomer(**asdict(customer))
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


def reclassify_book(
    book_id: str, ratings: Iterable[m.Rating], lists: m.BookLists
) -> m.BookLists:
    """Return the order lists with this book's classification updated."""
    classification = classify_book(ratings)
    no_order = [entry for entry in lists.no_order if entry != book_id]
    to_order = [entry for entry in lists.to_order if entry != book_id]
    if classification == NO_ORDER:
        no_order.append(book_id)
    elif classification == TO_ORDER:
        to_order.append(book_id)
    return m.BookLists(no_order=no_order, to_order=to_order)


def update_lists(book: m.Book, store: Store | None = None) -> m.BookLists:
    """Save the book's current order-list classification."""
    store = store or Store()
    with store.locked():
        ratings = store.load_ratings(book)
        lists = reclassify_book(book.book_id, ratings, store.load("lists"))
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


def normalize_taboo_word(word: str) -> str:
    """Normalize an entry that moderation can match as a single word."""
    word = word.strip().casefold()
    if _word_tokens(word) != [word]:
        raise ValueError(f"Use one matchable taboo word per line. Invalid entry: {word!r}")
    return word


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

def assess_comment(
    comment: m.Comment, words: Iterable[str], author: m.User | None
) -> m.RegisteredCustomer | None:
    """Set the comment's moderation fields and return any updated customer."""
    taboo = _get_taboo_words(words)
    filtered_text, blocked = filter_text(comment.text, taboo)
    comment.taboo_hits = dict(
        Counter(
            word.casefold()
            for word in _word_tokens(comment.text)
            if word.casefold() in taboo
        )
    )
    comment.text = filtered_text
    comment.status = m.BLOCKED if blocked else m.SHOWN

    if not blocked or not isinstance(author, m.RegisteredCustomer):
        return None

    warnings = author.warnings + 1
    if warnings <= config.MAX_WARNINGS:
        return replace(author, warnings=warnings)
    if isinstance(author, m.VIPCustomer):
        return m.RegisteredCustomer(
            **(
                asdict(author)
                | {"warnings": 0, "purchase_count": 0, "amount_paid": 0.0}
            )
        )
    return replace(
        author, warnings=warnings, status=m.SUSPENDED, suspend_reason=m.WARNINGS
    )


def moderate(comment: m.Comment, store: Store | None = None) -> str:
    """Moderate a comment, saving visible text or applying an account warning."""
    store = store or Store()
    with store.locked():
        author = store.get_user(comment.user_id)
        customer = assess_comment(comment, store.load_taboo().words, author)
        if comment.status == m.SHOWN:
            store.save_comment(comment)
        elif customer is not None:
            store.save_user(customer)
    return comment.status
