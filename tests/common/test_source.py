import pytest

from microblogger.common.errors import FileMissingError, ValidationError
from microblogger.common.source import html_to_text, read_source


def test_reads_plain_text_as_utf8(tmp_path):
    """Checks that a .txt source is read as UTF-8, so accented characters survive (SG-2).

    Expected: the text is returned exactly as written.
    If it fails: read_source() uses the wrong encoding for .txt files.
    """
    path = tmp_path / "book.txt"
    path.write_text("Déjà vu, once more.", encoding="utf-8")
    assert read_source(path) == "Déjà vu, once more."


def test_reads_epub_text_in_reading_order_without_markup(epub_source):
    """Checks that an EPUB is read chapter by chapter in spine order, with no HTML left and the
    book title (which is metadata) excluded.

    Setup: the EPUB fixture (built in conftest.py) has two chapters.
    Expected: the paragraphs appear in order, no "<" characters, and "Test Book" is absent.
    If it fails: read_source() reads the wrong items, sorts them differently, or the HTML
    stripping in html_to_text() lets markup through.
    """
    text = read_source(epub_source)

    first = text.index("First paragraph of the first chapter.")
    second = text.index("Second paragraph.")
    chapter_two = text.index("Chapter Two")
    last = text.index("Only paragraph of chapter two.")
    assert first < second < chapter_two < last
    assert "<" not in text
    assert "Test Book" not in text  # the title lives in the metadata, not the reading order


def test_html_to_text_skips_scripts_and_keeps_blocks_apart():
    """Checks the HTML-to-text step: script and head content are dropped, and each paragraph
    stays on its own line.

    Expected: "One\\nTwo" (the script's text and the title do not appear).
    If it fails: _TextExtractor skips the wrong tags, or block tags no longer add line breaks.
    """
    markup = (
        "<html><head><title>x</title></head><body>"
        "<script>bad()</script><p>One</p><p>Two</p></body></html>"
    )
    assert html_to_text(markup) == "One\nTwo"


def test_unsupported_format_is_rejected(tmp_path):
    """Checks that a PDF source is refused with a clear message (ERR-1).

    Expected: ValidationError saying "unsupported source format".
    If it fails: read_source() accepts a format outside SUPPORTED_SOURCE_SUFFIXES.
    """
    path = tmp_path / "book.pdf"
    path.write_bytes(b"%PDF")
    with pytest.raises(ValidationError, match="unsupported source format"):
        read_source(path)


def test_missing_source_names_the_path(tmp_path):
    """Checks that a missing source document is reported with its file name (ERR-2).

    Expected: FileMissingError mentioning book.txt.
    If it fails: read_source() no longer checks that the file exists before reading.
    """
    with pytest.raises(FileMissingError, match="book.txt"):
        read_source(tmp_path / "book.txt")


def test_broken_epub_is_a_validation_error(tmp_path):
    """Checks that a damaged EPUB (not a zip file) gives a readable error, not a crash.

    Expected: ValidationError saying "cannot read EPUB".
    If it fails: _read_epub() lets the ebooklib exception escape unwrapped.
    """
    path = tmp_path / "broken.epub"
    path.write_bytes(b"not a zip archive")
    with pytest.raises(ValidationError, match="cannot read EPUB"):
        read_source(path)
