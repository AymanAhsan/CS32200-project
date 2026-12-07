"""Streamlit entry point and navigation for the Smart Bookstore."""

from pathlib import Path

import streamlit as st

from core.models import SU, VC, RegisteredCustomer
from core.session import current_user, render_account_status, render_dev_switcher
from core.store import Store, StoreError

try:
    from core.recommender import Recommender
except ModuleNotFoundError as error:
    if error.name != "core.recommender":
        raise
    Recommender = None

BOOK_PAGE = "pages/2_Book.py"
PAGE_GROUPS = {
    "Bookstore": {
        "1_Browse": "Browse",
        "2_Book": "Book details",
        "3_Search": "Search",
        "4_Chat": "Store assistant",
        "5_Cart": "Cart",
        "9_Read_Aloud": "Read aloud",
    },
    "Account": {
        "6_Account": "My account",
        "7_Login": "Log in",
        "8_Register": "Register",
    },
    "Administration": {
        "10_Admin_Add_Book": "Add book",
        "11_Admin_Accounts": "Manage accounts",
        "12_Admin_Taboo": "Taboo words",
        "13_Admin_Reports": "Reports",
    },
}
ROOT = Path(__file__).resolve().parent


def home(store: Store) -> None:
    message = st.session_state.pop("access_message", None)
    if message:
        st.warning(message)
    st.title("Smart Bookstore")
    user = current_user(store)
    if isinstance(user, RegisteredCustomer):
        st.write(f"Welcome, {user.name}.")
        membership = "VIP customer" if user.role == VC else "Registered customer"
        st.caption(f"{membership} · Balance ${user.balance:,.2f}")

    st.subheader(
        "Recommended for you"
        if isinstance(user, RegisteredCustomer)
        else "Popular books"
    )
    books = Recommender(store).top3(user) if Recommender else store.popular_books()[:3]
    if not books:
        st.info("The catalogue is empty.")
        return
    if len(books) < 3:
        st.caption("The catalogue has fewer than three books.")
    for column, book in zip(st.columns(3), books):
        with column.container(border=True):
            cover = store.path(book.cover_path) if book.cover_path else None
            if cover is not None and cover.is_file():
                st.image(str(cover), width=144)
            else:
                st.caption("Cover unavailable")
            st.markdown(f"**{book.title}**")
            st.caption(book.author)
            st.write(f"${book.price:,.2f}")
            if (ROOT / BOOK_PAGE).is_file() and st.button(
                "Book details", key=f"home_{book.book_id}"
            ):
                st.session_state["book_id"] = book.book_id
                st.switch_page(BOOK_PAGE)
    st.page_link("pages/5_Cart.py", label="Open cart")


def main() -> None:
    st.set_page_config(page_title="Smart Bookstore", page_icon="📚", layout="wide")
    try:
        store = Store()
        render_dev_switcher(store)
        user = current_user(store)

        def render_home() -> None:
            home(store)

        home_page = st.Page(render_home, title="Home", default=True)
        st.session_state["_home_page"] = home_page
        groups = {"Bookstore": [home_page]}
        for group, entries in PAGE_GROUPS.items():
            for stem, title in entries.items():
                path = f"pages/{stem}.py"
                if (ROOT / path).is_file():
                    visible = stem != "2_Book" and (
                        group != "Administration" or (user and user.role == SU)
                    )
                    groups.setdefault(group, []).append(
                        st.Page(
                            path,
                            title=title,
                            visibility="visible" if visible else "hidden",
                        )
                    )
        navigation = st.navigation(groups)
        render_account_status(store, home_page)
        navigation.run()
    except StoreError as error:
        st.error(str(error))


if __name__ == "__main__":
    main()
