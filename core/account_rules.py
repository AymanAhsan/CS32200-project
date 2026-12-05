"""Purchase and reopening rules used while the shared rules module is pending."""

from dataclasses import asdict, replace

from core import config
from core.models import ACTIVE, BALANCE, WARNINGS, RegisteredCustomer, VIPCustomer


def compute_cost(subtotal: float, customer: RegisteredCustomer) -> tuple[float, float]:
    """Return the merchandise discount and insufficient-balance fine."""
    if isinstance(customer, VIPCustomer):
        cost = customer.apply_discount(subtotal)
    else:
        cost = subtotal
    return round(subtotal - cost, 2), config.FINE if cost > customer.balance else 0.0


def check_promotion(customer: RegisteredCustomer) -> RegisteredCustomer:
    """Return the updated membership after a completed purchase."""
    if customer.status != ACTIVE or isinstance(customer, VIPCustomer):
        return customer
    if (
        customer.purchase_count > config.PROMOTION_PURCHASES
        or customer.amount_paid > config.PROMOTION_AMOUNT
    ):
        return VIPCustomer(**asdict(customer))
    return customer


def reopen_account(customer: RegisteredCustomer) -> RegisteredCustomer:
    """Return a fresh active record if its suspension can be lifted."""
    if not customer.is_suspended():
        raise ValueError("This account is already active.")
    if customer.suspend_reason == BALANCE:
        if customer.balance <= 0:
            raise ValueError("The balance must be above $0 before reopening.")
        return replace(customer, status=ACTIVE, suspend_reason=None)
    if customer.suspend_reason == WARNINGS:
        return replace(customer, status=ACTIVE, suspend_reason=None, warnings=0)
    raise ValueError("This account has an unknown suspension reason.")


def classify_book(ratings):
    raise NotImplementedError


def update_lists(book):
    raise NotImplementedError
