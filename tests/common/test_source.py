import pytest

from microblogger.common.errors import FileMissingError, ValidationError
from microblogger.common.source import html_to_text, read_source


def test_reads_plain_text_as_utf8(tmp_path):
    path = tmp_path / "book.txt"
    path.write_text("Déjà vu, once more.", encoding="utf-8")
    assert read_source(path) == "Déjà vu, once more."


def test_reads_epub_text_in_reading_order_without_markup(epub_source):
    text = read_source(epub_source)

    first = text.index("First paragraph of the first chapter.")
    second = text.index("Second paragraph.")
    chapter_two = text.index("Chapter Two")
    last = text.index("Only paragraph of chapter two.")
    assert first < second < chapter_two < last
    assert "<" not in text
    assert "Test Book" not in text  # the title lives in the metadata, not the reading order


def test_html_to_text_skips_scripts_and_keeps_blocks_apart():
    markup = "<html><head><title>x</title></head><body><script>bad()</script><p>One</p><p>Two</p></body></html>"
    assert html_to_text(markup) == "One\nTwo"


def test_unsupported_format_is_rejected(tmp_path):
    path = tmp_path / "book.pdf"
    path.write_bytes(b"%PDF")
    with pytest.raises(ValidationError, match="unsupported source format"):
        read_source(path)


def test_missing_source_names_the_path(tmp_path):
    with pytest.raises(FileMissingError, match="book.txt"):
        read_source(tmp_path / "book.txt")


def test_broken_epub_is_a_validation_error(tmp_path):
    path = tmp_path / "broken.epub"
    path.write_bytes(b"not a zip archive")
    with pytest.raises(ValidationError, match="cannot read EPUB"):
        read_source(path)
