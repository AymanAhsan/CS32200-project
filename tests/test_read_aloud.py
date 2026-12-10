"""Tests for local text retrieval, section parsing, and offline narration."""

import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from streamlit.testing.v1 import AppTest

from core import read_aloud
from core.store import Store

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
PAGE = DATA_DIR.parent / "pages" / "9_Read_Aloud.py"


def test_get_book_text_uses_bundled_cache(monkeypatch):
    download = Mock(side_effect=AssertionError("Cached text must work offline"))
    monkeypatch.setattr(read_aloud, "urlopen", download)
    store = Store(DATA_DIR)

    text = read_aloud.get_book_text(store, "gb1342")

    assert text == store.load_book_text("gb1342")
    chapters = read_aloud.identify_chapters(read_aloud.clean_book_text(text))
    assert len(chapters) == 61
    assert (
        "CHAPTER"
        not in read_aloud.prepare_chapter_for_narration(chapters[1])[:10].upper()
    )
    download.assert_not_called()


@pytest.mark.parametrize(
    ("book_id", "count", "first_heading", "first_passage"),
    [
        ("gb46", 5, "STAVE I:", "Marley was dead"),
        ("gb1514", 5, "ACT I", "Now, fair Hippolyta"),
        ("gb2542", 3, "ACT I", "Hide the Christmas Tree"),
        ("gb76", 43, "CHAPTER I.", "You don"),
        ("gb244", 14, "CHAPTER I.", "In the year 1878"),
        ("gb1080", 1, "Full text", "melancholy object"),
    ],
)
def test_identify_sections_in_bundled_books(
    book_id, count, first_heading, first_passage
):
    text = (DATA_DIR / "texts" / f"{book_id}.txt").read_text(encoding="utf-8")

    sections = read_aloud.identify_chapters(read_aloud.clean_book_text(text))

    assert len(sections) == count
    assert sections[0]["heading"].startswith(first_heading)
    assert sections[-1]["number"] == count
    narration = read_aloud.prepare_chapter_for_narration(sections[0])
    assert first_passage.casefold() in narration.casefold()
    if first_heading != "Full text":
        assert not narration.casefold().startswith(first_heading.casefold())


def test_generate_audio_with_local_engine(monkeypatch, tmp_path):
    output = tmp_path / "chapter.wav"
    executable = tmp_path / "espeak-ng"
    (tmp_path / "espeak-ng-data").mkdir()
    monkeypatch.setattr(read_aloud.shutil, "which", Mock(return_value=str(executable)))

    def synthesize(command, *, input, capture_output, check, timeout):
        assert command[0] == str(executable)
        assert f"--path={tmp_path}" in command
        assert "--stdin" in command
        assert command[command.index("-s") + 1] == "190"
        assert command[command.index("-w") + 1] == str(output)
        assert input == b"Read me aloud."
        assert capture_output and check and timeout > 0
        output.write_bytes(b"RIFF" + bytes(64))

    monkeypatch.setattr(read_aloud.subprocess, "run", synthesize)
    read_aloud.generate_chapter_audio(
        {"text": "Chapter I.\n\nRead me aloud."}, output, rate=190
    )

    assert output.read_bytes().startswith(b"RIFF")


@pytest.mark.parametrize("install_root", ["venv", "program_files"])
def test_finds_windows_engine_outside_path(monkeypatch, tmp_path, install_root):
    executable = tmp_path / install_root / "eSpeak NG" / "espeak-ng.exe"
    executable.parent.mkdir(parents=True)
    executable.touch()
    monkeypatch.setattr(read_aloud.shutil, "which", Mock(return_value=None))
    monkeypatch.setattr(read_aloud.sys, "platform", "win32")
    monkeypatch.setattr(read_aloud.sys, "prefix", str(tmp_path / "venv"))
    monkeypatch.setenv("ProgramW6432", str(tmp_path / "program_files"))

    assert read_aloud._find_espeak_ng() == str(executable)


def test_generate_audio_reports_missing_engine(monkeypatch, tmp_path):
    monkeypatch.setattr(read_aloud, "_find_espeak_ng", Mock(return_value=None))

    with pytest.raises(RuntimeError, match="Install eSpeak NG"):
        read_aloud.generate_chapter_audio(
            {"text": "Read me aloud."}, tmp_path / "out.wav"
        )


def test_generate_audio_reports_engine_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(read_aloud.shutil, "which", Mock(return_value="espeak-ng"))
    error = subprocess.CalledProcessError(1, ["espeak-ng"])
    monkeypatch.setattr(read_aloud.subprocess, "run", Mock(side_effect=error))

    with pytest.raises(RuntimeError, match="could not generate"):
        read_aloud.generate_chapter_audio(
            {"text": "Read me aloud."}, tmp_path / "out.wav"
        )


def test_read_aloud_replaces_audio_after_narrator_change(monkeypatch):
    book = Store(DATA_DIR).get_book("gb1342")
    monkeypatch.setattr(Store, "popular_books", lambda self: [book])
    monkeypatch.setattr(
        read_aloud,
        "get_book_text",
        lambda *_: (
            "*** START OF THE PROJECT GUTENBERG EBOOK ***\n"
            "Read me aloud.\n*** END OF THE PROJECT GUTENBERG EBOOK ***"
        ),
    )
    synthesize = Mock(
        side_effect=lambda text, output, *_: output.write_bytes(b"RIFF" + bytes(64))
    )
    monkeypatch.setattr(read_aloud, "_generate_kokoro_audio", synthesize)

    app = AppTest.from_file(str(PAGE)).run()
    assert app.selectbox[2].value == "heart"
    app.button[0].click().run()
    assert app.get("audio")

    app.selectbox[2].select("emma").run()
    assert not app.get("audio")
    app.select_slider[0].set_value(190).run()
    app.button[0].click().run()

    assert not app.exception
    assert app.get("audio")
    assert synthesize.call_args.args[2:] == (190, 21, "gb")
