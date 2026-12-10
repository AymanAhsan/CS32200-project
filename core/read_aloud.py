"""Retrieve and cache book text for the Creative Read Aloud feature."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from itertools import pairwise
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from core.config import ROOT_DIR
from core.store import Store, StoreError

GUTENBERG_URL = "https://www.gutenberg.org/ebooks/{ebook_id}.txt.utf-8"
DOWNLOAD_TIMEOUT = 30
NARRATION_TIMEOUT = 120
DEFAULT_NARRATION_RATE = 170
DEFAULT_NARRATOR = "heart"
BASIC_NARRATOR = "espeak"
NARRATORS = {
    DEFAULT_NARRATOR: ("Heart (American English)", 3, "us"),
    "bella": ("Bella (American English)", 2, "us"),
    "michael": ("Michael (American English)", 16, "us"),
    "emma": ("Emma (British English)", 21, "gb"),
    "george": ("George (British English)", 26, "gb"),
    BASIC_NARRATOR: ("Basic (eSpeak NG)", None, "us"),
}
_KOKORO_DIR = ROOT_DIR / "models" / "kokoro-multi-lang-v1_0"
_SECTION_HEADING = re.compile(
    r"^[ \t]*(?P<kind>CHAPTER|ACT|STAVE)[ \t]+"
    r"(?P<number>[IVXLCDM]+|\d+|THE[ \t]+LAST)"
    r"(?:\.?[ \t]*\]?|[ \t]*:[^\n]+)[ \t]*$",
    re.IGNORECASE | re.MULTILINE,
)
_CONTENTS_HEADING = re.compile(
    r"^[ \t]*(?:TABLE OF )?CONTENTS\.?[ \t]*$", re.IGNORECASE | re.MULTILINE
)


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
        raise StoreError("This book does not have a supported Project Gutenberg ID")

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

    text = text.replace("\r\n", "\n").replace("\r", "\n")
    start_pattern = re.compile(
        r"\*\*\*\s*START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*",
        re.IGNORECASE,
    )

    end_pattern = re.compile(
        r"\*\*\*\s*END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK.*?\*\*\*", re.IGNORECASE
    )

    start_match = start_pattern.search(text)

    if start_match is None:
        raise ValueError("Project Gutenberg start marker was not found.")

    end_match = end_pattern.search(text, start_match.end())

    if end_match is None:
        raise ValueError("Project Gutenberg end marker was not found.")

    # Keep everything between the two markers.
    cleaned_text = text[start_match.end() : end_match.start()]

    return cleaned_text.strip()


def _remove_contents_entries(
    text: str, headings: list[re.Match[str]]
) -> list[re.Match[str]]:
    """Skip a compact heading sequence that repeats after a contents page."""
    if len(headings) < 2 or not _CONTENTS_HEADING.search(text, 0, headings[0].start()):
        return headings

    first_entry = text[headings[0].end() : headings[1].start()]
    if len(first_entry.split()) > 50:
        return headings

    keys = [
        (heading["kind"].casefold(), " ".join(heading["number"].casefold().split()))
        for heading in headings
    ]
    # A table of contents repeats at the start of the body. Compare the entire
    # prefix so chapter numbering that restarts in later parts stays intact.
    for index in range(1, len(headings) // 2 + 1):
        if keys[:index] != keys[index : 2 * index]:
            continue
        entries = [
            text[current.end() : following.start()]
            for current, following in pairwise(headings[:index])
        ]
        if all(len(entry.split()) <= 50 for entry in entries):
            return headings[index:]
    return headings


def identify_chapters(text: str) -> list[dict]:
    """Split a book into chapters, acts, or staves, or offer its full text."""
    text = text.strip()
    if not text:
        raise ValueError("There is no book text to narrate.")

    headings = _remove_contents_entries(text, list(_SECTION_HEADING.finditer(text)))
    if not headings:
        return [{"number": 1, "heading": "Full text", "text": text}]

    sections = []
    for index, heading in enumerate(headings):
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        sections.append(
            {
                "number": index + 1,
                "heading": heading.group().strip().rstrip("]"),
                "text": text[heading.start() : end].strip(),
            }
        )
    return sections


def prepare_chapter_for_narration(chapter: dict) -> str:
    """Clean formatting that can cause unnatural pauses in narration."""

    text = chapter["text"]

    heading = _SECTION_HEADING.match(text)
    if heading:
        text = text[heading.end() :].lstrip()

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


def _find_espeak_ng() -> str | None:
    executable = shutil.which("espeak-ng")
    if executable or sys.platform != "win32":
        return executable

    install_roots = [Path(sys.prefix)]
    for variable in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
        if folder := os.environ.get(variable):
            install_roots.append(Path(folder))

    for root in install_roots:
        candidate = root / "eSpeak NG" / "espeak-ng.exe"
        if candidate.is_file():
            return str(candidate)
    return None


def _generate_kokoro_audio(
    text: str, output_path: Path, rate: int, speaker: int, dialect: str
) -> None:
    try:
        import sherpa_onnx
        import soundfile
    except ImportError as error:
        raise RuntimeError(
            "Install the read-aloud dependencies from requirements.txt."
        ) from error

    model = _KOKORO_DIR / "model.onnx"
    voices = _KOKORO_DIR / "voices.bin"
    tokens = _KOKORO_DIR / "tokens.txt"
    phoneme_data = _KOKORO_DIR / "espeak-ng-data"
    lexicon = _KOKORO_DIR / f"lexicon-{dialect}-en.txt"
    if (
        not all(path.is_file() for path in (model, voices, tokens, lexicon))
        or not phoneme_data.is_dir()
    ):
        raise RuntimeError(
            "Install the Kokoro model using the Read Aloud setup in README.md."
        )

    config = sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(
            kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                model=str(model),
                voices=str(voices),
                tokens=str(tokens),
                lexicon=str(lexicon),
                data_dir=str(phoneme_data),
                lang="en-GB-x-rp" if dialect == "gb" else "en-us",
            ),
            num_threads=2,
        ),
        max_num_sentences=1,
    )
    if not config.validate():
        raise RuntimeError(
            "Kokoro could not load its model files. Check the Read Aloud setup."
        )

    engine = sherpa_onnx.OfflineTts(config)
    audio = engine.generate(text, sid=speaker, speed=rate / DEFAULT_NARRATION_RATE)
    if not len(audio.samples):
        raise RuntimeError("Kokoro did not produce playable audio.")
    soundfile.write(output_path, audio.samples, audio.sample_rate, subtype="PCM_16")


def _generate_espeak_audio(narration_text: str, output_path: Path, rate: int) -> None:
    executable = _find_espeak_ng()
    if executable is None:
        raise RuntimeError("Install eSpeak NG and make sure espeak-ng is on your PATH.")

    command = [executable]
    # The Windows MSI places the voice data next to the executable.
    data_parent = Path(executable).parent
    if (data_parent / "espeak-ng-data").is_dir():
        command.append(f"--path={data_parent}")
    command.extend(
        ["--stdin", "-b", "1", "-v", "en-us", "-s", str(rate), "-w", str(output_path)]
    )

    try:
        subprocess.run(
            command,
            input=narration_text.encode("utf-8"),
            capture_output=True,
            check=True,
            timeout=NARRATION_TIMEOUT,
        )
    except FileNotFoundError as error:
        raise RuntimeError(
            "Install eSpeak NG and make sure espeak-ng is on your PATH."
        ) from error
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(
            "The speech engine timed out. Try a shorter section."
        ) from error
    except subprocess.CalledProcessError as error:
        raise RuntimeError("eSpeak NG could not generate the narration.") from error


def generate_chapter_audio(
    chapter: dict,
    output_path: str | Path,
    rate: int = DEFAULT_NARRATION_RATE,
    *,
    narrator: str = BASIC_NARRATOR,
) -> None:
    """Write chapter narration to a WAV file using the selected local voice."""
    narration_text = prepare_chapter_for_narration(chapter)
    if not narration_text:
        raise ValueError("There is no text available to narrate.")
    if rate <= 0:
        raise ValueError("Speaking rate must be positive.")
    if narrator not in NARRATORS:
        raise ValueError("Choose an available narrator.")

    _, speaker, dialect = NARRATORS[narrator]
    output = Path(output_path)
    if speaker is None:
        _generate_espeak_audio(narration_text, output, rate)
    else:
        _generate_kokoro_audio(narration_text, output, rate, speaker, dialect)

    if not output.is_file() or output.stat().st_size <= 44:
        raise RuntimeError("The speech engine did not produce playable audio.")
