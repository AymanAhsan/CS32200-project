"""Creative Read Aloud page for the Smart Bookstore."""

import tempfile
from pathlib import Path

import streamlit as st

from core.store import Store, StoreError
from core.read_aloud import (
    get_book_text,
    clean_book_text,
    identify_chapters,
    generate_chapter_audio,
)


def main() -> None:
    st.title("Creative Read Aloud")
    st.write("Choose a book and listen to it chapter by chapter.")

    store = Store()

    # Get books from the bookstore catalogue.
    books = store.popular_books()

    if not books:
        st.info("There are no books available.")
        return

    book_lookup = {book.book_id: book for book in books}

    selected_book_id = st.selectbox(
        "Choose a book",
        options=list(book_lookup.keys()),
        format_func=lambda book_id: (
            f"{book_lookup[book_id].title} — "
            f"{book_lookup[book_id].author}"
        ),
    )

    selected_book = book_lookup[selected_book_id]

    st.subheader(selected_book.title)
    st.caption(f"By {selected_book.author}")

    # Retrieve and identify the book's chapters.
    try:
        text = get_book_text(store, selected_book_id)
        cleaned_text = clean_book_text(text)
        chapters = identify_chapters(cleaned_text)

    except (StoreError, ValueError) as error:
        st.error(str(error))
        return

    if not chapters:
        st.warning("No chapters could be identified in this book.")
        return

    st.success(f"{len(chapters)} chapters available.")

    # Let the reader select a chapter.
    chapter_index = st.selectbox(
        "Choose a chapter",
        options=range(len(chapters)),
        format_func=lambda index: chapters[index]["heading"],
    )

    selected_chapter = chapters[chapter_index]

    # Let the reader adjust narration speed.
    speed = st.select_slider(
        "Narration speed",
        options=[130, 150, 170, 190, 210],
        value=170,
        format_func=lambda value: f"{value} words/min",
    )

    st.caption("Voice: Aria (English - United States)")

    audio_selection = (
        selected_book_id,
        selected_chapter["number"],
        speed,
    )

    # Generate MP3 audio when requested.
    if st.button("Generate narration", type="primary"):
        with st.spinner("Generating chapter narration..."):
            try:
                with tempfile.TemporaryDirectory() as temp_dir:
                    mp3_path = Path(temp_dir) / "chapter.mp3"

                    generate_chapter_audio(
                        selected_chapter,
                        str(mp3_path),
                        voice="en-US-AriaNeural",
                        rate=speed,
                    )

                    audio_bytes = mp3_path.read_bytes()

                st.session_state["read_aloud_audio"] = audio_bytes
                st.session_state["read_aloud_selection"] = audio_selection

                st.success("Narration is ready.")

            except (RuntimeError, ValueError, OSError) as error:
                st.error(f"Could not generate narration: {error}")

    # Display the audio player if the selected settings match the audio.
    saved_selection = st.session_state.get("read_aloud_selection")

    if (
        saved_selection == audio_selection
        and "read_aloud_audio" in st.session_state
    ):
        st.subheader("Chapter playback")

        st.audio(
            st.session_state["read_aloud_audio"],
            format="audio/mp3",
        )

        st.caption(
            "Use the audio player's controls to play, pause, or stop playback."
        )


if __name__ == "__main__":
    main()
