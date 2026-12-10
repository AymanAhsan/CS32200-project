"""The only module that reads or writes the files under data/ (SRS SR-1.2).

Method names follow the design report, section 4.1. There is no database: records
are JSON, the taboo list is plain text and vectors are .npy files.

Every write goes to a temporary file that then replaces the target. A write that
spans several files is journalled, so a failure or crash part-way is rolled back.
The lock covers one process (the Streamlit app); do not run a script that writes
while the app is saving.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import tempfile
import threading
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import fields
from datetime import date, datetime
from pathlib import Path
from typing import Any, get_type_hints

import numpy as np

from core import config
from core import models as m

# name -> record class, for the files that hold a list of records
_TABLES: dict[str, type] = {
    "books": m.Book,
    "orders": m.Order,
    "ratings": m.Rating,
    "comments": m.Comment,
    "activity": m.Activity,
    "chats": m.ChatMessage,
    "documents": m.StoreDocument,
    "chunks": m.DocChunk,
    "images": m.BookImage,
    "samples": m.BiometricSample,
    "models": m.AIModel,
}
_SINGLETONS: dict[str, type] = {"lists": m.BookLists, "finance": m.FinanceSummary}

_MONEY = {
    "balance",
    "amount_paid",
    "subtotal",
    "discount",
    "fine",
    "price",
    "total_sales",
    "fines_collected",
    "unit_prices",
}
_DERIVED = {"books": {"cover_path", "figure_paths"}}

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}")
_RESERVED = {"con", "prn", "aux", "nul"} | {
    f"{p}{i}" for p in ("com", "lpt") for i in range(10)
}
_JOURNAL = ".journal.json"

_locks: dict[Path, threading.RLock] = {}
_locks_guard = threading.Lock()


class StoreError(Exception):
    """A read or write was refused; the message can be shown to the user."""


def valid_id(value: object) -> bool:
    """True if the value is safe to use as an id and as a folder name."""
    return (
        isinstance(value, str)
        and _ID.fullmatch(value) is not None
        and value.lower() not in _RESERVED
    )


# --- Conversion ---------------------------------------------------------------


def _encode(key: str, value: Any) -> Any:
    if key in _MONEY:
        if isinstance(value, list):
            return [round(float(v), 2) for v in value]
        return round(float(value), 2)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, set):
        return sorted(value)
    return value


def _to_record(obj: Any, skip: Iterable[str] = ()) -> dict:
    record = {
        f.name: _encode(f.name, getattr(obj, f.name))
        for f in fields(obj)
        if f.name not in skip
    }
    if isinstance(obj, m.User):
        record["role"] = obj.role
    return record


def _from_record(cls: type, record: Mapping) -> Any:
    hints = get_type_hints(cls)
    kwargs = {}
    for f in fields(cls):
        if f.name not in record:
            continue
        value = record[f.name]
        kind = str(hints[f.name])
        if value is not None and "datetime.datetime" in kind:
            value = datetime.fromisoformat(value)
        elif value is not None and "datetime.date" in kind:
            value = date.fromisoformat(value)
        kwargs[f.name] = value
    return cls(**kwargs)


def _user_from_record(record: Mapping) -> m.User:
    return _from_record(m.USER_CLASSES[record["role"]], record)


def _json_bytes(data: Any) -> bytes:
    return json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8")


# --- Low-level files ----------------------------------------------------------


def _write_temp(target: Path, data: bytes) -> Path:
    """Write data to a new temporary file next to the target."""
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
    temp = Path(name)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return temp


def _atomic_write(target: Path, data: bytes) -> None:
    temp = _write_temp(target, data)
    try:
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)


class Store:
    """File-backed storage rooted at one data directory."""

    def __init__(self, data_dir: Path | str | None = None) -> None:
        self.data_dir = Path(data_dir or config.DATA_DIR).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with _locks_guard:
            self._lock = _locks.setdefault(self.data_dir, threading.RLock())
        with self._lock:
            self._recover()

    @contextmanager
    def locked(self) -> Iterator[None]:
        """Keep a service's read, validation and write together in this process."""
        with self._lock:
            yield

    def path(self, relative: str) -> Path:
        """Absolute path of a file recorded relative to the data directory."""
        full = (self.data_dir / relative).resolve()
        if not full.is_relative_to(self.data_dir):
            raise StoreError("Path is outside the data directory")
        return full

    def copy_catalogue_assets(self, destination: Store) -> None:
        """Copy the catalogue and reference texts into a fresh store."""
        with self.locked():
            for name in ("books.json", "images.json"):
                source = self.path(name)
                if source.is_file():
                    shutil.copy2(source, destination.path(name))
            for name in ("covers", "figures", "texts", "rag"):
                source = self.path(name)
                if source.is_dir():
                    shutil.copytree(source, destination.path(name))

    # --- Transactions ---------------------------------------------------------

    def _transaction(self, writes: Mapping[Path, bytes]) -> None:
        """Replace several files so that all of them change or none does."""
        temps: dict[Path, Path] = {}
        backups: dict[Path, Path | None] = {}
        journal = self.data_dir / _JOURNAL
        try:
            for target, data in writes.items():
                temps[target] = _write_temp(target, data)
            for target in writes:
                backups[target] = (
                    _write_temp(target, target.read_bytes())
                    if target.exists()
                    else None
                )
            entries = [
                [self._relative(t), self._relative(b) if b else None]
                for t, b in backups.items()
            ]
            _atomic_write(journal, _json_bytes(entries))
            for target, temp in temps.items():
                os.replace(temp, target)
            journal.unlink()  # the commit point
        except OSError as error:
            self._recover()
            self._discard(backups.values())
            raise StoreError("Could not save; nothing changed") from error
        finally:
            self._discard(temps.values())
        self._discard(backups.values())

    def _recover(self) -> None:
        """Roll back a transaction that did not reach its commit point."""
        journal = self.data_dir / _JOURNAL
        if not journal.exists():
            return
        for target_name, backup_name in json.loads(journal.read_text("utf-8")):
            target = self.path(target_name)
            if backup_name is None:
                target.unlink(missing_ok=True)
                continue
            backup = self.path(backup_name)
            if backup.exists():  # absent means it was already restored
                os.replace(backup, target)
        journal.unlink()

    @staticmethod
    def _discard(paths: Iterable[Path | None]) -> None:
        for path in paths:
            if path is not None:
                path.unlink(missing_ok=True)

    def _relative(self, path: Path) -> str:
        return path.relative_to(self.data_dir).as_posix()

    # --- Reading --------------------------------------------------------------

    def _file(self, name: str) -> Path:
        return self.data_dir / f"{name}.json"

    def _read_json(self, name: str, default: Any) -> Any:
        """A missing file is empty; an unreadable one is an error, never empty."""
        with self._lock:
            path = self._file(name)
            if not path.exists():
                return default
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise StoreError(f"{path.name} is unreadable") from error
        if not isinstance(data, type(default)):
            raise StoreError(f"{path.name} has the wrong structure")
        return data

    def _records(self, name: str) -> list[dict]:
        return self._read_json(name, [])

    def load(self, name: str) -> Any:
        """Every record in name.json; one object for "finance" and "lists"."""
        try:
            if name in _SINGLETONS:
                return _from_record(_SINGLETONS[name], self._read_json(name, {}))
            if name == "users":
                return [_user_from_record(r) for r in self._records(name)]
            if name not in _TABLES:
                raise StoreError(f"Unknown data file: {name}")
            with self._lock:
                items = [_from_record(_TABLES[name], r) for r in self._records(name)]
                if name == "books":
                    self._attach_images(items)
            return items
        except (KeyError, TypeError, ValueError) as error:
            raise StoreError(f"{name}.json has a bad record") from error

    def _attach_images(self, books: list[m.Book]) -> None:
        by_id = {b.book_id: b for b in books}
        images = sorted(self.load("images"), key=lambda i: i.image_no)
        for image in images:
            book = by_id.get(image.book_id)
            if book is None:
                continue
            if image.kind == m.COVER:
                book.cover_path = image.file_path
            else:
                book.figure_paths.append(image.file_path)

    def _append(self, name: str, record: dict) -> None:
        with self._lock:
            records = self._records(name)
            records.append(record)
            _atomic_write(self._file(name), _json_bytes(records))

    def _upsert(self, name: str, obj: Any, keys: tuple[str, ...]) -> None:
        with self._lock:
            new = _to_record(obj)
            records = [
                r for r in self._records(name) if any(r.get(k) != new[k] for k in keys)
            ]
            records.append(new)
            _atomic_write(self._file(name), _json_bytes(records))

    # --- Users ----------------------------------------------------------------

    def get_user(self, user_id: str | None) -> m.User | None:
        return next((u for u in self.load("users") if u.user_id == user_id), None)

    def uid_unused(self, user_id: str) -> bool:
        """True if the id is acceptable and no user has it (ignoring case)."""
        if not valid_id(user_id):
            return False
        wanted = user_id.lower()
        return all(u.user_id.lower() != wanted for u in self.load("users"))

    def create_user(
        self,
        user_id: str,
        name: str,
        role: str = m.RC,
        balance: float = 0.0,
        warnings: int = 0,
        purchase_count: int = 0,
    ) -> m.User:
        """Add a new account with status active."""
        if role not in m.USER_CLASSES:
            raise StoreError(f"Unknown role: {role}")
        if not name.strip():
            raise StoreError("A name is required")
        with self._lock:
            if not self.uid_unused(user_id):
                raise StoreError("That user id is not valid or is already in use")
            cls = m.USER_CLASSES[role]
            if issubclass(cls, m.RegisteredCustomer):
                user = cls(user_id, name.strip(), balance, warnings, purchase_count)
            else:
                user = cls(user_id, name.strip())
            self._append("users", _to_record(user))
        return user

    def _users_with(self, user: m.User) -> list[dict]:
        if user.role not in m.USER_CLASSES:
            raise StoreError("A visitor cannot be saved")
        records = self._records("users")
        for index, record in enumerate(records):
            if record.get("user_id") == user.user_id:
                records[index] = _to_record(user)
                return records
        raise StoreError(f"No such user: {user.user_id}")

    def save_user(self, user: m.User) -> None:
        """Replace the stored record of an existing user (the role may change)."""
        with self._lock:
            _atomic_write(self._file("users"), _json_bytes(self._users_with(user)))

    def replace_users(self, users: Iterable[m.User]) -> None:
        """Overwrite users.json. Meant for the seed script."""
        with self._lock:
            records = [_to_record(u) for u in users]
            _atomic_write(self._file("users"), _json_bytes(records))

    # --- Face and voice samples -----------------------------------------------

    def copy_unknown_biometrics(self, destination: Store) -> None:
        """Copy the existing unrecognized class into a fresh demo store."""
        with self.locked():
            for folder in ("faces", "voices"):
                relative = f"{folder}/{config.UNKNOWN_LABEL}"
                source = self.path(relative)
                if source.is_dir():
                    shutil.copytree(source, destination.path(relative))

    def save_samples(
        self, user_id: str, samples: Mapping[str, Iterable[tuple[bytes, str]]]
    ) -> list[m.BiometricSample]:
        """Save photos and clips: {"face": [(data, "jpg")], "voice": [...]}."""
        if not valid_id(user_id):
            raise StoreError("That user id is not valid")
        folders = {
            m.FACE: ("faces", config.IMAGE_EXTENSIONS),
            m.VOICE: ("voices", config.AUDIO_EXTENSIONS),
        }
        with self._lock:
            records = self._records("samples")
            number = max(
                (r["sample_no"] for r in records if r["user_id"] == user_id),
                default=0,
            )
            writes: dict[Path, bytes] = {}
            saved = []
            for kind, items in samples.items():
                if kind not in folders:
                    raise StoreError(f"Unknown sample kind: {kind}")
                folder, allowed = folders[kind]
                for data, extension in items:
                    extension = self._extension(extension, allowed)
                    number += 1
                    relative = f"{folder}/{user_id}/{number:03d}.{extension}"
                    sample = m.BiometricSample(user_id, number, kind, relative)
                    writes[self.path(relative)] = data
                    records.append(_to_record(sample))
                    saved.append(sample)
            writes[self._file("samples")] = _json_bytes(records)
            self._transaction(writes)
        return saved

    def remove_samples(self, user_id: str) -> None:
        """Delete the user's face photos and voice clips and their records."""
        if not valid_id(user_id):
            raise StoreError("That user id is not valid")
        with self._lock:
            for folder in ("faces", "voices"):
                target = self.data_dir / folder / user_id
                if target.is_dir():
                    shutil.rmtree(target)
            records = [r for r in self._records("samples") if r["user_id"] != user_id]
            _atomic_write(self._file("samples"), _json_bytes(records))

    @staticmethod
    def _extension(extension: str, allowed: frozenset[str]) -> str:
        cleaned = extension.lower().lstrip(".")
        if cleaned not in allowed:
            raise StoreError(f"File type not allowed: {extension}")
        return cleaned

    # --- Books ----------------------------------------------------------------

    def get_book(self, book_id: str) -> m.Book | None:
        return next((b for b in self.load("books") if b.book_id == book_id), None)

    def book_exists(self, title: str, author: str) -> bool:
        key = (title.strip().casefold(), author.strip().casefold())
        return any(
            (b.title.casefold(), b.author.casefold()) == key for b in self.load("books")
        )

    def save_book(self, form: Mapping[str, Any]) -> m.Book:
        """Save a new book and its images.

        Keys: title, author, category, price; optional pub_date (date or ISO
        text), pub_date_estimated, description, book_id, cover ((data, ext))
        and figures (list of (data, ext)). Field checks for the admin form are
        AdminPage.validate's job.
        """
        book_id = form.get("book_id") or m.new_id("b")
        if not valid_id(book_id):
            raise StoreError("That book id is not valid")
        pub_date = form.get("pub_date") or None
        if isinstance(pub_date, str):
            pub_date = date.fromisoformat(pub_date)
        book = m.Book(
            book_id=book_id,
            title=form["title"].strip(),
            author=form["author"].strip(),
            category=form["category"].strip(),
            pub_date=pub_date,
            description=form.get("description", "").strip(),
            price=round(float(form["price"]), 2),
            pub_date_estimated=bool(form.get("pub_date_estimated", False)),
        )
        with self._lock:
            books = self._records("books")
            if any(r["book_id"].lower() == book_id.lower() for r in books):
                raise StoreError("That book id is already in use")
            images = self._records("images")
            writes: dict[Path, bytes] = {}
            uploads = []
            if form.get("cover"):
                uploads.append((m.COVER, form["cover"]))
            uploads += [(m.FIGURE, f) for f in form.get("figures", [])]
            for number, (kind, (data, extension)) in enumerate(uploads, start=1):
                extension = self._extension(extension, config.IMAGE_EXTENSIONS)
                if kind == m.COVER:
                    relative = f"covers/{book_id}.{extension}"
                    book.cover_path = relative
                else:
                    relative = f"figures/{book_id}/{number:03d}.{extension}"
                    book.figure_paths.append(relative)
                writes[self.path(relative)] = data
                image = m.BookImage(book_id, number, kind, relative)
                images.append(_to_record(image))
            books.append(_to_record(book, skip=_DERIVED["books"]))
            writes[self._file("books")] = _json_bytes(books)
            writes[self._file("images")] = _json_bytes(images)
            self._transaction(writes)
        return book

    def set_category(self, book_id: str, category: str) -> None:
        """Re-file one book; nothing else about it changes."""
        if not category.strip():
            raise StoreError("A category is required")
        with self._lock:
            records = self._records("books")
            record = next((r for r in records if r.get("book_id") == book_id), None)
            if record is None:
                raise StoreError("Book not found")
            record["category"] = category.strip()
            _atomic_write(self._file("books"), _json_bytes(records))

    def save_image(self, image: m.BookImage) -> None:
        """Add or update one image record, e.g. after it has been embedded."""
        self._require_book(image.book_id)
        self._upsert("images", image, ("book_id", "image_no"))

    def _require_book(self, book_id: str) -> None:
        if all(r["book_id"] != book_id for r in self._records("books")):
            raise StoreError("Book not found")

    def _require_user(self, user_id: str | None) -> None:
        """None means a visitor, which is always allowed."""
        if user_id is None:
            return
        if all(r["user_id"] != user_id for r in self._records("users")):
            raise StoreError(f"No such user: {user_id}")
        
    # --- Book text for Creative Read Aloud -------------------------------------

    def save_book_text(self, book_id: str, text: str) -> None:
        """Save a retrieved book's full text under data/texts/."""
        if not valid_id(book_id):
            raise StoreError("That book id is not valid")
        if not text or not text.strip():
            raise StoreError("Book text cannot be empty")

        with self._lock:
            self._require_book(book_id)
            relative = f"texts/{book_id}.txt"
            target = self.path(relative)
            _atomic_write(target, text.encode("utf-8"))

    def load_book_text(self, book_id: str) -> str | None:
        """Load a book's saved text, or return None if it has not been retrieved."""
        if not valid_id(book_id):
            raise StoreError("That book id is not valid")

        with self._lock:
            self._require_book(book_id)
            target = self.path(f"texts/{book_id}.txt")

            if not target.exists():
                return None

            try:
                return target.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as error:
                raise StoreError("The saved book text is unreadable") from error

    # --- Ratings, comments, lists, taboo words --------------------------------

    def is_purchaser(self, user_id: str | None, book: m.Book | str) -> bool:
        if user_id is None:
            return False
        book_id = book.book_id if isinstance(book, m.Book) else book
        return any(
            o.user_id == user_id and book_id in o.book_ids for o in self.load("orders")
        )

    def _rating_record(self, rating: m.Rating, weight: float) -> dict:
        if type(rating.stars) is not int or not 1 <= rating.stars <= 5:
            raise StoreError("Rating rejected")
        self._require_book(rating.book_id)
        self._require_user(rating.user_id)
        return _to_record(rating) | {"weight": weight}

    def save_rating(self, rating: m.Rating, weight: float) -> None:
        with self._lock:
            self._append("ratings", self._rating_record(rating, weight))

    def commit_review(
        self,
        rating: m.Rating,
        weight: float,
        lists: m.BookLists,
        comment: m.Comment | None,
        customer: m.RegisteredCustomer | None,
    ) -> None:
        """Save a rating and its list and moderation changes together."""
        with self._lock:
            record = self._rating_record(rating, weight)
            writes = {
                self._file("ratings"): _json_bytes([*self._records("ratings"), record]),
                self._file("lists"): _json_bytes(_to_record(lists)),
            }
            if comment is not None and comment.status == m.SHOWN:
                comments = [*self._records("comments"), _to_record(comment)]
                writes[self._file("comments")] = _json_bytes(comments)
            if customer is not None:
                writes[self._file("users")] = _json_bytes(self._users_with(customer))
            self._transaction(writes)

    def load_ratings(self, book: m.Book | str | None = None) -> list[m.Rating]:
        ratings = self.load("ratings")
        if book is None:
            return ratings
        book_id = book.book_id if isinstance(book, m.Book) else book
        return [r for r in ratings if r.book_id == book_id]

    def save_comment(self, comment: m.Comment) -> None:
        if comment.status not in (m.SHOWN, m.BLOCKED):
            raise StoreError(f"Unknown comment status: {comment.status}")
        with self._lock:
            self._require_book(comment.book_id)
            self._require_user(comment.user_id)
            self._append("comments", _to_record(comment))

    def load_comments(self, book_id: str) -> list[m.Comment]:
        """The visible comments on one book."""
        return [
            c
            for c in self.load("comments")
            if c.book_id == book_id and c.status == m.SHOWN
        ]

    def save_lists(self, lists: m.BookLists) -> None:
        with self._lock:
            _atomic_write(self._file("lists"), _json_bytes(_to_record(lists)))

    def load_taboo(self) -> m.TabooList:
        with self._lock:
            path = self.data_dir / "taboo.txt"
            if not path.exists():
                return m.TabooList()
            try:
                lines = path.read_text(encoding="utf-8-sig").splitlines()
            except (OSError, ValueError) as error:
                raise StoreError("taboo.txt is unreadable") from error
        return m.TabooList({w.strip().lower() for w in lines if w.strip()})

    def save_taboo(self, taboo: m.TabooList) -> None:
        words = sorted({w.strip().lower() for w in taboo.words if w.strip()})
        with self._lock:
            _atomic_write(
                self.data_dir / "taboo.txt",
                "".join(f"{w}\n" for w in words).encode("utf-8"),
            )

    # --- Activity and orders --------------------------------------------------

    def record_view(self, user_id: str | None, book_id: str) -> None:
        with self._lock:
            self._require_book(book_id)
            self._require_user(user_id)
            activity = m.Activity(user_id, book_id, m.VIEW)
            self._append("activity", _to_record(activity))

    def load_history(self, user_id: str) -> tuple[list[m.Activity], list[m.Order]]:
        """The books the user viewed and the orders the user placed."""
        views = [
            a
            for a in self.load("activity")
            if a.user_id == user_id and a.kind == m.VIEW
        ]
        orders = [o for o in self.load("orders") if o.user_id == user_id]
        return views, orders

    def popular_books(self) -> list[m.Book]:
        """All books, most viewed and bought first."""
        with self._lock:
            counts = Counter(
                a.book_id for a in self.load("activity") if a.kind == m.VIEW
            )
            for order in self.load("orders"):
                counts.update(order.book_ids)
            books = self.load("books")
        return sorted(books, key=lambda b: (-counts[b.book_id], b.title.casefold()))

    def commit(self, order: m.Order, user: m.User, summary: m.FinanceSummary) -> None:
        """Save a purchase: either every file changes or none does."""
        if order.user_id != user.user_id:
            raise StoreError("The order belongs to another user")
        if not order.book_ids:
            raise StoreError("Cart is empty")
        if order.unit_prices and len(order.unit_prices) != len(order.book_ids):
            raise StoreError("Each book in the order needs one price")
        with self._lock:
            for book_id in order.book_ids:
                self._require_book(book_id)
            users = self._users_with(user)
            orders = self._records("orders")
            if any(r["order_id"] == order.order_id for r in orders):
                raise StoreError("That order has already been saved")
            orders.append(_to_record(order))
            activity = self._records("activity")
            for book_id in dict.fromkeys(order.book_ids):
                bought = m.Activity(user.user_id, book_id, m.PURCHASE, order.time)
                activity.append(_to_record(bought))
            self._transaction(
                {
                    self._file("orders"): _json_bytes(orders),
                    self._file("users"): _json_bytes(users),
                    self._file("finance"): _json_bytes(_to_record(summary)),
                    self._file("activity"): _json_bytes(activity),
                }
            )

    # --- Chat, documents, models, vectors -------------------------------------

    def load_context(self, user: m.User | None) -> dict[str, Any]:
        """Only what the user's role may see in the chat (UC-05).

        The role is taken from the stored account, not from the object passed in.
        """
        with self._lock:
            stored = self.get_user(user.user_id) if user else None
            role = stored.role if stored else m.VS
            context: dict[str, Any] = {
                "role": role,
                "books": self.load("books"),
                "documents": [
                    d
                    for d in self.load("documents")
                    # an unknown min_role is treated as SU-only
                    if m.ROLE_RANK.get(d.min_role, m.ROLE_RANK[m.SU])
                    <= m.ROLE_RANK[role]
                ],
            }
            if role in (m.RC, m.VC):
                context["account"] = stored
                context["orders"] = self.load_history(stored.user_id)[1]
            elif role == m.SU:
                context["users"] = self.load("users")
                context["orders"] = self.load("orders")
                context["lists"] = self.load("lists")
                context["finance"] = self.load("finance")
        return context

    def save_chat(self, message: m.ChatMessage) -> None:
        with self._lock:
            self._require_user(message.user_id)
            self._append("chats", _to_record(message))

    def load_chats(self, user_id: str) -> list[m.ChatMessage]:
        return [c for c in self.load("chats") if c.user_id == user_id]

    def save_document(self, document: m.StoreDocument) -> None:
        if document.min_role not in m.ROLE_RANK:
            raise StoreError(f"Unknown role: {document.min_role}")
        self.path(document.file_path)
        self._upsert("documents", document, ("doc_id",))

    def save_chunks(self, doc_id: str, chunks: Iterable[m.DocChunk]) -> None:
        """Replace all the chunks of one document."""
        new = list(chunks)
        if any(c.doc_id != doc_id for c in new):
            raise StoreError("A chunk belongs to another document")
        with self._lock:
            if all(r["doc_id"] != doc_id for r in self._records("documents")):
                raise StoreError("No such document")
            records = [r for r in self._records("chunks") if r["doc_id"] != doc_id]
            records += [_to_record(c) for c in new]
            _atomic_write(self._file("chunks"), _json_bytes(records))

    def save_model(self, model: m.AIModel) -> None:
        self._upsert("models", model, ("model_id",))

    def save_vectors(self, name: str, vectors: np.ndarray, ids: list[str]) -> None:
        """Save index/<name>.npy and the ids of its rows."""
        if not valid_id(name):
            raise StoreError("That index name is not valid")
        if vectors.ndim != 2 or len(vectors) != len(ids):
            raise StoreError("Need one id for each vector row")
        buffer = io.BytesIO()
        np.save(buffer, vectors, allow_pickle=False)
        with self._lock:
            self._transaction(
                {
                    self.path(f"index/{name}.npy"): buffer.getvalue(),
                    self.path(f"index/{name}_ids.json"): _json_bytes(ids),
                }
            )

    def load_vectors(self, name: str) -> tuple[np.ndarray, list[str]] | None:
        """The vectors and row ids, or None if the index has not been built."""
        if not valid_id(name):
            raise StoreError("That index name is not valid")
        with self._lock:
            array_path = self.path(f"index/{name}.npy")
            ids_path = self.path(f"index/{name}_ids.json")
            if not array_path.exists() and not ids_path.exists():
                return None
            try:
                vectors = np.load(array_path, allow_pickle=False)
                ids = json.loads(ids_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise StoreError(f"The {name} index is unreadable") from error
        return vectors, ids
