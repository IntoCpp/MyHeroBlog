"""Read the Source Document as plain text (requirements §5.3, design §5.5).

Supported formats: plain text (.txt, UTF-8) and EPUB (.epub). For EPUB, the text of the
content documents is taken in reading order (spine), with markup removed. The EPUB is the
source; no extracted copy is written anywhere.
"""

from html.parser import HTMLParser
from pathlib import Path

from ebooklib import ITEM_DOCUMENT, ITEM_NAVIGATION, epub

from microblogger.common.errors import FileMissingError, ValidationError
from microblogger.common.models import SUPPORTED_SOURCE_SUFFIXES

_BLOCK_TAGS = {
    "p", "div", "br", "li", "tr", "section", "article",
    "h1", "h2", "h3", "h4", "h5", "h6",
}
_SKIPPED_TAGS = {"head", "script", "style"}


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED_TAGS and self._skip_depth:
            self._skip_depth -= 1
        elif tag in _BLOCK_TAGS:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self._parts.append(data)

    def text(self) -> str:
        lines = (" ".join(line.split()) for line in "".join(self._parts).splitlines())
        return "\n".join(line for line in lines if line)


def html_to_text(markup: str) -> str:
    """Return the readable text of an HTML/XHTML fragment, one block per line."""
    extractor = _TextExtractor()
    extractor.feed(markup)
    extractor.close()
    return extractor.text()


def _is_reading_content(item: epub.EpubItem) -> bool:
    """True for chapter text. The navigation document (table of contents) is excluded."""
    if isinstance(item, epub.EpubNav) or item.get_type() == ITEM_NAVIGATION:
        return False
    if "nav" in (getattr(item, "properties", None) or []):
        return False
    return item.get_type() == ITEM_DOCUMENT


def _read_epub(path: Path) -> str:
    try:
        book = epub.read_epub(str(path))
    except Exception as exc:  # ebooklib raises several unrelated types for bad archives
        raise ValidationError(f"{path.name}: cannot read EPUB: {exc}") from exc

    chapters: list[str] = []
    for idref, _linear in book.spine:
        item = book.get_item_with_id(idref)
        if item is None or not _is_reading_content(item):
            continue
        markup = item.get_content().decode("utf-8", errors="replace")
        text = html_to_text(markup)
        if text:
            chapters.append(text)

    if not chapters:
        raise ValidationError(f"{path.name}: no readable text found in the EPUB")
    return "\n\n".join(chapters)


def read_source(path: str | Path) -> str:
    """Return the plain text of a Source Document. Other formats are rejected (ERR-1)."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SOURCE_SUFFIXES:
        supported = " or ".join(SUPPORTED_SOURCE_SUFFIXES)
        raise ValidationError(f"{path.name}: unsupported source format; expected {supported}")
    if not path.is_file():
        raise FileMissingError(f"source document not found: {path}")
    if suffix == ".epub":
        return _read_epub(path)
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError(f"{path.name}: not valid UTF-8 text: {exc}") from exc
