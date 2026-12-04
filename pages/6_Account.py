"""Customer balance, order history and deposits."""

import streamlit as st

from core.accounts import deposit
from core.models import RC, RegisteredCustomer
from core.session import require_role
from core.store import Store, StoreError

store = Store()
customer = require_role(RC, store=store)
assert isinstance(customer, RegisteredCustomer)

st.title("My account")
st.write(customer.name)
st.metric("Balance", f"${customer.balance:,.2f}")
st.write(f"Membership **{customer.role}** · Status **{customer.status.title()}**")

message = st.session_state.pop("deposit_message", None)
if message:
    st.success(message)
with st.form("deposit"):
    amount = st.number_input(
        "Deposit amount ($)", min_value=0.01, value=10.0, step=0.01
    )
    if st.form_submit_button("Deposit", type="primary"):
        try:
            deposit(store, customer.user_id, customer.user_id, amount)
        except StoreError as error:
            st.error(str(error))
        else:
            st.session_state["deposit_message"] = f"Deposited ${amount:,.2f}."
            st.rerun()

st.subheader("Order history")
orders = [order for order in store.load("orders") if order.user_id == customer.user_id]
if not orders:
    st.info("You have no orders yet.")
else:
    titles = {book.book_id: book.title for book in store.load("books")}
    for order in reversed(orders):
        total = order.amount_paid + order.fine
        with st.expander(
            f"{order.time:%b %d, %Y %H:%M} · ${total:,.2f} · {order.order_id}"
        ):
            for book_id in order.book_ids:
                st.write(titles.get(book_id, book_id))
            st.caption(
                f"Merchandise ${order.amount_paid:,.2f} · "
                f"Discount ${order.discount:,.2f} · Fine ${order.fine:,.2f}"
            )
