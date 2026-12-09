"""SuperUser reports for book-order recommendations and store finances."""

from __future__ import annotations

import streamlit as st

from core import account_rules
from core.session import require_role
from core.store import Store, StoreError


def _book_rows(books, book_ids: list[str]) -> list[dict[str, str]]:
    """Resolve saved book ids into readable rows for the report."""
    books_by_id = {book.book_id: book for book in books}
    rows = []

    for book_id in book_ids:
        book = books_by_id.get(book_id)
        if book is None:
            rows.append(
                {
                    "Title": "Book no longer in catalogue",
                    "Author": "—",
                    "Category": "—",
                    "Book ID": book_id,
                }
            )
        else:
            rows.append(
                {
                    "Title": book.title,
                    "Author": book.author,
                    "Category": book.category,
                    "Book ID": book.book_id,
                }
            )
    return rows


def _show_book_list(title: str, rows: list[dict[str, str]], empty_message: str) -> None:
    st.subheader(title)
    if rows:
        st.dataframe(rows, hide_index=True, use_container_width=True)
    else:
        st.info(empty_message)


def main() -> None:
    st.set_page_config(page_title="Reports | Smart Bookstore", page_icon="📊")
    require_role("SU")

    st.title("SuperUser Reports")
    st.caption(
        "Review books flagged by customer ratings and the bookstore's financial totals."
    )

    store = Store()

    try:
        books = store.load("books")
        all_ratings = store.load_ratings()

        # Recalculate from current ratings so the report is not dependent on
        # previously saved lists being up to date.
        no_order_ids: list[str] = []
        to_order_ids: list[str] = []

        for book in books:
            book_ratings = [r for r in all_ratings if r.book_id == book.book_id]
            classification = account_rules.classify_book(book_ratings)
            if classification == account_rules.NO_ORDER:
                no_order_ids.append(book.book_id)
            elif classification == account_rules.TO_ORDER:
                to_order_ids.append(book.book_id)

        with store.locked():
            store.load("orders")  # An unreadable order history invalidates the summary.
            finance = store.load("finance")

    except StoreError as error:
        st.error(f"Could not load the reports: {error}")
        st.stop()

    st.header("Book-order lists")
    st.caption(
        "A book is listed only after it has more than 3 ratings. "
        "A weighted average below 2 places it on the no-order list; "
        "a weighted average above 4 places it on the to-order list."
    )

    left, right = st.columns(2)
    with left:
        _show_book_list(
            "No-order list",
            _book_rows(books, no_order_ids),
            "No books currently meet the no-order criteria.",
        )
    with right:
        _show_book_list(
            "To-order list",
            _book_rows(books, to_order_ids),
            "No books currently meet the to-order criteria.",
        )

    st.divider()
    st.header("Financial summary")

    metric1, metric2, metric3 = st.columns(3)
    metric1.metric("Total sales", f"${float(finance.total_sales):,.2f}")
    metric2.metric("Number of orders", f"{int(finance.order_count):,}")
    metric3.metric("Fines collected", f"${float(finance.fines_collected):,.2f}")

    st.caption(
        "Financial figures come from the saved finance summary. "
        "If no purchases have been recorded, the totals will be zero."
    )


if __name__ == "__main__":
    main()
