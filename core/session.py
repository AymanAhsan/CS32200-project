"""Shared Streamlit session, role checks and cart helpers."""

import streamlit as st

from core import config
from core.models import ACTIVE, RC, SU, VC, VS, RegisteredCustomer, User
from core.store import Store

REAL_LOGIN = "login"  # switcher choice that defers to face/voice login

_DEV_IDENTITIES = {
    REAL_LOGIN: "Real login (face/voice)",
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
    if config.DEV_MODE and dev_user_id in _DEV_IDENTITIES and dev_user_id != REAL_LOGIN:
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
        if user_id in (REAL_LOGIN, VS) or _can_log_in(users.get(user_id))
    ]
    if st.session_state.pop("_use_real_login", False) or (
        "dev_user_id" in st.session_state
        and st.session_state["dev_user_id"] not in choices
    ):
        st.session_state["dev_user_id"] = REAL_LOGIN
    st.sidebar.selectbox(
        "Development identity",
        choices,
        format_func=_DEV_IDENTITIES.__getitem__,
        key="dev_user_id",
    )


ROLE_NAMES = {RC: "Registered customer", VC: "VIP customer", SU: "Store manager"}


def log_in(user_id: str) -> None:
    """Activate an authenticated account on the next app run."""
    st.session_state["user_id"] = user_id
    if config.DEV_MODE:
        # The switcher widget has already been rendered on this run.
        st.session_state["_use_real_login"] = True


def log_out() -> None:
    """Return to visitor: forget the logged-in account and any dev identity.

    Used as a button callback, so it may change the switcher's widget state.
    """
    st.session_state.pop("user_id", None)
    if "dev_user_id" in st.session_state:
        st.session_state["dev_user_id"] = REAL_LOGIN
    st.session_state["access_message"] = "You have logged out."
    st.session_state["_go_home"] = True


def render_account_status(store: Store, home_page=None) -> None:
    """Sidebar line showing who is logged in, with Log out (or Log in for visitors).

    Call after st.navigation(...) so the page links and the switch home work.
    """
    if st.session_state.pop("_go_home", False) and home_page is not None:
        st.switch_page(home_page)
    user = current_user(store)
    with st.sidebar:
        if user is None:
            st.caption("Browsing as a visitor")
            st.page_link("pages/7_Login.py", label="Log in")
            return
        st.markdown(f"Logged in as **{user.name}**")
        st.caption(ROLE_NAMES.get(user.role, user.role))
        st.button("Log out", key="sidebar_log_out", on_click=log_out)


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
