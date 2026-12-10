"""Creative Read Aloud page for the Smart Bookstore."""

import tempfile
from pathlib import Path

import streamlit as st

from core.read_aloud import (
    BASIC_NARRATOR,
    DEFAULT_NARRATION_RATE,
    DEFAULT_NARRATOR,
    NARRATORS,
    clean_book_text,
    generate_chapter_audio,
    get_book_text,
    identify_chapters,
)
from core.store import Store, StoreError


def main() -> None:
    st.title("Creative Read Aloud")
    st.write("Choose a book and listen to it section by section.")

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
            f"{book_lookup[book_id].title} — {book_lookup[book_id].author}"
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

    st.success(f"{len(chapters)} section(s) available.")

    # Let the reader select a chapter.
    chapter_index = st.selectbox(
        "Choose a section",
        options=range(len(chapters)),
        format_func=lambda index: f"{index + 1}. {chapters[index]['heading']}",
    )

    selected_chapter = chapters[chapter_index]

    voice_column, speed_column = st.columns(2)
    narrator = voice_column.selectbox(
        "Narrator",
        options=list(NARRATORS),
        index=list(NARRATORS).index(DEFAULT_NARRATOR),
        format_func=lambda voice: NARRATORS[voice][0],
    )
    speed = speed_column.select_slider(
        "Narration speed",
        options=[130, 150, 170, 190, 210],
        value=DEFAULT_NARRATION_RATE,
        format_func=lambda value: (
            f"{value} words/min"
            if narrator == BASIC_NARRATOR
            else f"{value / DEFAULT_NARRATION_RATE:.0%}"
        ),
        key="read_aloud_speed",
    )

    audio_selection = (
        selected_book_id,
        selected_chapter["number"],
        speed,
        narrator,
    )

    # Generate WAV audio when requested.
    if st.button("Generate narration", type="primary"):
        with st.spinner("Generating narration..."):
            try:
                with tempfile.TemporaryDirectory() as temp_dir:
                    wav_path = Path(temp_dir) / "narration.wav"

                    generate_chapter_audio(
                        selected_chapter,
                        wav_path,
                        rate=speed,
                        narrator=narrator,
                    )

                    audio_bytes = wav_path.read_bytes()

                st.session_state["read_aloud_audio"] = audio_bytes
                st.session_state["read_aloud_selection"] = audio_selection

                st.success("Narration is ready.")

            except (RuntimeError, ValueError, OSError) as error:
                st.error(f"Could not generate narration: {error}")

    # Display the audio player if the selected settings match the audio.
    saved_selection = st.session_state.get("read_aloud_selection")

    if saved_selection == audio_selection and "read_aloud_audio" in st.session_state:
        st.subheader("Narration playback")

        st.audio(
            st.session_state["read_aloud_audio"],
            format="audio/wav",
        )

        st.caption("Use the audio player to play, pause, or seek.")


if __name__ == "__main__":
    main()
