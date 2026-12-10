"""Browse the Smart Bookstore catalogue."""

import streamlit as st

from core import config
from core.catalog import Catalog
from core.session import add_to_cart
from core.store import Store

store = Store()
catalog = Catalog(store)

st.title("Browse Books")
st.write("Explore our collection and discover your next book.")

added_book_id = st.session_state.pop("catalog_added_book_id", None)
if added_book_id is not None:
    for key in ("browse_category", "browse_author", "browse_year"):
        st.session_state[key] = "All"

# Filter options
col1, col2, col3 = st.columns(3)

with col1:
    category = st.selectbox(
        "Category", ["All"] + catalog.categories(), key="browse_category"
    )

with col2:
    author = st.selectbox("Author", ["All"] + catalog.authors(), key="browse_author")

with col3:
    year = st.selectbox(
        "Publication year", ["All"] + catalog.years(), key="browse_year"
    )

# Retrieve matching books
books = catalog.browse(
    category=None if category == "All" else category,
    author=None if author == "All" else author,
    year=None if year == "All" else year,
)

if added_book_id is not None:
    for index, book in enumerate(books):
        if book.book_id == added_book_id:
            books.insert(0, books.pop(index))
            st.success(f"'{book.title}' was successfully added!")
            break

st.caption(f"{len(books)} books found")

if not books:
    st.info("No books found.")
    st.stop()

# Display books in a three-column grid
columns = st.columns(3)

for index, book in enumerate(books):
    with columns[index % 3], st.container(border=True):
        cover = store.path(book.cover_path) if book.cover_path else None

        if cover and cover.is_file():
            st.image(str(cover), width=150)
        else:
            st.caption("Cover unavailable")

        st.subheader(book.title)
        st.caption(book.author)
        st.write(f"Category: {book.category}")

        if book.pub_date:
            st.write(f"Year: {book.pub_date.year}")

        ratings = store.load_ratings(book.book_id)

        if ratings:
            weights = [
                config.PURCHASER_WEIGHT if rating.is_purchaser else 1
                for rating in ratings
            ]

            average = sum(
                rating.stars * weight for rating, weight in zip(ratings, weights)
            ) / sum(weights)

            st.write(f"⭐ {average:.1f}/5")
        else:
            st.caption("Not yet rated")

        st.markdown(f"**${book.price:.2f}**")

        if st.button(
            "View details",
            key=f"details_{book.book_id}",
        ):
            st.session_state["book_id"] = book.book_id
            st.switch_page("pages/2_Book.py")

        if st.button(
            "Add to cart",
            key=f"cart_{book.book_id}",
        ):
            add_to_cart(book.book_id)
            st.success("Added to cart!")
