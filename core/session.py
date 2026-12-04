"""Shared Streamlit session, role checks and cart helpers."""

import streamlit as st

from core import config
from core.models import ACTIVE, RC, VC, VS, RegisteredCustomer, User
from core.store import Store

_DEV_IDENTITIES = {
    VS: "Visitor (VS)",
    "rc1": "Customer One (rc1)",
    "rc2": "Customer Two (rc2)",
    "vc1": "VIP account (vc1)",
    "su1": "Store manager (su1)",
}


def _can_log_in(user: User | None) -> bool:
    return user is not None and (
        not isinstance(user, RegisteredCustomer) or user.status == ACTIVE
    )


def current_user(store: Store | None = None) -> User | None:
    """Read the active account from storage. A visitor is represented by None."""
    store = store if store is not None else Store()
    dev_user_id = st.session_state.get("dev_user_id")
    if config.DEV_MODE and dev_user_id in _DEV_IDENTITIES:
        user = store.get_user(None if dev_user_id == VS else dev_user_id)
        return user if _can_log_in(user) else None
    user_id = st.session_state.get("user_id")
    user = store.get_user(user_id)
    if _can_log_in(user):
        return user
    st.session_state.pop("user_id", None)
    return None


def require_role(*roles: str, store: Store | None = None) -> User | None:
    """Return a permitted identity or redirect home with an access message."""
    user = current_user(store)
    role = user.role if user else VS
    if role in roles or (role == VC and RC in roles):
        return user
    st.session_state["access_message"] = "Access denied."
    home = st.session_state.get("_home_page")
    if home is not None:
        st.switch_page(home)
    st.switch_page("app.py")


def render_dev_switcher(store: Store) -> None:
    if not config.DEV_MODE:
        return
    users = {user.user_id: user for user in store.load("users")}
    choices = [
        user_id
        for user_id in _DEV_IDENTITIES
        if user_id == VS or _can_log_in(users.get(user_id))
    ]
    if (
        "dev_user_id" in st.session_state
        and st.session_state["dev_user_id"] not in choices
    ):
        st.session_state["dev_user_id"] = VS
    st.sidebar.selectbox(
        "Development identity",
        choices,
        format_func=_DEV_IDENTITIES.__getitem__,
        key="dev_user_id",
    )


def cart_items(store: Store | None = None) -> list[str]:
    """Return the mutable list of book IDs for the active identity."""
    user = current_user(store)
    owner = user.user_id if user else None
    carts = st.session_state.setdefault("carts", {})
    cart = carts.setdefault(owner, [])
    if isinstance(user, RegisteredCustomer):
        cart.extend(carts.pop(None, []))
    return cart


def add_to_cart(book_id: str) -> None:
    """Add one copy from a catalogue or search page."""
    cart_items().append(book_id)
