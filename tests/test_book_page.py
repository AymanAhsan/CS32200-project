"""Exercise rating and moderation through the Streamlit book page."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from core import config
from core import models as m
from core.accounts import checkout
from core.store import Store

PAGE = Path(__file__).resolve().parents[1] / "pages" / "2_Book.py"
BLOCKED_TEXT = "bad BAD bad bad"


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DEV_MODE", False)
    store = Store()
    book = store.save_book(
        {"title": "Test Book", "author": "Author", "category": "Fiction", "price": 10}
    )
    store.save_taboo(m.TabooList({"bad"}))
    return store, book.book_id


def open_book(book_id, user_id=None):
    app = AppTest.from_file(str(PAGE))
    app.session_state["book_id"] = book_id
    if user_id is not None:
        app.session_state["user_id"] = user_id
    return app.run()


def submit(app, stars, comment=""):
    app.selectbox[0].select(stars)
    app.text_area[0].set_value(comment)
    next(
        button for button in app.button if button.label == "Submit rating"
    ).click().run()
    assert not app.exception


def test_ratings_update_order_lists_and_show_only_moderated_comments(shop):
    store, book_id = shop
    visitor = open_book(book_id)
    for _ in range(3):
        submit(visitor, 1)
        assert store.load("lists").no_order == []
    submit(visitor, 1, BLOCKED_TEXT)

    assert store.load("lists").no_order == [book_id]
    assert store.load("comments") == []
    assert len(store.load_ratings(book_id)) == 4
    assert "Rating saved. Your comment was blocked." in visitor.warning[0].value

    buyer_account = store.create_user("buyer", "Buyer")
    buyer_account.balance = 20
    store.save_user(buyer_account)
    checkout(store, "buyer", [book_id])
    buyer = open_book(book_id, "buyer")
    submit(buyer, 5, "BAD bad, bad")
    assert store.load_ratings(book_id)[-1].is_purchaser
    assert store.load("lists") == m.BookLists()
    assert buyer.metric[0].value == "2.3/5"
    assert store.load_comments(book_id)[0].text == "*** ***, ***"
    assert buyer.text[0].value == "*** ***, ***"


@pytest.mark.parametrize("customer_class", [m.RegisteredCustomer, m.VIPCustomer])
def test_blocked_comments_warn_then_suspend_or_demote(shop, customer_class):
    store, book_id = shop
    user = customer_class(
        "reader", "Reader", balance=75, purchase_count=5, amount_paid=50
    )
    store.create_user(user.user_id, user.name, role=user.role)
    store.save_user(user)
    app = open_book(book_id, user.user_id)
    for warnings in (1, 2):
        submit(app, 5, BLOCKED_TEXT)
        saved = store.get_user(user.user_id)
        assert saved.status == m.ACTIVE
        assert saved.role == user.role
        assert saved.warnings == warnings
        assert f"has {warnings} warning" in app.warning[0].value

    submit(app, 5, BLOCKED_TEXT)
    saved = store.get_user(user.user_id)
    assert saved.balance == 75
    assert len(store.load_ratings(book_id)) == 3
    assert store.load("comments") == []
    if customer_class is m.VIPCustomer:
        assert saved.role == m.RC
        assert saved.status == m.ACTIVE
        assert (saved.warnings, saved.purchase_count, saved.amount_paid) == (0, 0, 0)
        assert "Your VIP membership has ended." in app.warning[0].value
        assert app.session_state["user_id"] == user.user_id
    else:
        assert saved.status == m.SUSPENDED
        assert saved.suspend_reason == m.WARNINGS
        assert saved.warnings == 3
        assert "Your account has been suspended." in app.warning[0].value
        assert "user_id" not in app.session_state

    visitor = open_book(book_id)
    submit(visitor, 5)
    assert store.load("lists").to_order == [book_id]
