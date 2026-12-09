
"""Retrieve and cache book text for the Creative Read Aloud feature."""

from __future__ import annotations

import re
import asyncio

from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from core.store import Store, StoreError


GUTENBERG_URL = "https://www.gutenberg.org/ebooks/{ebook_id}.txt.utf-8"
DOWNLOAD_TIMEOUT = 30


def get_book_text(store: Store, book_id: str) -> str:
    """Return a book's full text, downloading and caching it if necessary."""

    # Confirm that the book exists in our bookstore.
    book = store.get_book(book_id)
    if book is None:
        raise StoreError("Book not found")

    # Check the local cache first.
    saved_text = store.load_book_text(book_id)
    if saved_text is not None:
        return saved_text

    # This retrieval method currently supports Project Gutenberg books.
    match = re.fullmatch(r"gb(\d+)", book_id)
    if match is None:
        raise StoreError(
            "This book does not have a supported Project Gutenberg ID"
        )

    ebook_id = match.group(1)
    url = GUTENBERG_URL.format(ebook_id=ebook_id)

    request = Request(
        url,
        headers={"User-Agent": "SmartBookstore/1.0"},
    )

    try:
        with urlopen(request, timeout=DOWNLOAD_TIMEOUT) as response:
            raw_text = response.read()

    except HTTPError as error:
        if error.code == 404:
            raise StoreError(
                "The book's text could not be found on Project Gutenberg"
            ) from error
        raise StoreError(
            f"Project Gutenberg returned an error ({error.code})"
        ) from error

    except (URLError, TimeoutError, OSError) as error:
        raise StoreError(
            "Could not connect to Project Gutenberg. Please try again."
        ) from error

    try:
        text = raw_text.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise StoreError("The retrieved book text is not valid UTF-8") from error

    # Reject error pages or unexpected HTML responses.
    if not text.strip() or "<html" in text[:1000].lower():
        raise StoreError("Project Gutenberg did not return valid book text")

    # Normalize line endings.
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()

    # Cache the downloaded text using Store.
    store.save_book_text(book_id, text)

    return text


def clean_book_text(text: str) -> str:
    """Remove Project Gutenberg boilerplate while preserving the book text."""

    start_pattern = re.compile(
        r"\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*",
        re.IGNORECASE
    )

    end_pattern = re.compile(
        r"\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*",
        re.IGNORECASE
    )

    start_match = start_pattern.search(text)

    if start_match is None:
        raise ValueError("Project Gutenberg start marker was not found.")

    end_match = end_pattern.search(text, start_match.end())

    if end_match is None:
        raise ValueError("Project Gutenberg end marker was not found.")

    # Keep everything between the two markers.
    cleaned_text = text[start_match.end():end_match.start()]

    return cleaned_text.strip()


def identify_chapters(text: str) -> list[dict]:
    """Identify chapter headings and split the text into chapters."""

    pattern = re.compile(
        r"^\s*CHAPTER\s+([IVXLCDM]+|\d+)\.?\s*\]?\s*$",
        re.IGNORECASE | re.MULTILINE
    )

    matches = list(pattern.finditer(text))

    if not matches:
        raise ValueError("No chapter headings were found.")

    chapters = []

    for index, match in enumerate(matches):
        start = match.start()

        if index + 1 < len(matches):
            end = matches[index + 1].start()
        else:
            end = len(text)

        chapter_text = text[start:end].strip()

        chapters.append({
            "number": index + 1,
            "heading": match.group().strip().rstrip("]"),
            "text": chapter_text,
        })

    return chapters



def prepare_chapter_for_narration(chapter: dict) -> str:
    """Clean formatting that can cause unnatural pauses in narration."""

    text = chapter["text"]

    # Remove the chapter heading.
    text = re.sub(
        r"^\s*CHAPTER\s+[IVXLCDM0-9]+\.?\s*\]?\s*",
        "",
        text,
        count=1,
        flags=re.IGNORECASE,
    )

    # Remove Gutenberg illustration descriptions.
    text = re.sub(
        r"\[Illustration:.*?\]",
        "",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    # Remove standalone illustration markers.
    text = re.sub(
        r"^\s*\[Illustration\]\s*$",
        "",
        text,
        flags=re.IGNORECASE | re.MULTILINE,
    )

    # Remove leftover standalone closing brackets.
    text = re.sub(
        r"^\s*\]\s*$",
        "",
        text,
        flags=re.MULTILINE,
    )

    # Join lines that were broken by book formatting.
    text = re.sub(r"(?<![.!?;:])\n(?!\s*\n)", " ", text)

    # Normalize paragraph breaks.
    text = re.sub(r"\n\s*\n+", "\n\n", text)

    # Remove excessive spaces and tabs.
    text = re.sub(r"[ \t]+", " ", text)

    # Remove spaces before punctuation.
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)

    # Remove underscores used to mark italicized text in Gutenberg books.
    text = text.replace("_", "")

    return text.strip()


def generate_chapter_audio(
    chapter: dict,
    output_path: str,
    voice: str = "en-US-AriaNeural",
    rate: int = 170,
) -> None:
    """Generate spoken chapter audio using cross-platform Edge TTS."""

    import edge_tts

    narration_text = prepare_chapter_for_narration(chapter)

    if not narration_text:
        raise ValueError("There is no text available to narrate.")

    if rate <= 0:
        raise ValueError("Speaking rate must be positive.")

    # Convert the requested words-per-minute setting into
    # a percentage adjustment from the default speaking rate.
    percentage = round(((rate / 170) - 1) * 100)
    rate_setting = f"{percentage:+d}%"

    async def generate():
        communicate = edge_tts.Communicate(
            narration_text,
            voice,
            rate=rate_setting,
        )
        await communicate.save(output_path)

    try:
        asyncio.run(generate())

    except Exception as error:
        raise RuntimeError(
            f"Audio generation failed: {error}"
        ) from error

