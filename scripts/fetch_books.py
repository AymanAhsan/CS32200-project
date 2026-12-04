"""Fill the catalogue with free books from Project Gutenberg.

Run:  python scripts/fetch_books.py [--count 100]
      python scripts/fetch_books.py --recategorize   (fix saved books only)

Book details come from Gutenberg's official catalogue feed; covers come from
gutenberg.org, one at a time with a pause between them. The feed has no
publication dates, so pub_date is ESTIMATED as the first author's birth year +
40 (never after their death) and flagged with pub_date_estimated. Prices are
invented store prices.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import re
import sys
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.store import Store

CATALOG_URL = "https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv.gz"
COVER_URL = "https://www.gutenberg.org/cache/epub/{id}/pg{id}.cover.medium.jpg"
HEADERS = {"User-Agent": "bookstore-catalogue-script/1.0"}
MAX_COVER_BYTES = 2_000_000
PAUSE_SECONDS = 1.0  # between cover downloads

COLUMNS = {"Text#", "Type", "Title", "Language", "Authors", "Subjects", "Bookshelves"}

# Well-known books, by Gutenberg ID. Titles and authors come from the feed.
BOOK_IDS = (
    1342, 84, 11, 1661, 2701, 98, 174, 345, 1400, 76, 74, 64317, 5200, 2542,
    1232, 4300, 1080, 844, 1952, 158, 161, 105, 121, 141, 768, 1260, 730, 766,
    1023, 580, 967, 46, 219, 526, 43, 120, 421, 35, 36, 5230, 159, 164, 103,
    1268, 1257, 1184, 135, 2413, 2600, 1399, 2554, 28054, 600, 2638, 1497,
    1998, 4363, 2680, 1656, 996, 829, 8800, 1727, 6130, 16328, 1524, 1533,
    1041, 1514, 100, 55, 16, 113, 45, 236, 289, 271, 215, 910, 205, 408, 23,
    1228, 2009, 944, 3300, 34901, 7370, 5827, 4280, 5740, 201, 97, 25344, 209,
    432, 583, 155, 1695, 863, 2852, 244, 2097, 3070, 1934, 19033, 12, 514,
    37106, 1322, 12242, 932, 5001, 4217, 2814, 8492, 33, 2148, 521, 1251,
)  # fmt: skip

# Checked in order: the first category with a matching keyword wins.
CATEGORIES = [
    ("children", ("children's", "juvenile", "fairy tales")),
    ("science fiction", ("science fiction",)),
    ("mystery", ("detective", "mystery", "crime")),
    ("poetry", ("poetry", "poems")),
    ("drama", ("drama", "plays", "tragedies")),
    ("philosophy", ("philosophy", "ethics", "political science")),
    ("science", ("science", "mathematics", "physics", "biology", "evolution")),
    ("history", ("history", "biography")),
]
DEFAULT_CATEGORY = "literature"

# A heading such as "France -- History -- Fiction" says what a story is about,
# so it must not file a novel under any of these.
TOPIC_CATEGORIES = {"philosophy", "science", "history"}
WORK_FORMS = re.compile(r"-- (juvenile )?(fiction|drama|poetry)$")
# This shelf mixes two genres and would otherwise count as "science".
IGNORED_SHELVES = {"category: science-fiction & fantasy"}

# Books whose feed headings point the wrong way, by Gutenberg ID.
CATEGORY_OVERRIDES = {
    74: "children",  # Tom Sawyer: nothing in the feed says so
    76: "children",  # Huckleberry Finn: likewise
    205: "philosophy",  # Walden: headed as biography and natural history
    209: "literature",  # The Turn of the Screw: shelved with crime and mystery
}


def category_for(entry: dict) -> str:
    if entry.get("id") in CATEGORY_OVERRIDES:
        return CATEGORY_OVERRIDES[entry["id"]]
    # Subjects describe the book itself; bookshelves are broader, so go second.
    for key in ("subjects", "bookshelves"):
        headings = [h.lower() for h in entry.get(key, [])]
        headings = [h for h in headings if h not in IGNORED_SHELVES]
        for category, words in CATEGORIES:
            if key == "bookshelves" and category == "children":
                words = ("children", *words)
            for heading in headings:
                if category in TOPIC_CATEGORIES and WORK_FORMS.search(heading):
                    continue
                if any(re.search(rf"\b{word}\b", heading) for word in words):
                    return category
    return DEFAULT_CATEGORY


def author_for(entry: dict) -> str:
    authors = entry.get("authors") or []
    if not authors:
        return "Unknown"
    last, comma, first = authors[0]["name"].partition(",")
    return f"{first.strip()} {last.strip()}" if comma else last.strip()


def estimated_date(entry: dict) -> date | None:
    authors = entry.get("authors") or []
    birth = authors[0].get("birth_year") if authors else None
    if birth is None:
        return None
    year = birth + 40
    death = authors[0].get("death_year")
    if death is not None:
        year = min(year, death)
    year = min(year, date.today().year)
    return date(year, 1, 1) if year >= 1 else None


def price_for(gutenberg_id: int) -> float:
    """A repeatable price from $5.99 to $24.99."""
    return round(5.99 + (gutenberg_id * 7) % 20, 2)


def form_for(entry: dict) -> dict:
    pub_date = estimated_date(entry)
    return {
        "book_id": f"gb{int(entry['id'])}",
        "title": " ".join(entry["title"].split()),
        "author": author_for(entry),
        "category": category_for(entry),
        "pub_date": pub_date,
        "pub_date_estimated": pub_date is not None,
        "description": "; ".join(entry.get("subjects") or []),
        "price": price_for(int(entry["id"])),
    }


def parse_author(text: str) -> dict:
    """Turn "Austen, Jane, 1775-1817" into a name and years."""
    text = re.sub(r"\s*\[[^\]]*\]", "", text).strip()
    years = re.search(r",\s*(\d{1,4})\??\s*-\s*(?:(\d{1,4})\??)?\s*$", text)
    birth = death = None
    if years:
        birth = int(years[1])
        death = int(years[2]) if years[2] else None
    name = re.sub(r",[^,]*\d[^,]*$", "", text)  # drop any trailing dates
    name = re.sub(r"\s*\([^)]*\)", "", name).strip()
    return {"name": name, "birth_year": birth, "death_year": death}


def entry_for(row: dict) -> dict:
    def split(column: str) -> list[str]:
        return [v.strip() for v in (row.get(column) or "").split(";") if v.strip()]

    people = split("Authors")
    writers = [p for p in people if "[" not in p] or people
    return {
        "id": int(row["Text#"]),
        "title": row["Title"],
        "authors": [parse_author(p) for p in writers],
        "subjects": split("Subjects"),
        "bookshelves": split("Bookshelves"),
    }


def read_catalog(data: bytes) -> dict[int, dict]:
    """The English texts in the feed, by Gutenberg ID."""
    if data.startswith(b"\x1f\x8b"):
        data = gzip.decompress(data)
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    missing = COLUMNS - set(rows.fieldnames or [])
    if missing:
        raise ValueError(f"The catalogue feed lacks columns: {sorted(missing)}")
    return {
        int(row["Text#"]): entry_for(row)
        for row in rows
        if row["Type"] == "Text" and row["Language"] == "en"
    }


def get(url: str) -> requests.Response:
    """GET with retries for passing network errors. A refusal is not retried."""
    for attempt in range(3):
        try:
            response = requests.get(url, headers=HEADERS, timeout=90)
            response.raise_for_status()
            return response
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))
    raise AssertionError("unreachable")


def download_cover(url: str, fetch: Callable = get) -> tuple[bytes, str] | None:
    """The cover as (data, extension), or None if the book has no usable one.

    Only "not found" counts as no cover. Other failures are raised, so that a
    book is never saved without its cover just because the site was down.
    """
    parts = urlparse(url)
    host = parts.hostname or ""
    if parts.scheme != "https" or not (
        host == "gutenberg.org" or host.endswith(".gutenberg.org")
    ):
        return None
    try:
        data = fetch(url).content
    except requests.HTTPError as error:
        if error.response is not None and error.response.status_code == 404:
            return None
        raise
    if len(data) > MAX_COVER_BYTES:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return data, "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data, "png"
    return None


def fetch_books(
    store: Store, count: int = 100, fetch: Callable = get, pause: float = 0
) -> int:
    """Add listed books until the catalogue gained `count`; returns the gain."""
    catalog = read_catalog(fetch(CATALOG_URL).content)
    known = {b.book_id for b in store.load("books")}
    absent = sum(1 for number in BOOK_IDS if number not in catalog)
    if absent:
        print(f"{absent} listed IDs are not English texts in the feed; skipped.")
    added = 0
    for number in BOOK_IDS:
        if added >= count:
            break
        entry = catalog.get(number)
        if entry is None or f"gb{number}" in known:
            continue
        form = form_for(entry)
        if store.book_exists(form["title"], form["author"]):
            continue
        time.sleep(pause)
        form["cover"] = download_cover(COVER_URL.format(id=number), fetch)
        store.save_book(form)
        added += 1
        print(f"[{added}/{count}] {form['title']} - {form['author']}", flush=True)
    return added


def recategorize(store: Store, fetch: Callable = get) -> list[tuple[str, str, str]]:
    """Re-file saved Gutenberg books; returns (title, old, new) for each change."""
    catalog = read_catalog(fetch(CATALOG_URL).content)
    entries = {f"gb{number}": entry for number, entry in catalog.items()}
    changes = []
    for book in store.load("books"):
        entry = entries.get(book.book_id)
        if entry is None:
            continue
        category = category_for(entry)
        if category != book.category:
            store.set_category(book.book_id, category)
            changes.append((book.title, book.category, category))
    return changes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument(
        "--recategorize",
        action="store_true",
        help="re-file saved books from the feed; adds nothing",
    )
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # titles are not always cp1252
    store = Store()
    try:
        if args.recategorize:
            changes = recategorize(store)
            for title, old, new in changes:
                print(f"{title}: {old} -> {new}")
            print(f"Changed {len(changes)} categories.")
            return
        added = fetch_books(store, args.count, pause=PAUSE_SECONDS)
    except (requests.RequestException, ValueError) as error:
        sys.exit(f"Stopped: {error}. Saved books are kept; run again later.")
    books = store.load("books")
    covers = sum(1 for b in books if b.cover_path)
    print(f"Added {added}. Catalogue: {len(books)} books, {covers} with covers.")


if __name__ == "__main__":
    main()
