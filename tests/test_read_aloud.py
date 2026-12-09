
"""Test the Creative Read Aloud text retrieval and chapter identification."""

from core.store import Store, StoreError
from core.read_aloud import (
    get_book_text,
    clean_book_text,
    identify_chapters,
    prepare_chapter_for_narration,
)


def main():
    store = Store()
    book_id = "gb1342"

    try:
        # TEST 1: Check that the book exists in the catalog.
        book = store.get_book(book_id)

        if book is None:
            print("FAILED: Book not found in the bookstore catalog.")
            return

        print("TEST 1 PASSED: Book found.")
        print("Title:", book.title)
        print("Author:", book.author)

        # TEST 2: Retrieve the book text.
        text = get_book_text(store, book_id)

        if not text.strip():
            print("FAILED: Retrieved text is empty.")
            return

        print("\nTEST 2 PASSED: Text retrieved.")
        print("Character count:", len(text))

        # TEST 3: Check that the text was saved.
        saved_text = store.load_book_text(book_id)

        if saved_text != text:
            print("FAILED: Saved text does not match retrieved text.")
            return

        print("\nTEST 3 PASSED: Text saved and loaded correctly.")

        # TEST 4: Clean Gutenberg header and footer.
        cleaned_text = clean_book_text(text)

        if not cleaned_text.strip():
            print("FAILED: Cleaned text is empty.")
            return

        print("\nTEST 4 PASSED: Book text cleaned.")
        print("Original characters:", len(text))
        print("Cleaned characters:", len(cleaned_text))

        print("\nBeginning of cleaned text:")
        print(cleaned_text[:500])

        # TEST 5: Identify and split chapters.
        chapters = identify_chapters(cleaned_text)

        if not chapters:
            print("\nFAILED: No chapters were identified.")
            return

        print("\nTEST 5 PASSED: Chapter identification completed.")
        print("Chapters found:", len(chapters))

        # Display the first five chapters.
        print("\nFIRST FIVE CHAPTERS")

        for chapter in chapters[:5]:
            print("\n------------------------------")
            print("Chapter number:", chapter["number"])
            print("Heading:", chapter["heading"])
            print("Text preview:")
            print(chapter["text"][:200])

        # TEST 6: Prepare Chapter I for narration.
        first_chapter = chapters[0]
        narration_text = prepare_chapter_for_narration(first_chapter)

        print("\nTEST 6: CHAPTER PREPARATION")
        print("Chapter:", first_chapter["heading"])
        print("Narration character count:", len(narration_text))

        print("\nNarration preview:")
        print(narration_text[:1000])

        print("\nALL TESTS PASSED!")

    except StoreError as error:
        print("\nTEST FAILED:", error)

    except ValueError as error:
        print("\nTEST FAILED:", error)


if __name__ == "__main__":
    main()



'''

from core.store import Store, StoreError
from core.read_aloud import (
    get_book_text,
    clean_book_text,
    identify_chapters,
    prepare_chapter_for_narration,
    generate_chapter_audio,
)


def main():
    store = Store()
    book_id = "gb1342"

    try:
        # TEST 1: Check that the book exists in the catalog.
        book = store.get_book(book_id)

        if book is None:
            print("FAILED: Book not found in the bookstore catalog.")
            return

        print("TEST 1 PASSED: Book found.")
        print("Title:", book.title)
        print("Author:", book.author)

        # TEST 2: Retrieve the book text.
        text = get_book_text(store, book_id)

        if not text.strip():
            print("FAILED: Retrieved text is empty.")
            return

        print("\nTEST 2 PASSED: Text retrieved.")
        print("Character count:", len(text))

        # TEST 3: Check that the text was saved.
        saved_text = store.load_book_text(book_id)

        if saved_text != text:
            print("FAILED: Saved text does not match retrieved text.")
            return

        print("\nTEST 3 PASSED: Text saved and loaded correctly.")

        # TEST 4: Clean Gutenberg header and footer.
        cleaned_text = clean_book_text(text)

        if not cleaned_text.strip():
            print("FAILED: Cleaned text is empty.")
            return

        print("\nTEST 4 PASSED: Book text cleaned.")
        print("Original characters:", len(text))
        print("Cleaned characters:", len(cleaned_text))

        print("\nBeginning of cleaned text:")
        print(cleaned_text[:500])

        # TEST 5: Identify and split chapters.
        chapters = identify_chapters(cleaned_text)
        
        # Investigate why Chapter I was not detected.
        opening = "It is a truth universally acknowledged"

        position = cleaned_text.find(opening)
        print("\nCHAPTER I INVESTIGATION")

        if position != -1:
            print("Opening sentence found at:", position)
            print("\nText immediately before the opening sentence:")
            print(cleaned_text[max(0, position - 500):position + 300])
        else:
            print("Opening sentence was not found.")
        
        if not chapters:
            print("\nFAILED: No chapters were identified.")
            return

        print("\nTEST 5 PASSED: Chapter identification completed.")
        print("Chapters found:", len(chapters))

        # Display the first five chapters.
        print("\nFIRST FIVE CHAPTERS")

        for chapter in chapters[:5]:
            print("\n------------------------------")
            print("Chapter number:", chapter["number"])
            print("Heading:", chapter["heading"])
            print("Text preview:")
            print(chapter["text"][:200])

        print("\nALL TESTS PASSED!")

        # TEST 6: Prepare Chapter I for narration.
        first_chapter = chapters[0]
        narration_text = prepare_chapter_for_narration(first_chapter)

        print("\nTEST 6: CHAPTER PREPARATION")
        print("Chapter:", first_chapter["heading"])
        print("Narration character count:", len(narration_text))

        print("\nNarration preview:")
        print(narration_text[:1000])

        # TEST 7: Generate Chapter I audio.
        print("\nTEST 7: AUDIO GENERATION")

        output_path = "chapter_1.mp3"

        generate_chapter_audio(first_chapter, output_path)

        print("TEST 7 PASSED: Audio generated.")
        print("Saved audio to:", output_path)

    except StoreError as error:
        print("\nTEST FAILED:", error)

    except ValueError as error:
        print("\nTEST FAILED:", error)


if __name__ == "__main__":
    main()

'''