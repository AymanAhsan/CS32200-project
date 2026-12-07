"""Search interface for the Smart Bookstore."""

from io import BytesIO

import streamlit as st
from PIL import Image

from core.search.keyword import KeywordSearch
from core.search.picture import PictureSearch
from core.session import add_to_cart
from core.store import Store, StoreError

store = Store()

st.title("Search Books")
st.caption("Find your next book using keywords or pictures.")

mode = st.radio(
    "Search method",
    ["Keyword Search", "Picture Search", "Combined Search"],
    horizontal=True,
)


def combined_search(query, image):
    """Combine keyword and picture rankings."""
    keyword_results = KeywordSearch(store).search(query, limit=20)

    picture_results = PictureSearch(store).search(image, limit=20)

    scores = {}
    books = {}

    for results in [keyword_results, picture_results]:
        for rank, (book, _) in enumerate(results, start=1):
            book_id = book.book_id
            books[book_id] = book

            scores[book_id] = scores.get(book_id, 0) + 1 / (60 + rank)

    ranked = sorted(
        scores,
        key=scores.get,
        reverse=True,
    )

    return [(books[book_id], scores[book_id]) for book_id in ranked[:20]]


with st.form("book_search"):
    query = ""
    uploaded = None

    if mode in ["Keyword Search", "Combined Search"]:
        query = st.text_input(
            "Search the catalogue",
            placeholder="Enter title, author, or keyword...",
        )

    if mode in ["Picture Search", "Combined Search"]:
        uploaded = st.file_uploader(
            "Upload a book cover or picture",
            type=["jpg", "jpeg", "png"],
        )

        if uploaded:
            st.image(uploaded, width=180)

    submitted = st.form_submit_button(
        "Search",
        type="primary",
    )


if submitted:
    st.session_state.pop("book_search_results", None)

    try:
        with st.spinner("Searching the catalogue..."):
            if mode == "Keyword Search":
                if not query.strip():
                    raise ValueError("Please enter a keyword.")

                results = KeywordSearch(store).search(query, limit=20)

            elif mode == "Picture Search":
                if uploaded is None:
                    raise ValueError("Please upload an image.")

                with Image.open(BytesIO(uploaded.getvalue())) as image:
                    results = PictureSearch(store).search(image, limit=20)

            else:
                if not query.strip() or uploaded is None:
                    raise ValueError("Please enter a keyword and upload an image.")

                with Image.open(BytesIO(uploaded.getvalue())) as image:
                    results = combined_search(query, image)

            st.session_state["book_search_results"] = results
            st.session_state["book_search_mode"] = mode

    except (ValueError, OSError, RuntimeError, StoreError) as error:
        st.error(f"Search could not be completed: {error}")


results = st.session_state.get("book_search_results")

if results is not None and st.session_state.get("book_search_mode") == mode:
    st.subheader("Search Results")
    st.caption(f"{len(results)} matching books")

    if not results:
        st.warning("No matching books found.")

    for book, score in results:
        with st.container(border=True):
            left, right = st.columns([1, 4])

            with left:
                cover = store.path(book.cover_path) if book.cover_path else None

                if cover and cover.is_file():
                    st.image(str(cover), width=120)
                else:
                    st.caption("Cover unavailable")

            with right:
                st.subheader(book.title)
                st.caption(book.author)
                st.write(f"Category: {book.category}")
                st.write(f"**${book.price:.2f}**")

                if mode == "Picture Search":
                    st.caption(f"Image similarity: {score:.3f}")

                details, cart = st.columns(2)

                with details:
                    if st.button(
                        "View details",
                        key=f"search_view_{book.book_id}",
                    ):
                        st.session_state["book_id"] = book.book_id
                        st.switch_page("pages/2_Book.py")

                with cart:
                    if st.button(
                        "Add to cart",
                        key=f"search_cart_{book.book_id}",
                    ):
                        add_to_cart(book.book_id)
                        st.success("Added to cart!")

else:
    st.info("Choose a search method to explore the catalogue.")
