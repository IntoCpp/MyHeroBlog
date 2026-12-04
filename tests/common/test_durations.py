from datetime import timedelta

import pytest

from microblogger.common.durations import format_duration, parse_duration


@pytest.mark.parametrize(
    "text, seconds",
    [("0s", 0), ("12h", 43200), ("1d", 86400), ("48h", 172800), ("90m", 5400)],
)
def test_parses_valid_durations(text, seconds):
    assert parse_duration(text) == timedelta(seconds=seconds)


@pytest.mark.parametrize("text", ["", "12", "1w", "-1h", "1.5h", "h", "12 hours"])
def test_rejects_invalid_durations(text):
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
    assert format_duration(delta) == text


@pytest.mark.parametrize("text", ["0s", "12h", "1d", "90m"])
def test_round_trip_keeps_the_text(text):
    assert format_duration(parse_duration(text)) == text


def test_rejects_negative_durations():
    with pytest.raises(ValueError):
        format_duration(timedelta(seconds=-1))
