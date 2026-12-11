"""Cut the Source Document into parts (one part per mb-generate run).

A part is the source text from the current offset, at most max_chars long, cut at the last line
break inside that limit. In the text from common/source.py each line is one paragraph, and chapter
breaks are blank lines. If the text has no line break in reach, the cut is made at the limit.
Offsets are character positions in the text read by common/source.py, so they are stable as long
as the source document does not change (the progress file stores its hash).
"""


def next_part_end(text: str, start: int, max_chars: int) -> int:
    """Return the offset where the part that starts at start ends (exclusive)."""
    if start >= len(text):
        return len(text)
    limit = start + max_chars
    if limit >= len(text):
        return len(text)
    cut = text.rfind("\n", start + 1, limit)
    return cut if cut > start else limit


def is_exhausted(text: str, offset: int) -> bool:
    """True when nothing but whitespace is left after offset."""
    return text[offset:].strip() == ""
