"""Cart pricing, account changes and atomic checkout for UC-06 and UC-10."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from importlib import import_module
from math import isfinite

from core import account_rules
from core.models import (
    ACTIVE,
    BALANCE,
    SUSPENDED,
    Book,
    Order,
    RegisteredCustomer,
    SuperUser,
)
from core.store import Store, StoreError

try:
    rules = import_module("core.rules")
except ModuleNotFoundError as error:
    if error.name != "core.rules":
        raise
    rules = account_rules


@dataclass(frozen=True)
class CartTotals:
    subtotal: float
    discount: float
    fine: float

    @property
    def amount_paid(self) -> float:
        return round(self.subtotal - self.discount, 2)

    @property
    def total(self) -> float:
        return round(self.amount_paid + self.fine, 2)


def cart_totals(
    books: Sequence[Book], customer: RegisteredCustomer | None = None
) -> CartTotals:
    subtotal = round(sum(book.price for book in books), 2)
    if customer is None:
        return CartTotals(subtotal, 0.0, 0.0)
    discount, fine = rules.compute_cost(subtotal, customer)
    return CartTotals(subtotal, discount, fine)


def checkout(
    store: Store, user_id: str | None, book_ids: Sequence[str]
) -> tuple[Order, RegisteredCustomer]:
    """Buy the selected copies using current prices and account state."""
    with store.locked():
        customer = store.get_user(user_id)
        if not isinstance(customer, RegisteredCustomer) or customer.status != ACTIVE:
            raise StoreError("Log in as an active customer to check out.")
        if not book_ids:
            raise StoreError("Cart is empty.")
        catalogue = {book.book_id: book for book in store.load("books")}
        try:
            books = [catalogue[book_id] for book_id in book_ids]
        except KeyError as error:
            raise StoreError("A book in your cart is no longer available.") from error
        totals = cart_totals(books, customer)
        order = Order(
            customer.user_id,
            list(book_ids),
            totals.subtotal,
            totals.discount,
            totals.fine,
            totals.amount_paid,
            unit_prices=[book.price for book in books],
        )
        customer = replace(
            customer,
            balance=round(customer.balance - totals.total, 2),
            purchase_count=customer.purchase_count + 1,
            amount_paid=round(customer.amount_paid + totals.amount_paid, 2),
        )
        if customer.balance < 0:
            customer = replace(customer, status=SUSPENDED, suspend_reason=BALANCE)
        else:
            customer = rules.check_promotion(customer)
        summary = store.load("finance")
        summary.add_sale(order)
        store.commit(order, customer, summary)
        return order, customer


def deposit(
    store: Store, actor_id: str | None, user_id: str, amount: float
) -> RegisteredCustomer:
    """Credit an active customer's own account or an SU-selected account."""
    if not isfinite(amount) or round(amount, 2) <= 0:
        raise StoreError("Enter a deposit of at least $0.01.")
    with store.locked():
        actor = store.get_user(actor_id)
        customer = store.get_user(user_id)
        if not isinstance(customer, RegisteredCustomer):
            raise StoreError("Customer account not found.")
        if not isinstance(actor, SuperUser) and (
            actor_id != user_id or customer.status != ACTIVE
        ):
            raise StoreError("Access denied.")
        balance = round(customer.balance + round(amount, 2), 2)
        if not isfinite(balance):
            raise StoreError("The resulting balance is too large.")
        customer = replace(customer, balance=balance)
        store.save_user(customer)
        return customer


def reopen(store: Store, actor_id: str | None, user_id: str) -> RegisteredCustomer:
    """Reopen a suspended customer account as the store manager."""
    with store.locked():
        if not isinstance(store.get_user(actor_id), SuperUser):
            raise StoreError("Access denied.")
        customer = store.get_user(user_id)
        if not isinstance(customer, RegisteredCustomer):
            raise StoreError("Customer account not found.")
        try:
            customer = rules.reopen_account(customer)
        except ValueError as error:
            raise StoreError(str(error)) from error
        store.save_user(customer)
        return customer
