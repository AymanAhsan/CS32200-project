"""Book details page for the Smart Bookstore."""

import streamlit as st

from core import config
from core.catalog import Catalog
from core.models import BLOCKED, RC, VC
from core.session import add_to_cart, current_user
from core.store import Store, StoreError

store = Store()
catalog = Catalog(store)
user = current_user(store)

st.title("Book Details")

book_id = st.session_state.get("book_id")

if not book_id:
    st.info("Please select a book from the catalogue.")
    if st.button("Browse books"):
        st.switch_page("pages/1_Browse.py")
    st.stop()

book = catalog.get_book(book_id)

if book is None:
    st.error("Book not found.")
    if st.button("Return to Browse"):
        st.switch_page("pages/1_Browse.py")
    st.stop()

# Record the view without counting every widget rerun.
user_id = user.user_id if user else None
view_key = (user_id, book_id)

if st.session_state.get("last_book_view") != view_key:
    store.record_view(user_id, book_id)
    st.session_state["last_book_view"] = view_key

if st.button("← Back to Browse"):
    st.session_state.pop("last_book_view", None)
    st.switch_page("pages/1_Browse.py")

left, right = st.columns([1, 2])

with left:
    cover = store.path(book.cover_path) if book.cover_path else None

    if cover and cover.is_file():
        st.image(str(cover), width=250)
    else:
        st.info("Cover unavailable")

with right:
    st.header(book.title)
    st.subheader(book.author)

    st.write(f"**Category:** {book.category}")

    if book.pub_date:
        st.write(f"**Publication date:** {book.pub_date}")
        if book.pub_date_estimated:
            st.caption("Publication date is estimated.")
    else:
        st.write("**Publication date:** Unknown")

    st.write(f"**Price:** ${book.price:.2f}")

    if st.button("Add to cart", type="primary"):
        add_to_cart(book.book_id)
        st.success("Added to cart!")

st.divider()

st.subheader("Description")
st.write(book.description or "No description available.")

st.divider()

st.subheader("Ratings")

with st.form(f"rate_book_{book_id}", clear_on_submit=True):
    stars = st.selectbox("Stars", (1, 2, 3, 4, 5), index=4)
    comment_text = st.text_area("Comment (optional)")
    submitted = st.form_submit_button("Submit rating")

if submitted:
    try:
        comment_status, customer = catalog.rate_book(book, user_id, stars, comment_text)
    except StoreError as error:
        st.error(str(error))
    else:
        feedback = "Rating saved."
        if comment_status == BLOCKED:
            feedback += " Your comment was blocked."
            if customer is not None:
                if customer.is_suspended():
                    feedback += " Your account has been suspended."
                elif user is not None and user.role == VC and customer.role == RC:
                    feedback += " Your VIP membership has ended."
                else:
                    plural = "" if customer.warnings == 1 else "s"
                    feedback += (
                        f" Your account now has {customer.warnings} warning{plural}."
                    )
        st.session_state["rating_feedback"] = (book_id, feedback, comment_status)
        st.rerun()

feedback = st.session_state.pop("rating_feedback", None)
if feedback and feedback[0] == book_id:
    if feedback[2] == BLOCKED:
        st.warning(feedback[1])
    else:
        st.success(feedback[1])

ratings = store.load_ratings(book.book_id)

if ratings:
    weights = [
        config.PURCHASER_WEIGHT if rating.is_purchaser else 1 for rating in ratings
    ]

    average = sum(
        rating.stars * weight for rating, weight in zip(ratings, weights)
    ) / sum(weights)

    st.metric("Average rating", f"{average:.1f}/5")
    st.caption(f"{len(ratings)} ratings")
else:
    st.info("This book has not been rated yet.")

st.divider()

st.subheader("Customer Comments")

comments = store.load_comments(book.book_id)

if not comments:
    st.info("No comments yet.")
else:
    for comment in comments:
        with st.container(border=True):
            author = store.get_user(comment.user_id)
            st.markdown(f"**{author.name if author else 'Visitor'}**")
            st.text(comment.text)
            st.caption(str(comment.time))
