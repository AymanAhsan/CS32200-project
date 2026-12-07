"""Tests for catalogue browsing and book search."""

from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from core.catalog import Catalog
from core.search.keyword import KeywordSearch
from core.search.picture import PictureSearch
from core.store import Store


@pytest.fixture
def store(tmp_path):
    """Create an isolated test catalogue."""
    store = Store(tmp_path)

    store.save_book(
        {
            "book_id": "b1",
            "title": "Emma",
            "author": "Jane Austen",
            "category": "Literature",
            "price": 9.99,
            "pub_date": "1815-12-23",
            "description": "A classic romance novel",
        }
    )

    store.save_book(
        {
            "book_id": "b2",
            "title": "Hamlet",
            "author": "William Shakespeare",
            "category": "Drama",
            "price": 12.99,
            "pub_date": "1603-01-01",
            "description": "A tragedy about revenge",
        }
    )

    store.save_book(
        {
            "book_id": "b3",
            "title": "Python Programming",
            "author": "John Smith",
            "category": "Technology",
            "price": 24.99,
            "pub_date": "2025-01-01",
            "description": "Learn coding and software development",
        }
    )

    return store


def test_browse_all_books(store):
    assert len(Catalog(store).browse()) == 3


def test_filter_by_category(store):
    results = Catalog(store).browse(category="Drama")
    assert len(results) == 1
    assert results[0].title == "Hamlet"


def test_filter_by_author(store):
    results = Catalog(store).browse(author="Jane Austen")
    assert len(results) == 1
    assert results[0].title == "Emma"


def test_filter_by_year(store):
    results = Catalog(store).browse(year=2025)
    assert len(results) == 1
    assert results[0].title == "Python Programming"


def test_combined_catalogue_filters(store):
    results = Catalog(store).browse(
        category="Literature",
        author="Jane Austen",
        year=1815,
    )
    assert len(results) == 1
    assert results[0].book_id == "b1"


def test_missing_book(store):
    assert Catalog(store).get_book("missing") is None


def test_keyword_title(store):
    results = KeywordSearch(store).search("Hamlet")
    assert results
    assert results[0][0].book_id == "b2"


def test_keyword_author(store):
    results = KeywordSearch(store).search("Shakespeare")
    assert results
    assert results[0][0].book_id == "b2"


def test_keyword_description(store):
    results = KeywordSearch(store).search("coding")
    assert results
    assert results[0][0].book_id == "b3"


def test_keyword_no_results(store):
    assert KeywordSearch(store).search("zzzzunknown") == []


def test_empty_keyword(store):
    assert KeywordSearch(store).search("") == []


def test_new_book_is_searchable(store):
    store.save_book(
        {
            "book_id": "b4",
            "title": "Astronomy",
            "author": "Test Author",
            "category": "Science",
            "price": 15.99,
            "description": "Exploring space",
        }
    )

    results = KeywordSearch(store).search("Astronomy")
    assert results
    assert results[0][0].book_id == "b4"


def test_duplicate_book_detection(store):
    assert store.book_exists("Emma", "Jane Austen")


def test_picture_index_updates(store, monkeypatch):
    """Test automatic indexing without downloading a model."""

    def fake_encode(image):
        vector = np.zeros(512, dtype=np.float32)
        vector[0] = 1.0
        return vector

    monkeypatch.setattr(
        "core.search.picture.encode_image",
        fake_encode,
    )

    search = PictureSearch(store)

    assert search.index_needs_update()
    assert search.build_index() == 0
    assert not search.index_needs_update()

    image = Image.new("RGB", (64, 64), "blue")
    buffer = BytesIO()
    image.save(buffer, format="PNG")

    store.save_book(
        {
            "book_id": "b4",
            "title": "Ocean Science",
            "author": "Test Author",
            "category": "Science",
            "price": 19.99,
            "cover": (buffer.getvalue(), "png"),
        }
    )

    assert search.index_needs_update()

    results = search.search(image)

    assert results
    assert results[0][0].book_id == "b4"
    assert not search.index_needs_update()
