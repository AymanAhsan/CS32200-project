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
    """Remove Project Gutenberg's introductory and closing material."""

    start_marker = "*** START OF THE PROJECT GUTENBERG"
    end_marker = "*** END OF THE PROJECT GUTENBERG"

    # Find the beginning of the actual book.
    start = text.find(start_marker)

    if start != -1:
        start = text.find("\n", start)
        if start != -1:
            text = text[start + 1:]

    # Find the end of the actual book.
    end = text.find(end_marker)

    if end != -1:
        text = text[:end]

    return text.strip()




def identify_sections(text: str) -> list[dict]:
    """Identify the main divisions of a book."""

    patterns = [
        (
            "Chapter",
            re.compile(
                r"^[ \t]*CHAPTER\s+"
                r"(?:[IVXLCDM]+|\d+|ONE|TWO|THREE|FOUR|FIVE|"
                r"SIX|SEVEN|EIGHT|NINE|TEN|ELEVEN|TWELVE)"
                r"(?:[.:]?[ \t]+.*)?[ \t]*$",
                re.IGNORECASE | re.MULTILINE,
            ),
        ),
        (
            "Act",
            re.compile(
                r"^[ \t]*ACT\s+(?:[IVXLCDM]+|\d+)\.?[ \t]*$",
                re.IGNORECASE | re.MULTILINE,
            ),
        ),
        (
            "Part",
            re.compile(
                r"^[ \t]*PART\s+(?:[IVXLCDM]+|\d+|[A-Z]+)"
                r"(?:[.:]?[ \t]+.*)?[ \t]*$",
                re.IGNORECASE | re.MULTILINE,
            ),
        ),
        (
            "Book",
            re.compile(
                r"^[ \t]*BOOK\s+(?:[IVXLCDM]+|\d+|[A-Z]+)"
                r"(?:[.:]?[ \t]+.*)?[ \t]*$",
                re.IGNORECASE | re.MULTILINE,
            ),
        ),
        (
            "Canto",
            re.compile(
                r"^[ \t]*CANTO\s+(?:[IVXLCDM]+|\d+)"
                r"(?:[.:]?[ \t]+.*)?[ \t]*$",
                re.IGNORECASE | re.MULTILINE,
            ),
        ),
        (
            "Section",
            re.compile(
                r"^[ \t]*SECTION\s+(?:[IVXLCDM]+|\d+)"
                r"(?:[.:]?[ \t]+.*)?[ \t]*$",
                re.IGNORECASE | re.MULTILINE,
            ),
        ),
        (
            "Story",
            re.compile(
                r"^[ \t]*([IVXLCDM]+)\.\s+"
                r"([A-Z][A-Z0-9 ,:;’'!?()\-—.]*[A-Z])[ \t]*$",
                re.MULTILINE,
            ),
        ),
    ]

    for section_type, pattern in patterns:
        matches = list(pattern.finditer(text))

        if not matches:
            continue

        # If the first heading also appears in the table of contents,
        # start at its last occurrence rather than the contents entry.
        first_heading = matches[0].group().strip().casefold()

        repeated = [
            match for match in matches
            if match.group().strip().casefold() == first_heading
        ]

        if len(repeated) > 1:
            last_first_heading = repeated[-1]
            matches = [
                match for match in matches
                if match.start() >= last_first_heading.start()
            ]

        sections = []

        for index, match in enumerate(matches):
            start = match.start()
            end = (
                matches[index + 1].start()
                if index + 1 < len(matches)
                else len(text)
            )

            heading = match.group().strip()

            sections.append({
                "number": index + 1,
                "heading": heading,
                "text": text[start:end].strip(),
                "type": section_type,
            })

        # Avoid returning a contents page as the entire book.
        if sections:
            return sections

    # Some works have no formal divisions.
    # Make the complete book available as one reading section.
    return [{
        "number": 1,
        "heading": "Complete text",
        "text": text.strip(),
        "type": "Complete work",
    }]


def identify_chapters(text: str) -> list[dict]:
    """Compatibility wrapper for the existing Read Aloud page."""
    return identify_sections(text)


def prepare_chapter_for_narration(chapter: dict) -> str:
    """Clean formatting that can cause unnatural pauses in narration."""

    text = chapter["text"]

    # Remove the chapter or story heading.
    lines = text.splitlines()

    if (
        lines
        and lines[0].strip().casefold()
        == chapter["heading"].strip().casefold()
    ):
        text = "\n".join(lines[1:])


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
