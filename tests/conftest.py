"""Shared pytest fixtures.

- project_dir: a copy of the sample project, so tests never change the fixture.
- epub_source: a small EPUB built in the test (no copyrighted text, fast to create).
"""

import shutil
from pathlib import Path

import pytest
from ebooklib import epub

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PROJECT = REPO_ROOT / "test_data" / "the_gift_of_the_magi"


@pytest.fixture
def project_dir(tmp_path: Path) -> Path:
    destination = tmp_path / "the_gift_of_the_magi"
    shutil.copytree(SAMPLE_PROJECT, destination)
    return destination


@pytest.fixture
def epub_source(tmp_path: Path) -> Path:
    book = epub.EpubBook()
    book.set_identifier("microblogger-test-book")
    book.set_title("Test Book")
    book.set_language("en")

    chapters = [
        epub.EpubHtml(title="Chapter One", file_name="chapter1.xhtml", lang="en"),
        epub.EpubHtml(title="Chapter Two", file_name="chapter2.xhtml", lang="en"),
    ]
    chapters[0].content = (
        "<html><head><title>Chapter One</title></head><body>"
        "<p>First paragraph of the first chapter.</p>"
        "<p>Second paragraph.</p></body></html>"
    )
    chapters[1].content = (
        "<html><head><title>Chapter Two</title></head><body>"
        "<h1>Chapter Two</h1><p>Only paragraph of chapter two.</p></body></html>"
    )
    for chapter in chapters:
        book.add_item(chapter)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.toc = tuple(chapters)
    book.spine = ["nav", *chapters]

    path = tmp_path / "test-book.epub"
    epub.write_epub(str(path), book)
    return path
