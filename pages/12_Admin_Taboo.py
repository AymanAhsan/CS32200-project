"""SuperUser page for maintaining the Smart Bookstore taboo-word list."""

from __future__ import annotations

import streamlit as st

from core import models as m
from core.store import Store, StoreError
from core.session import require_role


def _normalise_words(raw_text: str) -> tuple[set[str], int]:
    """Return unique, lowercase words and the number of duplicate entries."""
    words: set[str] = set()
    duplicates = 0

    for line in raw_text.splitlines():
        word = line.strip().lower()
        if not word:
            continue
        if any(character.isspace() for character in word):
            raise ValueError(
                f"Use one taboo word per line. Invalid entry: {word!r}"
            )
        if word in words:
            duplicates += 1
        words.add(word)

    return words, duplicates


def main() -> None:
    st.set_page_config(page_title="Taboo Words | Smart Bookstore", page_icon="📚")
    require_role("SU")

    st.title("Taboo Word List")
    st.caption(
        "Maintain the words checked by the comment-moderation system. "
    )

    store = Store()

    try:
        taboo = store.load_taboo()
    except StoreError as error:
        st.error(str(error))
        st.stop()

    current_words = sorted(taboo.words)
    st.metric("Words currently in the list", len(current_words))

    with st.form("taboo_words_form"):
        edited_words = st.text_area(
            "Taboo words (one word per line)",
            value="\n".join(current_words),
            height=280,
            help=(
                "Add a word on a new line, edit an existing word, "
                "or delete a line to remove a word."
            ),
        )
        submitted = st.form_submit_button("Save taboo list", type="primary")

    if submitted:
        try:
            words, duplicate_count = _normalise_words(edited_words)
            store.save_taboo(m.TabooList(words))
        except ValueError as error:
            st.error(str(error))
        except StoreError as error:
            st.error(f"Could not save the taboo list: {error}")
        else:
            st.success(f"Taboo list saved. {len(words)} unique word(s) stored.")
            if duplicate_count:
                st.info(
                    f"Ignored {duplicate_count} duplicate entr"
                    f"{'y' if duplicate_count == 1 else 'ies'}."
                )
            current_words = sorted(words)

    with st.expander("Current saved words"):
        if current_words:
            st.write(", ".join(current_words))
        else:
            st.info("The taboo list is currently empty.")


if __name__ == "__main__":
    main()
