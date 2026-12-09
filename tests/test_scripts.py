import csv
import gzip
import io
from datetime import date

import pytest
import requests

from core import models as m
from core.store import Store
from scripts import fetch_books, seed_demo, seed_users

JPEG = b"\xff\xd8\xff fake"
AUSTEN = "Austen, Jane, 1775-1817"
COLUMNS = [
    "Text#",
    "Type",
    "Issued",
    "Title",
    "Language",
    "Authors",
    "Subjects",
    "LoCC",
    "Bookshelves",
]


def catalog(*rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for number, kind in rows:
        authors = f"Brock, C. E., 1870-1938 [Illustrator]; {AUSTEN}"
        writer.writerow(
            [number, kind, "1998-01-01", f"Book\n{number}", "en", authors]
            + ["Love stories", "PR", ""]
        )
    return gzip.compress(out.getvalue().encode("utf-8"))


class Response:
    def __init__(self, content):
        self.content = content


def fake_fetch(url):
    if url == fetch_books.CATALOG_URL:
        first, second, third = fetch_books.BOOK_IDS[:3]
        return Response(catalog((first, "Text"), (second, "Sound"), (third, "Text")))
    return Response(JPEG)


def test_fetch_adds_each_listed_book_once(tmp_path):
    store = Store(tmp_path)
    first, _, third = fetch_books.BOOK_IDS[:3]
    assert fetch_books.fetch_books(store, 1, fake_fetch) == 1
    assert fetch_books.fetch_books(store, 5, fake_fetch) == 1  # only the third
    books = store.load("books")
    assert [b.book_id for b in books] == [f"gb{first}", f"gb{third}"]
    assert (books[0].title, books[0].author) == (f"Book {first}", "Jane Austen")
    assert books[0].pub_date == date(1815, 1, 1) and books[0].pub_date_estimated
    assert store.path(books[0].cover_path).read_bytes() == JPEG


def failing_covers(status):
    def fetch(url):
        if url == fetch_books.CATALOG_URL:
            return fake_fetch(url)
        response = requests.Response()
        response.status_code = status
        raise requests.HTTPError(str(status), response=response)

    return fetch


def test_a_missing_cover_still_adds_the_book(tmp_path):
    store = Store(tmp_path)
    assert fetch_books.fetch_books(store, 1, failing_covers(404)) == 1
    assert store.load("books")[0].cover_path is None


@pytest.mark.parametrize("status", [429, 503])
def test_an_outage_saves_no_coverless_book(tmp_path, status):
    store = Store(tmp_path)
    with pytest.raises(requests.HTTPError):
        fetch_books.fetch_books(store, 1, failing_covers(status))
    assert store.load("books") == []


def test_an_unexpected_feed_is_refused():
    with pytest.raises(ValueError, match="lacks columns"):
        fetch_books.read_catalog(b"id,name")


def test_book_ids_are_unique():
    assert len(set(fetch_books.BOOK_IDS)) == len(fetch_books.BOOK_IDS) >= 110


@pytest.mark.parametrize(
    "text, expected",
    [
        (AUSTEN, ("Austen, Jane", 1775, 1817)),
        ("Wells, H. G. (Herbert George), 1866-1946", ("Wells, H. G.", 1866, 1946)),
        ("Homer, 751? BCE-651? BCE", ("Homer", None, None)),
        ("Anonymous", ("Anonymous", None, None)),
    ],
)
def test_parse_author(text, expected):
    author = fetch_books.parse_author(text)
    assert (author["name"], author["birth_year"], author["death_year"]) == expected


@pytest.mark.parametrize(
    "authors, expected",
    [
        ([], None),
        ([{"name": "X", "birth_year": None}], None),
        ([{"name": "K", "birth_year": 1795, "death_year": 1821}], date(1821, 1, 1)),
    ],
)
def test_estimated_date(authors, expected):
    assert fetch_books.estimated_date({"authors": authors}) == expected


@pytest.mark.parametrize(
    "subjects, expected",
    [
        (["Science fiction"], "science fiction"),
        (["Detective and mystery stories"], "mystery"),
        (["Evolution (Biology)"], "science"),
        (["Conscience -- Fiction"], "literature"),
        (["Children of the rich -- Fiction"], "literature"),
        (["Children -- Fiction"], "literature"),
        (["Orphans -- Juvenile fiction"], "children"),
        (["Children's stories"], "children"),
        (["Scotland -- History -- 18th century -- Fiction"], "literature"),
        (["Appearance (Philosophy) -- Fiction"], "literature"),
        (["France -- History -- 19th century"], "history"),
        (["Political science -- Early works to 1800"], "philosophy"),
        (["Marriage -- Drama"], "drama"),
    ],
)
def test_category(subjects, expected):
    assert fetch_books.category_for({"subjects": subjects}) == expected


@pytest.mark.parametrize(
    "shelves, expected",
    [
        (["Children's Literature"], "children"),
        (["Category: Children & Young Adult Reading"], "children"),
        (["Category: Science-Fiction & Fantasy"], "literature"),
        (["Science Fiction"], "science fiction"),
        (["Category: Science - Biology"], "science"),
    ],
)
def test_category_from_bookshelves(shelves, expected):
    assert fetch_books.category_for({"bookshelves": shelves}) == expected


def test_category_override_wins():
    entry = {"id": 76, "subjects": ["Humorous stories"]}
    assert fetch_books.category_for(entry) == "children"


def test_recategorize_changes_only_wrong_categories(tmp_path):
    store = Store(tmp_path)
    fetch_books.fetch_books(store, 2, fake_fetch)
    first, second = store.load("books")
    store.set_category(first.book_id, "history")
    changes = fetch_books.recategorize(store, fake_fetch)
    assert changes == [(first.title, "history", "literature")]
    assert store.load("books") == [first, second]
    assert fetch_books.recategorize(store, fake_fetch) == []


@pytest.mark.parametrize(
    "url",
    [
        "http://www.gutenberg.org/a.jpg",
        "https://evil.example/a.jpg",
        "https://notgutenberg.org/a.jpg",
    ],
)
def test_covers_only_come_from_gutenberg(url):
    assert fetch_books.download_cover(url, fake_fetch) is None


def test_non_images_are_rejected():
    url = "https://www.gutenberg.org/a.jpg"
    assert fetch_books.download_cover(url, lambda _: Response(b"<html>")) is None


def test_seed_is_safe_to_repeat(tmp_path):
    store = Store(tmp_path)
    assert seed_users.seed(store)
    assert sorted(u.role for u in store.load("users")) == [m.RC, m.RC, m.SU, m.VC]
    user = store.get_user("rc1")
    user.balance = 1
    store.save_user(user)
    assert not seed_users.seed(store)
    assert store.get_user("rc1").balance == 1
    assert seed_users.seed(store, force=True)
    assert store.get_user("rc1").balance == 100
    assert store.load_taboo().words


def test_seed_demo_creates_independent_presentation_data(tmp_path):
    source = Store(tmp_path / "source")
    for book_id in ("gb1342", "gb98", "gb84"):
        source.save_book(
            {
                "book_id": book_id,
                "title": book_id,
                "author": "Demo author",
                "category": "literature",
                "price": 5,
                "cover": (JPEG, "jpg"),
            }
        )
    source.replace_users([m.RegisteredCustomer("existing", "Existing")])
    source.save_rating(m.Rating(None, "gb84", 4), weight=1.0)

    directory = tmp_path / "demo"
    seed_demo.seed_demo(source, directory)
    demo = Store(directory / "data")

    assert [user.user_id for user in demo.load("users")] == ["su1", "rc1", "rc2", "vc1"]
    assert demo.get_user("rc1").balance == 100
    assert demo.get_user("rc2").balance == 20
    assert demo.get_user("vc1").warnings == 0
    assert demo.get_user(seed_demo.REGISTRATION_ID) is None
    assert [rating.stars for rating in demo.load_ratings("gb1342")] == [5, 5, 5]
    assert [rating.stars for rating in demo.load_ratings("gb98")] == [1, 1, 1]
    assert demo.load_ratings("gb84") == []
    assert demo.path(demo.get_book("gb84").cover_path).read_bytes() == JPEG
    assert demo.load("orders") == []
    assert source.get_user("existing") is not None
    assert len(source.load_ratings("gb84")) == 1
    with pytest.raises(FileExistsError, match="already exists"):
        seed_demo.seed_demo(source, directory)
