from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from core import models as m
from core.accounts import checkout, deposit, reopen
from core.store import Store, StoreError


@pytest.fixture
def shop(tmp_path):
    store = Store(tmp_path)
    store.create_user("su1", "Manager", role=m.SU)
    store.create_user("rc1", "Customer", balance=500)
    store.create_user("rc2", "Other customer", balance=5)
    store.create_user("vc1", "VIP", role=m.VC, balance=9)
    for price in (10, 50, 200):
        store.save_book(
            {
                "book_id": f"b{price}",
                "title": f"Book {price}",
                "author": "Author",
                "category": "literature",
                "pub_date": "1900-01-01",
                "price": price,
            }
        )
    return store


def test_short_balance_purchase_is_saved_and_counts_only_merchandise(shop):
    shop.save_user(replace(shop.get_user("rc2"), purchase_count=3, amount_paid=200))
    order, customer = checkout(shop, "rc2", ["b10", "b10"])

    assert (order.discount, order.fine, order.amount_paid) == (0, 1, 20)
    assert order.unit_prices == [10, 10]
    assert (customer.balance, customer.purchase_count, customer.amount_paid) == (
        -16,
        4,
        220,
    )
    assert (customer.role, customer.status, customer.suspend_reason) == (
        m.RC,
        m.SUSPENDED,
        m.BALANCE,
    )
    assert shop.get_user("rc2") == customer
    assert shop.load("orders") == [order]
    [activity] = shop.load("activity")
    assert (activity.user_id, activity.book_id, activity.kind) == (
        "rc2",
        "b10",
        m.PURCHASE,
    )
    assert shop.load("finance") == m.FinanceSummary(20, 1, 1)
    with pytest.raises(StoreError, match="active customer"):
        checkout(shop, "rc2", ["b10"])
    assert shop.load("orders") == [order]


def test_discount_applies_before_fine_and_zero_stays_active(shop):
    order, customer = checkout(shop, "vc1", ["b10"])
    assert (order.discount, order.fine, order.amount_paid) == (1, 0, 9)
    assert (customer.balance, customer.status, customer.role) == (0, m.ACTIVE, m.VC)


def test_fourth_checkout_promotes_and_future_orders_receive_discount(shop):
    for _ in range(3):
        _, customer = checkout(shop, "rc1", ["b10"])
        assert customer.role == m.RC
    order, customer = checkout(shop, "rc1", ["b10"])
    assert (order.discount, customer.purchase_count, customer.role) == (0, 4, m.VC)
    order, _ = checkout(shop, "rc1", ["b10"])
    assert order.discount == 1


def test_promotion_by_spending_requires_more_than_two_hundred(shop):
    _, customer = checkout(shop, "rc1", ["b200"])
    assert (customer.amount_paid, customer.role) == (200, m.RC)
    _, customer = checkout(shop, "rc1", ["b10"])
    assert (customer.amount_paid, customer.role) == (210, m.VC)


@pytest.mark.parametrize(
    ("user_id", "cart", "message"),
    [
        (None, ["b10"], "active customer"),
        ("su1", ["b10"], "active customer"),
        ("rc1", [], "Cart is empty"),
        ("rc1", ["b10", "missing"], "no longer available"),
    ],
)
def test_bad_checkout_changes_nothing(shop, user_id, cart, message):
    before = shop.load("users")
    with pytest.raises(StoreError, match=message):
        checkout(shop, user_id, cart)
    assert shop.load("users") == before
    assert shop.load("orders") == []
    assert shop.load("activity") == []
    assert shop.load("finance") == m.FinanceSummary()


def test_deposit_permissions_and_reopening_balance_suspension(shop):
    checkout(shop, "rc2", ["b10"])
    with pytest.raises(StoreError, match="Access denied"):
        deposit(shop, "rc2", "rc2", 10)
    with pytest.raises(StoreError, match="Access denied"):
        deposit(shop, "rc1", "rc2", 10)
    with pytest.raises(StoreError, match="Access denied"):
        reopen(shop, "rc1", "rc2")
    assert deposit(shop, "rc1", "rc1", 0.01).balance == 500.01
    assert deposit(shop, "su1", "rc2", 6).balance == 0
    with pytest.raises(StoreError, match="above"):
        reopen(shop, "su1", "rc2")
    deposit(shop, "su1", "rc2", 0.01)
    customer = reopen(shop, "su1", "rc2")
    assert (customer.balance, customer.status, customer.suspend_reason) == (
        0.01,
        m.ACTIVE,
        None,
    )


@pytest.mark.parametrize("amount", [0, -1, 0.001, float("nan"), float("inf")])
def test_invalid_deposits_leave_balance_unchanged(shop, amount):
    with pytest.raises(StoreError, match="deposit"):
        deposit(shop, "rc1", "rc1", amount)
    assert shop.get_user("rc1").balance == 500


def test_reopening_warning_suspension_resets_warnings_at_negative_balance(shop):
    shop.save_user(
        replace(
            shop.get_user("rc2"),
            balance=-1,
            warnings=3,
            status=m.SUSPENDED,
            suspend_reason=m.WARNINGS,
        )
    )
    customer = reopen(shop, "su1", "rc2")
    assert (
        customer.balance,
        customer.warnings,
        customer.status,
        customer.suspend_reason,
    ) == (-1, 0, m.ACTIVE, None)
    with pytest.raises(StoreError, match="already active"):
        reopen(shop, "su1", "rc2")


def test_concurrent_checkouts_keep_all_orders_and_balance_updates(shop):
    def purchase(_):
        return checkout(Store(shop.data_dir), "rc1", ["b50"])

    with ThreadPoolExecutor(max_workers=4) as executor:
        outcomes = list(executor.map(purchase, range(4)))
    assert len({order.order_id for order, _ in outcomes}) == 4
    assert len(shop.load("orders")) == len(shop.load("activity")) == 4
    customer = shop.get_user("rc1")
    assert (
        customer.balance,
        customer.purchase_count,
        customer.amount_paid,
        customer.role,
    ) == (300, 4, 200, m.VC)
    assert shop.load("finance") == m.FinanceSummary(200, 4, 0)
