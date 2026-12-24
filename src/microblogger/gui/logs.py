"""Reading and rotating the project logs (requirements GUI-28 to GUI-30, design §17.2).

A log line is "YYYY-MM-DD HH:MM:SS,mmm LEVEL message" (common/logging_setup.py). Lines that do
not start with a time stamp continue the line before (a multi-line message) and take its level.
Positions are byte offsets; the app stores, per log file name, the offset up to which WARNING and
ERROR lines are acknowledged.
"""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

LOG_NAMES = ("blogger.log", "generator.log")
PROBLEM_LEVELS = ("WARNING", "ERROR", "CRITICAL")
TAIL_BYTES = 200_000
_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3}) ([A-Z]+) (.*)$")


@dataclass(frozen=True)
class LogLine:
    offset: int  # byte offset of the line's start
    level: str  # INFO, WARNING, ...; "" before the first stamped line
    text: str  # the whole line, without its line end

    @property
    def message(self) -> str:
        """The text without the time stamp: what repeated lines have in common."""
        match = _LINE.match(self.text)
        return f"{match.group(2)} {match.group(3)}" if match else self.text

    @property
    def is_problem(self) -> bool:
        return self.level in PROBLEM_LEVELS


def log_files(root: Path) -> list[Path]:
    """The live logs and their rotated files (.1 newest), those that exist, in display order."""
    result: list[Path] = []
    for name in LOG_NAMES:
        live = Path(root) / name
        if live.is_file():
            result.append(live)
        result.extend(_rotated(Path(root), name))
    return result


def _rotated(root: Path, name: str) -> list[Path]:
    numbered = []
    for path in root.glob(f"{name}.*"):
        suffix = path.name[len(name) + 1 :]
        if suffix.isdigit():
            numbered.append((int(suffix), path))
    return [path for _, path in sorted(numbered)]


def read_lines(path: Path, start: int = 0) -> list[LogLine]:
    """The lines of a log from byte offset start (moved to the next line start). A start past
    the end of the file (the file was replaced) reads from the beginning."""
    path = Path(path)
    if not path.is_file():
        return []
    with open(path, "rb") as handle:
        size = handle.seek(0, os.SEEK_END)
        if start > size:
            start = 0
        handle.seek(start)
        data = handle.read()
    if start > 0:
        # Unless start is a line start, skip the partial line.
        with open(path, "rb") as handle:
            handle.seek(start - 1)
            if handle.read(1) != b"\n":
                cut = data.find(b"\n")
                if cut < 0:
                    return []
                start += cut + 1
                data = data[cut + 1 :]
    return _parse(data, start)


def tail(path: Path, max_bytes: int = TAIL_BYTES) -> list[LogLine]:
    """The last part of a log (about max_bytes)."""
    path = Path(path)
    if not path.is_file():
        return []
    size = path.stat().st_size
    return read_lines(path, max(0, size - max_bytes))


def _parse(data: bytes, base: int) -> list[LogLine]:
    lines: list[LogLine] = []
    level = ""
    offset = base
    for raw in data.splitlines(keepends=True):
        text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        match = _LINE.match(text)
        if match:
            level = match.group(2)
        lines.append(LogLine(offset, level, text))
        offset += len(raw)
    return lines


def size(path: Path) -> int:
    path = Path(path)
    return path.stat().st_size if path.is_file() else 0


def new_problems(path: Path, acknowledged: int) -> list[LogLine]:
    """WARNING and ERROR lines after the acknowledged position (GUI-28)."""
    return [line for line in read_lines(path, acknowledged) if line.is_problem and line.level]


def count_new_problems(root: Path, acknowledged: Mapping[str, int]) -> int:
    """The badge: new WARNING and ERROR lines of the live logs, identical lines counted once."""
    total = 0
    for name in LOG_NAMES:
        lines = new_problems(Path(root) / name, acknowledged.get(name, 0))
        total += len(group_repeats(lines))
    return total


def group_repeats(lines: list[LogLine]) -> list[tuple[LogLine, int]]:
    """Identical consecutive or repeated messages grouped: (first line, count), in the order of
    the first occurrence."""
    groups: dict[str, list] = {}
    for line in lines:
        group = groups.get(line.message)
        if group is None:
            groups[line.message] = [line, 1]
        else:
            group[1] += 1
    return [(line, count) for line, count in groups.values()]


def acknowledge_all(root: Path) -> dict[str, int]:
    """The positions that acknowledge every line of the live logs."""
    return {name: size(Path(root) / name) for name in LOG_NAMES}


def rotate(root: Path, name: str, acknowledged: Mapping[str, int]) -> dict[str, int]:
    """Rotate one log (GUI-30): .N -> .N+1 from the oldest down, the live log becomes .1, and the
    next run writes a new log. Returns the acknowledged positions moved with the files; the new
    live log starts at 0. Nothing happens when the live log does not exist."""
    root = Path(root)
    live = root / name
    result = dict(acknowledged)
    if not live.is_file():
        return result
    for path in reversed(_rotated(root, name)):
        number = int(path.name[len(name) + 1 :])
        target = root / f"{name}.{number + 1}"
        os.replace(path, target)
        if f"{name}.{number}" in result:
            result[f"{name}.{number + 1}"] = result.pop(f"{name}.{number}")
    os.replace(live, root / f"{name}.1")
    result[f"{name}.1"] = result.get(name, 0)
    result[name] = 0
    return result
