import pytest

from microblogger.common.errors import GenerationError
from microblogger.common.models import Chronicle
from microblogger.generator.validation import validate_chronicle


def _data(entries, max_post_length=300):
    return {
        "schema_version": 1,
        "story": {"id": "story-1", "title": "A Story", "character_name": "Della"},
        "generated_at": "2026-12-04T09:00:00+00:00",
        "content": {"language": "en", "max_post_length": max_post_length},
        "entries": entries,
    }


def _entry(entry_id, offset, text="Short text."):
    return {"entry_id": entry_id, "publish_after": offset, "text": text}


def test_valid_chronicle_is_returned_as_a_model():
    data = _data([_entry("e-0001", "0s"), _entry("e-0002", "12h")])

    chronicle = validate_chronicle(data)

    assert isinstance(chronicle, Chronicle)
    assert [entry.entry_id for entry in chronicle.entries] == ["e-0001", "e-0002"]


def test_empty_chronicle_is_refused():
    with pytest.raises(GenerationError, match="has no entries; a chronicle needs at least one"):
        validate_chronicle(_data([]))


@pytest.mark.parametrize(
    "entries, expected",
    [
        ([_entry("e-0001", "1h")], "must have publish_after 0s"),
        ([_entry("e-0001", "0s"), _entry("e-0001", "12h")], "duplicate entry_id 'e-0001'"),
        (
            [_entry("e-0001", "0s"), _entry("e-0002", "24h"), _entry("e-0003", "12h")],
            "entry 'e-0003' has an earlier publish_after than 'e-0002'",
        ),
        ([_entry("e-0001", "0s", text="x" * 301)], "has 301 characters; the limit is 300"),
    ],
    ids=["first-not-zero", "duplicate-id", "decreasing-offset", "too-long"],
)
def test_rule_violations_stop_with_a_named_message(entries, expected):
    with pytest.raises(GenerationError) as excinfo:
        validate_chronicle(_data(entries))

    assert str(excinfo.value).startswith("generated chronicle is not valid: ")
    assert expected in str(excinfo.value)


def test_schema_problem_is_reported_as_generation_error():
    data = _data([_entry("e-0001", "0s")])
    data["story"] = {"id": "story-1", "title": "", "character_name": "Della"}

    with pytest.raises(GenerationError, match="generated chronicle is not valid"):
        validate_chronicle(data)
