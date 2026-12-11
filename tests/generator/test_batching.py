"""Splitting the source into parts (generator/batching.py)."""

from microblogger.generator.batching import is_exhausted, next_part_end


def test_text_shorter_than_the_limit_is_one_part():
    """Checks that a source shorter than the batch limit is a single part.

    Expected: the end offset is the length of the text.
    If it fails: a short story would be split for no reason, costing an extra part.
    """
    text = "A short story.\n\nTwo paragraphs."
    assert next_part_end(text, 0, 1000) == len(text)


def test_part_is_cut_at_the_last_line_break_within_the_limit():
    """Checks that a part never ends in the middle of a line when a line break is in reach.

    Setup: three paragraphs of 10 characters each, separated by blank lines, limit 25.
    Expected: the part ends at the last line break inside the limit, so it holds two whole
    paragraphs.
    If it fails: stage 1 would see sentences cut in half at the end of each part.
    """
    text = "aaaaaaaaaa\n\nbbbbbbbbbb\n\ncccccccccc"
    end = next_part_end(text, 0, 25)
    assert text[:end].strip() == "aaaaaaaaaa\n\nbbbbbbbbbb"


def test_part_takes_the_last_line_break_not_an_earlier_blank_line():
    """Checks that a chapter with single line breaks is cut near the limit, not at an earlier
    blank line.

    Setup: a blank line near the start, then many short lines, limit 30. Expected: the part ends
    within the last few characters of the limit.
    If it fails: a long chapter would be split into tiny parts (seen in the Musketeers EPUB, where
    the first part came out at 5,691 characters instead of about 20,000).
    """
    text = "one.\n\n" + "\n".join("line" for _ in range(40))
    end = next_part_end(text, 0, 30)
    assert end >= 25


def test_part_without_a_break_is_cut_at_the_limit():
    """Checks that a long paragraph is still split, at the limit, when no break is in reach.

    Expected: the end offset is start + limit.
    If it fails: a single long paragraph would make a part of unbounded size.
    """
    text = "x" * 500
    assert next_part_end(text, 0, 100) == 100


def test_parts_from_an_offset_cover_the_text_in_order():
    """Checks that chaining the parts from offset to offset reaches the end of the text.

    Expected: every part is non-empty, the chain stops exactly at the end, and each part starts at
    the previous end.
    If it fails: a stretch of the source is skipped or read twice.
    """
    text = "\n\n".join(f"Paragraph number {n}, with some words in it." for n in range(60))
    offset = 0
    seen = []
    while not is_exhausted(text, offset):
        end = next_part_end(text, offset, 300)
        assert end > offset
        seen.append(text[offset:end])
        offset = end
    assert offset == len(text)
    assert "".join(seen).replace("\n", "") == text.replace("\n", "")


def test_exhausted_when_only_whitespace_is_left():
    """Checks that trailing blank lines do not start another part.

    Expected: is_exhausted is True when only whitespace follows the offset.
    If it fails: the story would run one more part that has no text, spending an AI call.
    """
    text = "The end.\n\n   \n"
    assert is_exhausted(text, len("The end."))
    assert not is_exhausted(text, 0)
