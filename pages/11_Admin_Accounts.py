"""Super-user controls for customer deposits and suspended accounts."""

import streamlit as st

from core.accounts import deposit, reopen
from core.models import SU, RegisteredCustomer, SuperUser
from core.session import require_role
from core.store import Store, StoreError

store = Store()
manager = require_role(SU, store=store)
assert isinstance(manager, SuperUser)

st.title("Manage accounts")
users = store.load("users")
customers = {
    user.user_id: user for user in users if isinstance(user, RegisteredCustomer)
}
st.table(
    [
        {
            "User ID": user.user_id,
            "Name": user.name,
            "Role": user.role,
            "Status": user.status.title() if user.user_id in customers else "Active",
            "Balance": f"${user.balance:,.2f}" if user.user_id in customers else "—",
            "Suspension reason": (user.suspend_reason or "—")
            if user.user_id in customers
            else "—",
        }
        for user in users
    ]
)

message = st.session_state.pop("admin_account_message", None)
if message:
    st.success(message)
if not customers:
    st.info("There are no customer accounts.")
    st.stop()

selected = st.selectbox(
    "Customer account",
    customers,
    format_func=lambda key: f"{customers[key].name} ({key})",
)
customer = customers[selected]
with st.form(f"admin_deposit_{selected}"):
    amount = st.number_input(
        "Deposit amount ($)", min_value=0.01, value=10.0, step=0.01
    )
    if st.form_submit_button("Deposit"):
        try:
            deposit(store, manager.user_id, selected, amount)
        except StoreError as error:
            st.error(str(error))
        else:
            st.session_state["admin_account_message"] = (
                f"Deposited ${amount:,.2f} for {selected}."
            )
            st.rerun()

if st.button("Reopen account", disabled=not customer.is_suspended()):
    try:
        reopen(store, manager.user_id, selected)
    except StoreError as error:
        st.error(str(error))
    else:
        st.session_state["admin_account_message"] = f"Reopened {selected}."
        st.rerun()
