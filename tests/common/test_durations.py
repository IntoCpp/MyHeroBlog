from datetime import timedelta

import pytest

from microblogger.common.durations import format_duration, parse_duration


@pytest.mark.parametrize(
    "text, seconds",
    [("0s", 0), ("12h", 43200), ("1d", 86400), ("48h", 172800), ("90m", 5400)],
)
def test_parses_valid_durations(text, seconds):
    """Checks that the project's duration form ("0s", "12h", "1d", "90m") is parsed to the
    right number of seconds.

    Expected: the timedelta equals the given seconds.
    If it fails: the unit table in durations.py is wrong.
    """
    assert parse_duration(text) == timedelta(seconds=seconds)


@pytest.mark.parametrize("text", ["", "12", "1w", "-1h", "1.5h", "h", "12 hours"])
def test_rejects_invalid_durations(text):
    """Checks that anything outside the form "<whole number><s|m|h|d>" is refused: empty text,
    no unit, unknown unit (1w), negative, decimal, or inner spaces.

    Expected: ValueError.
    If it fails: the regex in durations.py is too loose. A bad duration would be silently read.
    """
    with pytest.raises(ValueError):
        parse_duration(text)


@pytest.mark.parametrize(
    "delta, text",
    [
        (timedelta(0), "0s"),
        (timedelta(hours=12), "12h"),
        (timedelta(days=1), "1d"),
        (timedelta(hours=36), "36h"),
        (timedelta(seconds=90), "90s"),
        (timedelta(minutes=90), "90m"),
    ],
)
def test_formats_with_largest_exact_unit(delta, text):
    """Checks that a duration is written in the largest unit that divides it exactly
    (36h stays "36h", not "1.5d"; 90 minutes is "90m", not "1h30m").

    Expected: format_duration() returns the given text.
    If it fails: format_duration() picks the wrong unit. Saved files would change form.
    """
    assert format_duration(delta) == text


@pytest.mark.parametrize("text", ["0s", "12h", "1d", "90m"])
def test_round_trip_keeps_the_text(text):
    """Checks that parsing and then formatting a duration gives back the same text.

    Expected: the text is unchanged.
    If it fails: parse and format disagree, so a value read from a file would be rewritten.
    """
    assert format_duration(parse_duration(text)) == text


def test_rejects_negative_durations():
    """Checks that a negative duration cannot be written, because the ledger never holds one.

    Expected: ValueError from format_duration().
    If it fails: a negative lateness could be saved to the ledger.
    """
    with pytest.raises(ValueError):
        format_duration(timedelta(seconds=-1))
