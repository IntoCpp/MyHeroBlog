"""The comment-keeping save of project.yaml (design §18.5), used by the Project Manager's forms.

save_project reads the file with ruamel.yaml in round-trip mode, applies the changes, checks the
result with the same checks as load_project (parse_project, MC-4), and writes it atomically only
when the check passes. Comments, key order, quotes and the file's line endings are kept; long
lines are not wrapped. The command-line tools never write project.yaml.
"""

import io
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import ScalarString

from microblogger.common.files import read_text, write_text_atomic
from microblogger.common.models import ProjectConfig
from microblogger.common.project import parse_project


class _Remove:
    """Marker: remove this key (an optional field going back to its default)."""

    def __repr__(self) -> str:
        return "REMOVE"


REMOVE = _Remove()


def _yaml() -> YAML:
    yaml = YAML()  # round-trip mode
    yaml.preserve_quotes = True
    yaml.width = 4096  # never wrap a long line
    # The style of the project files: "characters:" then "  - id: ..." (items two spaces in).
    yaml.indent(mapping=2, sequence=4, offset=2)
    # "origin: null", as the files and the template write it (ruamel would write "origin:").
    yaml.representer.add_representer(
        type(None), lambda rep, _: rep.represent_scalar("tag:yaml.org,2002:null", "null")
    )
    return yaml


def save_project(path: Path, changes: Mapping[str, Any]) -> ProjectConfig:
    """Apply changes to project.yaml and save it, keeping its comments. Returns the checked
    configuration.

    changes is a nested mapping of new values, for example
    {"publishing": {"origin": "2026-12-24T08:00:00Z"}, "characters": [{}, {"enabled": False}]}.
    Mappings are changed key by key; lists item by item at the same position (a longer list
    appends items, a shorter one drops the last ones), so a renamed character stays the same
    item and the comments of unchanged keys stay in place. REMOVE removes a key.

    Raises the errors of load_project (ValidationError, ConfigError, FileMissingError); then
    nothing is written.
    """
    path = Path(path)
    read_text(path)  # FileMissingError / ValidationError with the usual messages
    original = path.read_bytes().decode("utf-8")  # no newline translation: CRLF stays visible
    crlf = "\r\n" in original
    yaml = _yaml()
    data = yaml.load(original.replace("\r\n", "\n"))
    if not isinstance(data, CommentedMap):
        data = CommentedMap()
    _merge_map(data, changes)
    buffer = io.StringIO()
    yaml.dump(data, buffer)
    text = buffer.getvalue()
    config = parse_project(text, path.name)  # raises before anything is written
    write_text_atomic(path, text.replace("\n", "\r\n") if crlf else text)
    return config


def render_project(path: Path) -> str:
    """The text save_project would write with no change (for tests and a "no change" check)."""
    yaml = _yaml()
    buffer = io.StringIO()
    yaml.dump(yaml.load(read_text(Path(path)).replace("\r\n", "\n")), buffer)
    return buffer.getvalue()


def _merge_map(target: CommentedMap, changes: Mapping[str, Any]) -> None:
    for key, value in changes.items():
        if value is REMOVE:
            target.pop(key, None)
        elif isinstance(value, Mapping) and isinstance(target.get(key), CommentedMap):
            _merge_map(target[key], value)
        elif _is_list(value) and isinstance(target.get(key), CommentedSeq):
            _merge_seq(target[key], value)
        else:
            target[key] = _styled(target.get(key), _plain(value))


def _merge_seq(target: CommentedSeq, values: Sequence[Any]) -> None:
    for index, value in enumerate(values):
        if index >= len(target):
            target.append(_plain(value))
        elif isinstance(value, Mapping) and isinstance(target[index], CommentedMap):
            _merge_map(target[index], value)
        else:
            target[index] = _styled(target[index], _plain(value))
    del target[len(values) :]


def _is_list(value: Any) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, str | bytes)


def _plain(value: Any) -> Any:
    """New values as ruamel nodes: mappings and lists become commented ones."""
    if isinstance(value, Mapping):
        node = CommentedMap()
        for key, item in value.items():
            if item is not REMOVE:
                node[key] = _plain(item)
        return node
    if _is_list(value):
        return CommentedSeq(_plain(item) for item in value)
    return value


def _styled(old: Any, new: Any) -> Any:
    """A new string keeps the quote style of the value it replaces ("..." stays "...")."""
    if isinstance(old, ScalarString) and isinstance(new, str) and not isinstance(new, ScalarString):
        return type(old)(new)
    return new
