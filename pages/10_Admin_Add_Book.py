"""Admin interface for adding books to the catalogue."""

from pathlib import Path

import streamlit as st

from core.catalog import Catalog
from core.models import SU
from core.session import require_role
from core.store import Store, StoreError

store = Store()
require_role(SU, store=store)
catalog = Catalog(store)

st.title("Add New Book")
st.caption("Add a new book to the bookstore catalogue.")


def prepare_image(upload):
    """Convert an uploaded image into the Store format."""
    if upload is None:
        return None

    extension = Path(upload.name).suffix.lower().lstrip(".")
    return upload.getvalue(), extension


with st.form("add_book_form", clear_on_submit=False):
    st.subheader("Book Information")

    title = st.text_input("Book title *")
    author = st.text_input("Author *")

    category = st.selectbox(
        "Category *",
        catalog.categories() + ["Other"],
    )

    custom_category = st.text_input("New category (if Other is selected)")

    pub_date = st.date_input(
        "Publication date",
        value=None,
        min_value=None,
    )

    estimated = st.checkbox("Publication date is estimated")

    price = st.number_input(
        "Price ($) *",
        min_value=0.01,
        value=10.00,
        step=0.01,
    )

    description = st.text_area(
        "Book description",
        height=150,
    )

    st.subheader("Book Images")

    cover = st.file_uploader(
        "Upload book cover",
        type=["jpg", "jpeg", "png"],
    )

    figures = st.file_uploader(
        "Upload additional book images",
        type=["jpg", "jpeg", "png"],
        accept_multiple_files=True,
    )

    submitted = st.form_submit_button(
        "Add Book",
        type="primary",
    )

if submitted:
    final_category = custom_category.strip() if category == "Other" else category

    errors = []

    if not title.strip():
        errors.append("Book title is required.")

    if not author.strip():
        errors.append("Author is required.")

    if not final_category:
        errors.append("Category is required.")

    if price <= 0:
        errors.append("Price must be greater than zero.")

    if store.book_exists(title, author):
        errors.append("This book already exists.")

    if errors:
        for error in errors:
            st.error(error)
    else:
        try:
            book = store.save_book(
                {
                    "title": title,
                    "author": author,
                    "category": final_category,
                    "pub_date": pub_date,
                    "pub_date_estimated": (estimated and pub_date is not None),
                    "price": price,
                    "description": description,
                    "cover": prepare_image(cover),
                    "figures": [prepare_image(image) for image in figures],
                }
            )
        except (StoreError, ValueError) as error:
            st.error(str(error))
        else:
            st.session_state["catalog_added_book_id"] = book.book_id
            st.switch_page("pages/1_Browse.py")
