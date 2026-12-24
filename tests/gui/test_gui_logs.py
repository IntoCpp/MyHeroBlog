from pathlib import Path

from microblogger.gui import logs

LINES = [
    "2026-12-10 08:00:00,000 INFO started",
    "2026-12-10 08:00:01,000 WARNING transient failure",
    "  continued detail",
    "2026-12-10 08:10:01,000 WARNING transient failure",
    "2026-12-10 08:20:01,000 ERROR broken",
]


def _write(folder: Path, name: str = "blogger.log", lines=LINES) -> Path:
    path = folder / name
    path.write_bytes(("\n".join(lines) + "\n").encode())
    return path


def test_levels_and_continuation(tmp_path: Path) -> None:
    """Each log line gets its level; continuation lines take the previous one.

    Expected: The levels in order.
    If it fails: logs._parse.
    """
    lines = logs.read_lines(_write(tmp_path))
    assert [line.level for line in lines] == ["INFO", "WARNING", "WARNING", "WARNING", "ERROR"]


def test_new_problems_after_acknowledged_and_grouping(tmp_path: Path) -> None:
    """The badge counts new WARNING/ERROR lines after the acknowledged position, repeats once.

    Expected: 3 before, 0 after acknowledging, then the new line only.
    If it fails: logs.count_new_problems / new_problems / group_repeats.
    """
    path = _write(tmp_path)
    # The repeated warning counts once; its continuation line and the error count once each.
    assert logs.count_new_problems(tmp_path, {}) == 3
    ack = logs.acknowledge_all(tmp_path)
    assert logs.count_new_problems(tmp_path, ack) == 0
    with open(path, "a", encoding="utf-8") as handle:
        handle.write("2026-12-10 09:00:00,000 ERROR new\n")
    assert [line.text[-3:] for line in logs.new_problems(path, ack["blogger.log"])] == ["new"]


def test_offset_past_end_reads_from_start(tmp_path: Path) -> None:
    """A position past the end (a replaced file) reads from the start.

    Expected: Every line is read.
    If it fails: logs.read_lines.
    """
    path = _write(tmp_path)
    assert len(logs.read_lines(path, 10_000)) == len(LINES)


def test_offset_inside_a_line_skips_it(tmp_path: Path) -> None:
    """A position inside a line starts at the next line.

    Expected: The first line read is the second line.
    If it fails: logs.read_lines.
    """
    path = _write(tmp_path)
    assert logs.read_lines(path, 5)[0].text == LINES[1]


def test_rotate_moves_files_and_positions(tmp_path: Path) -> None:
    """Rotate log moves .N to .N+1, the live log to .1, and the positions with them (GUI-30).

    Expected: Files and positions as expected; no live log.
    If it fails: logs.rotate.
    """
    _write(tmp_path, "blogger.log.1", ["old1"])
    _write(tmp_path, "blogger.log.2", ["old2"])
    _write(tmp_path)
    ack = logs.rotate(tmp_path, "blogger.log", {"blogger.log": 40, "blogger.log.1": 3})
    assert not (tmp_path / "blogger.log").exists()
    assert (tmp_path / "blogger.log.1").read_text().startswith("2026")
    assert (tmp_path / "blogger.log.2").read_text() == "old1\n"
    assert (tmp_path / "blogger.log.3").read_text() == "old2\n"
    assert ack == {"blogger.log": 0, "blogger.log.1": 40, "blogger.log.2": 3}
    assert [p.name for p in logs.log_files(tmp_path)] == [
        "blogger.log.1", "blogger.log.2", "blogger.log.3"
    ]
