import json
import os
from datetime import date

import numpy as np
import pytest

from core import models as m
from core import store as store_module
from core.store import Store, StoreError


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


@pytest.fixture
def shop(store):
    """A store with one account of each role and one book."""
    store.create_user("su1", "Boss", role=m.SU)
    store.create_user("rc1", "Ann", balance=100)
    store.create_user("vc1", "Vic", role=m.VC, balance=50)
    store.save_book(book_form(book_id="b1"))
    return store


def book_form(**changes):
    form = {
        "title": "Emma",
        "author": "Jane Austen",
        "category": "literature",
        "price": 9.99,
        "pub_date": "1815-12-23",
        "description": "A novel",
    }
    return form | changes


def purchase(store, user_id="rc1", **changes):
    user = store.get_user(user_id)
    order = m.Order(user_id, ["b1"], 9.99, 0, 0, 9.99, unit_prices=[9.99], **changes)
    user.balance -= order.amount_paid
    user.purchase_count += 1
    summary = store.load("finance")
    summary.add_sale(order)
    return order, user, summary


def snapshot(path):
    return {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}


# --- Round trips --------------------------------------------------------------


def test_missing_files_are_empty(store):
    for name in ("users", "books", "orders", "ratings", "comments", "activity"):
        assert store.load(name) == []
    assert store.load("finance") == m.FinanceSummary()
    assert store.load("lists") == m.BookLists()
    assert store.load_taboo().words == set()
    assert store.load_vectors("rag") is None


def test_users_keep_their_class_and_fields(shop):
    assert type(shop.get_user("su1")) is m.SuperUser
    assert type(shop.get_user("vc1")) is m.VIPCustomer
    ann = shop.get_user("rc1")
    assert type(ann) is m.RegisteredCustomer
    assert (ann.balance, ann.warnings, ann.status) == (100, 0, m.ACTIVE)
    assert shop.get_user("nobody") is None


def test_save_user_can_promote(shop):
    old = shop.get_user("rc1")
    shop.save_user(m.VIPCustomer(**vars(old)))
    assert type(shop.get_user("rc1")) is m.VIPCustomer


def test_save_user_needs_an_existing_account(store):
    with pytest.raises(StoreError):
        store.save_user(m.RegisteredCustomer("ghost", "G"))


@pytest.mark.parametrize("balance", [0.0, -0.01, 94.5, 200.01])
def test_money_survives_a_round_trip(shop, balance):
    user = shop.get_user("rc1")
    user.balance = balance
    shop.save_user(user)
    assert shop.get_user("rc1").balance == balance


def test_money_is_rounded_to_cents(shop):
    user = shop.get_user("rc1")
    user.balance = 0.1 + 0.2
    shop.save_user(user)
    assert shop.get_user("rc1").balance == 0.3


@pytest.mark.parametrize("bad", ["", "../x", "a/b", "a\\b", ".", "CON", "a" * 33])
def test_unsafe_user_ids_are_refused(store, bad):
    assert not store.uid_unused(bad)
    with pytest.raises(StoreError):
        store.create_user(bad, "X")
    with pytest.raises(StoreError):
        store.remove_samples(bad)
    with pytest.raises(StoreError):
        store.save_samples(bad, {"face": [(b"x", "jpg")]})


def test_user_ids_are_unique_ignoring_case(shop):
    assert not shop.uid_unused("RC1")
    assert shop.uid_unused("rc2")
    with pytest.raises(StoreError):
        shop.create_user("Rc1", "Copy")


def test_book_with_images(store):
    book = store.save_book(
        book_form(cover=(b"cover", "JPG"), figures=[(b"fig", "png")])
    )
    loaded = store.get_book(book.book_id)
    assert loaded == book
    assert loaded.pub_date == date(1815, 12, 23)
    assert store.path(loaded.cover_path).read_bytes() == b"cover"
    assert store.path(loaded.figure_paths[0]).read_bytes() == b"fig"
    assert [i.kind for i in store.load("images")] == [m.COVER, m.FIGURE]
    assert "cover_path" not in store._records("books")[0]
    assert store.book_exists(" emma ", "JANE AUSTEN")
    assert not store.book_exists("Emma", "Someone Else")


def test_bad_book_upload_saves_nothing(store):
    with pytest.raises(StoreError):
        store.save_book(book_form(cover=(b"x", "exe")))
    assert snapshot(store.data_dir) == {}


def test_set_category_changes_only_that_field(shop):
    shop.save_book(book_form(book_id="b2", title="Other", cover=(b"x", "jpg")))
    before = shop.load("books")
    shop.set_category("b1", " history ")
    after = shop.load("books")
    before[0].category = "history"
    assert after == before
    assert "cover_path" not in shop._records("books")[1]


@pytest.mark.parametrize("book_id, category", [("nope", "history"), ("b1", " ")])
def test_set_category_refuses_bad_input(shop, book_id, category):
    with pytest.raises(StoreError):
        shop.set_category(book_id, category)
    assert shop.get_book("b1").category == "literature"


def test_duplicate_book_id_is_refused(shop):
    with pytest.raises(StoreError):
        shop.save_book(book_form(book_id="B1", title="Other"))


def test_ratings_and_weight(shop):
    shop.save_rating(m.Rating("rc1", "b1", 5, True), 2.0)
    shop.save_rating(m.Rating(None, "b1", 1), 1)
    assert [r.stars for r in shop.load_ratings("b1")] == [5, 1]
    assert shop.load_ratings("other") == []
    assert shop._records("ratings")[0]["weight"] == 2.0


@pytest.mark.parametrize("stars", [0, 6, 2.5, None])
def test_invalid_stars_are_refused(shop, stars):
    with pytest.raises(StoreError):
        shop.save_rating(m.Rating(None, "b1", stars), 1)


def test_records_must_point_at_real_books_and_users(shop):
    with pytest.raises(StoreError):
        shop.save_rating(m.Rating(None, "nope", 3), 1)
    with pytest.raises(StoreError):
        shop.save_comment(m.Comment("ghost", "b1", "hi"))
    with pytest.raises(StoreError):
        shop.record_view("rc1", "nope")


def test_blocked_comments_are_not_visible(shop):
    shop.save_comment(m.Comment("rc1", "b1", "good"))
    shop.save_comment(m.Comment(None, "b1", "bad", m.BLOCKED, taboo_hits={"x": 4}))
    assert [c.text for c in shop.load_comments("b1")] == ["good"]
    assert shop.load("comments")[1].taboo_hits == {"x": 4}


def test_lists_and_taboo(store):
    store.save_lists(m.BookLists(["a"], ["b"]))
    assert store.load("lists") == m.BookLists(["a"], ["b"])
    store.save_taboo(m.TabooList({"Bad ", "worse", ""}))
    assert store.load_taboo().words == {"bad", "worse"}


def test_history_and_popularity(shop):
    shop.save_book(book_form(book_id="b2", title="Zed"))
    shop.record_view("rc1", "b2")
    shop.record_view(None, "b2")
    assert [b.book_id for b in shop.popular_books()] == ["b2", "b1"]
    for _ in range(3):
        shop.commit(*purchase(shop))
    assert [b.book_id for b in shop.popular_books()] == ["b1", "b2"]
    views, orders = shop.load_history("rc1")
    assert (len(views), len(orders)) == (1, 3)
    assert shop.is_purchaser("rc1", "b1")
    assert not shop.is_purchaser("vc1", "b1")
    assert not shop.is_purchaser(None, "b1")


def test_samples_save_and_remove(store):
    samples = {"face": [(b"f", "jpg")], "voice": [(b"v", "wav")]}
    saved = store.save_samples("new1", samples)
    assert [s.sample_no for s in saved] == [1, 2]
    assert all(store.path(s.file_path).exists() for s in saved)
    store.save_samples("other", {"face": [(b"o", "png")]})
    store.remove_samples("new1")
    assert not (store.data_dir / "faces" / "new1").exists()
    assert [s.user_id for s in store.load("samples")] == ["other"]


def test_chat_documents_models_and_vectors(shop):
    message = m.ChatMessage(
        "rc1",
        m.RC,
        "q",
        "a",
        m.VIA_RAG,
        0.8,
        retrieved=[{"doc_id": "d1", "chunk_no": 1, "similarity": 0.8}],
    )
    shop.save_chat(message)
    assert shop.load_chats("rc1") == [message]
    shop.save_document(m.StoreDocument("d1", "Hours", "rag/hours.txt"))
    shop.save_chunks("d1", [m.DocChunk("d1", 1, "old")])
    shop.save_chunks("d1", [m.DocChunk("d1", 1, "new")])
    assert [c.text for c in shop.load("chunks")] == ["new"]
    model = m.AIModel("face", "yolo11n-cls", "face", trained_at=m.now())
    shop.save_model(model)
    shop.save_model(model)
    assert shop.load("models") == [model]
    shop.save_vectors("rag", np.eye(2), ["d1:1", "d1:2"])
    vectors, ids = shop.load_vectors("rag")
    assert np.array_equal(vectors, np.eye(2)) and ids == ["d1:1", "d1:2"]


def test_document_paths_cannot_escape(store):
    with pytest.raises(StoreError):
        store.save_document(m.StoreDocument("d", "t", "../secret.txt"))


# --- Role gating --------------------------------------------------------------


def test_context_depends_on_the_stored_role(shop):
    for role in (m.VS, m.RC, m.VC, m.SU):
        shop.save_document(m.StoreDocument(f"d{role}", role, f"rag/{role}.txt", role))
    visitor = shop.load_context(None)
    customer = shop.load_context(shop.get_user("rc1"))
    vip = shop.load_context(shop.get_user("vc1"))
    boss = shop.load_context(shop.get_user("su1"))
    assert [len(c["documents"]) for c in (visitor, customer, vip, boss)] == [1, 2, 3, 4]
    assert "account" not in visitor
    assert customer["account"].user_id == "rc1"
    for context in (visitor, customer, vip):
        assert not {"finance", "users", "lists"} & context.keys()
    assert {"finance", "users", "lists"} <= boss.keys()


def test_a_forged_super_user_gets_no_finance(shop):
    assert "finance" not in shop.load_context(m.SuperUser("rc1", "Fake"))
    assert shop.load_context(m.SuperUser("ghost", "Fake"))["role"] == m.VS


# --- Safety -------------------------------------------------------------------


@pytest.mark.parametrize("name", ["users", "books", "finance"])
def test_corrupt_file_raises_and_is_not_overwritten(store, name):
    path = store.data_dir / f"{name}.json"
    path.write_text("{ broken", encoding="utf-8")
    with pytest.raises(StoreError):
        store.load(name)
    if name == "users":
        with pytest.raises(StoreError):
            store.create_user("rc9", "X")
    assert path.read_text(encoding="utf-8") == "{ broken"


def test_interrupted_save_keeps_the_old_file(shop, monkeypatch):
    before = snapshot(shop.data_dir)

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr(store_module.os, "replace", fail)
    with pytest.raises(OSError):
        shop.create_user("rc9", "X")
    assert snapshot(shop.data_dir) == before


def test_commit_saves_every_file(shop):
    order, user, summary = purchase(shop)
    shop.commit(order, user, summary)
    assert shop.load("orders") == [order]
    assert shop.get_user("rc1").balance == 90.01
    assert shop.load("finance").total_sales == 9.99
    assert [a.kind for a in shop.load("activity")] == [m.PURCHASE]
    assert not list(shop.data_dir.rglob("*.tmp"))
    with pytest.raises(StoreError):
        shop.commit(order, user, summary)


def test_commit_failing_while_writing_changes_nothing(shop, monkeypatch):
    args = purchase(shop)
    before = snapshot(shop.data_dir)
    real = store_module._write_temp
    calls = []

    def fail_third(target, data):
        calls.append(target)
        if len(calls) == 3:
            raise OSError("disk full")
        return real(target, data)

    monkeypatch.setattr(store_module, "_write_temp", fail_third)
    with pytest.raises(StoreError, match="nothing changed"):
        shop.commit(*args)
    assert snapshot(shop.data_dir) == before


@pytest.mark.parametrize("failing", ["users.json", "finance.json", "activity.json"])
def test_commit_failing_while_replacing_rolls_back(shop, monkeypatch, failing):
    shop.commit(*purchase(shop))
    args = purchase(shop)
    before = snapshot(shop.data_dir)
    real = os.replace
    failed = []

    def fail_once(source, target):
        if os.path.basename(target) == failing and not failed:
            failed.append(True)
            raise OSError("locked")
        real(source, target)

    monkeypatch.setattr(store_module.os, "replace", fail_once)
    with pytest.raises(StoreError):
        shop.commit(*args)
    assert failed
    assert snapshot(shop.data_dir) == before


def test_a_crash_mid_commit_is_rolled_back_on_restart(shop, monkeypatch):
    args = purchase(shop)
    before = snapshot(shop.data_dir)
    real = os.replace

    class Crash(BaseException):
        pass

    def crash(source, target):
        if os.path.basename(target) == "finance.json":
            raise Crash
        real(source, target)

    monkeypatch.setattr(store_module.os, "replace", crash)
    with pytest.raises(Crash):
        shop.commit(*args)
    monkeypatch.undo()
    reopened = Store(shop.data_dir)
    assert reopened.load("orders") == []
    leftovers = {p for p in snapshot(shop.data_dir) if p.suffix != ".tmp"}
    assert leftovers == set(before)
    assert all(snapshot(shop.data_dir)[p] == data for p, data in before.items())


def test_files_are_utf8(store):
    store.create_user("rc1", "Zoë Ångström")
    raw = (store.data_dir / "users.json").read_bytes()
    assert json.loads(raw.decode("utf-8"))[0]["name"] == "Zoë Ångström"
