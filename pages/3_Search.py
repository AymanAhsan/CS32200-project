"""Search interface for the Smart Bookstore."""

import streamlit as st

from core.search.keyword import KeywordSearch
from core.session import add_to_cart
from core.store import Store

store = Store()

st.title("Search Books")
st.caption("Find your next book by title, author, or keyword.")

with st.form("keyword_search"):
    query = st.text_input(
        "Search the catalogue",
        placeholder="Enter a title, author, or keyword...",
    )

    submitted = st.form_submit_button("Search", type="primary")

if submitted:
    st.session_state["keyword_query"] = query.strip()

query = st.session_state.get("keyword_query", "")

if query:
    search = KeywordSearch(store)
    results = search.search(query, limit=20)

    st.subheader("Search Results")
    st.caption(f"{len(results)} results shown for '{query}'")

    if not results:
        st.warning("No matching books found. Try another keyword.")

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
    st.info("Enter a keyword to explore the catalogue.")
