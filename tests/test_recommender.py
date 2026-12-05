"""Home page top 3 (UC-02)."""

import pytest

from core import models as m
from core.recommender import Recommender
from core.store import Store, StoreError

BOOKS = [
    # book_id, title, author, category
    ("austen1", "Pride and Prejudice", "Jane Austen", "romance"),
    ("austen2", "Emma", "Jane Austen", "romance"),
    ("austen3", "Persuasion", "Jane Austen", "romance"),
    ("bronte", "Jane Eyre", "Charlotte Bronte", "romance"),
    ("doyle1", "A Study in Scarlet", "Arthur Conan Doyle", "mystery"),
    ("doyle2", "The Sign of the Four", "Arthur Conan Doyle", "mystery"),
    ("wells", "The Time Machine", "H. G. Wells", "science fiction"),
]


@pytest.fixture
def store(tmp_path):
    store = Store(tmp_path)
    store.create_user("su1", "Manager", role=m.SU)
    store.create_user("rc1", "Rita", balance=500)
    store.create_user("vc1", "Victor", role=m.VC, balance=500)
    for book_id, title, author, category in BOOKS:
        store.save_book(
            {
                "book_id": book_id,
                "title": title,
                "author": author,
                "category": category,
                "pub_date": "1900-01-01",
                "price": 10,
            }
        )
    return store


def views(store, user_id, *book_ids):
    for book_id in book_ids:
        store.record_view(user_id, book_id)


def ids(books):
    return [b.book_id for b in books]


def top3(store, user_id):
    user = store.get_user(user_id) if user_id else None
    return ids(Recommender(store).top3(user))


def test_visitor_and_manager_see_the_most_popular_books(store):
    views(store, None, "wells", "wells", "wells", "doyle1", "doyle1", "bronte")

    assert top3(store, None) == ["wells", "doyle1", "bronte"]
    assert top3(store, "su1") == ["wells", "doyle1", "bronte"]


def test_purchases_count_toward_popularity(store):
    views(store, None, "wells")
    store.commit(
        m.Order("rc1", ["austen2", "austen2"], 20, 0, 0, 20),
        store.get_user("rc1"),
        m.FinanceSummary(),
    )
    assert top3(store, None)[0] == "austen2"


def test_customer_gets_same_author_and_category_first(store):
    views(store, "rc1", "austen1")

    # Emma and Persuasion share author AND category (score 2); Jane Eyre only
    # the category (score 1). The viewed book itself is never recommended.
    assert top3(store, "rc1") == ["austen2", "austen3", "bronte"]


def test_purchases_count_as_history(store):
    store.commit(
        m.Order("vc1", ["doyle1"], 10, 1, 0, 9),
        store.get_user("vc1"),
        m.FinanceSummary(),
    )
    assert top3(store, "vc1")[0] == "doyle2"


def test_score_counts_history_books_not_view_events(store):
    # Ten views of one mystery book vs two different romance books viewed once.
    views(store, "rc1", *["doyle1"] * 10, "austen1", "bronte")
    picks = top3(store, "rc1")

    # austen2/austen3: romance x2 + Austen x1 = 3; doyle2: mystery x1 + Doyle x1 = 2
    assert picks == ["austen2", "austen3", "doyle2"]


def test_empty_slots_are_filled_with_popular_unseen_books(store):
    views(store, None, "wells", "wells")
    views(store, "rc1", "doyle1")

    # Only doyle2 matches; the rest come from popularity (ties by title: Emma),
    # skipping doyle1, which rc1 has already seen.
    assert top3(store, "rc1") == ["doyle2", "wells", "austen2"]


def test_new_customer_with_no_history_sees_popular_books(store):
    views(store, None, "bronte", "bronte")
    assert top3(store, "rc1")[0] == "bronte"
    assert len(top3(store, "rc1")) == 3


def test_customer_who_has_seen_everything_still_gets_three_books(store):
    views(store, "rc1", *[b[0] for b in BOOKS])
    assert len(top3(store, "rc1")) == 3


def test_small_catalogue_returns_what_exists(tmp_path):
    store = Store(tmp_path)
    store.create_user("rc1", "Rita")
    store.save_book(
        {
            "book_id": "only",
            "title": "Only Book",
            "author": "A",
            "category": "c",
            "pub_date": "1900-01-01",
            "price": 5,
        }
    )
    assert top3(store, "rc1") == ["only"]
    assert top3(Store(tmp_path / "empty"), None) == []


def test_unreadable_history_falls_back_to_popular_books(store, monkeypatch, caplog):
    views(store, None, "wells")

    def broken(user_id):
        raise StoreError("activity.json is unreadable")

    monkeypatch.setattr(store, "load_history", broken)
    assert top3(store, "rc1")[0] == "wells"
    assert "Could not read history" in caplog.text


def test_home_page_hook_matches_app(store):
    """app.py calls Recommender(store).top3(user) and expects Book objects."""
    books = Recommender(store).top3(store.get_user("rc1"))
    assert all(isinstance(b, m.Book) for b in books)
