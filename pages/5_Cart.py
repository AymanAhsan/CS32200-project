"""Add books, review charges and check out."""

from collections import Counter

import streamlit as st

from core.accounts import cart_totals, checkout
from core.models import RC, VC, RegisteredCustomer
from core.session import add_to_cart, cart_items, current_user
from core.store import Store, StoreError

st.title("Cart")
store = Store()
user = current_user(store)
customer = user if isinstance(user, RegisteredCustomer) else None
cart = cart_items(store)
catalogue = {book.book_id: book for book in store.load("books")}

receipt = st.session_state.pop("checkout_receipt", None)
if receipt:
    notice, suspended = receipt
    st.success(notice)
    if suspended:
        st.warning("Your account is suspended. Contact the store manager to reopen it.")

if catalogue:
    with st.form("add_book"):
        book_id = st.selectbox(
            "Add a book",
            catalogue,
            format_func=lambda key: (
                f"{catalogue[key].title} · ${catalogue[key].price:,.2f}"
            ),
        )
        if st.form_submit_button("Add to cart"):
            add_to_cart(book_id)

if not cart:
    st.info("Cart is empty.")
else:
    for book_id, quantity in Counter(cart).items():
        book = catalogue.get(book_id)
        details, action = st.columns([4, 1])
        if book is None:
            details.warning("This book is no longer available.")
        else:
            details.write(f"{book.title} · {quantity} × ${book.price:,.2f}")
        if action.button("Remove one", key=f"remove_{book_id}"):
            cart.remove(book_id)
            st.rerun()

    available = all(book_id in catalogue for book_id in cart)
    if available:
        totals = cart_totals([catalogue[book_id] for book_id in cart], customer)
        st.write(f"Subtotal ${totals.subtotal:,.2f}")
        st.write(f"Discount ${totals.discount:,.2f}")
        st.write(f"Insufficient-balance fine ${totals.fine:,.2f}")
        st.metric("Total", f"${totals.total:,.2f}")
        if customer:
            st.caption(f"Current balance ${customer.balance:,.2f}")
            if totals.fine:
                st.warning("Checkout will complete and your account will be suspended.")
            if st.button("Check out", type="primary"):
                try:
                    order, updated = checkout(store, customer.user_id, cart)
                except StoreError as error:
                    st.error(str(error))
                else:
                    cart.clear()
                    charged = order.amount_paid + order.fine
                    message = f"Order {order.order_id} placed. Charged ${charged:,.2f}."
                    if customer.role == RC and updated.role == VC:
                        message += " You were promoted to VIP."
                    st.session_state["checkout_receipt"] = (
                        message,
                        updated.is_suspended(),
                    )
                    st.rerun()

if customer is None:
    st.info("Log in as a customer to check out.")
