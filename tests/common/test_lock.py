"""The project lock (requirements GUI-25, design §17.3)."""

import os
from datetime import UTC, datetime, timedelta

import pytest

from microblogger.common.lock import LOCK_NAME, LockBusy, ProjectLock, process_exists

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def _lock(folder, alive=(), booted=None):
    return ProjectLock(folder, exists=lambda pid: pid in alive, booted=lambda: booted,
                       clock=lambda: NOW)


def test_lock_is_exclusive_and_released(tmp_path):
    """Checks that a lock held by a live process makes a second one busy, and that release
    removes the file.

    Expected: LockBusy naming process 100; no file after release; a new lock then succeeds.
    If it fails: two runs could publish at the same time on one project.
    """
    first = _lock(tmp_path, alive={100}).acquire(100)
    with pytest.raises(LockBusy, match="process 100"):
        _lock(tmp_path, alive={100}).acquire(200)
    first.release()
    assert not (tmp_path / LOCK_NAME).exists()
    _lock(tmp_path).acquire(200).release()


@pytest.mark.parametrize(
    "alive, booted",
    [
        ((), None),  # the holder's process is gone
        ({100}, NOW + timedelta(minutes=1)),  # taken before the machine started: reused pid
    ],
)
def test_stale_lock_is_taken_over(tmp_path, alive, booted):
    """Checks that a stale lock is taken over and the old holder is reported.

    Expected: the new lock is held by process 200; took_over names process 100.
    If it fails: a crashed run would block the project for good.
    """
    _lock(tmp_path, alive={100}).acquire(100)
    lock = _lock(tmp_path, alive=alive, booted=booted).acquire(200)
    assert lock.holder().process == 200
    assert lock.took_over is not None and lock.took_over.process == 100


def test_unreadable_lock_is_stale_and_record_process_changes_the_holder(tmp_path):
    """Checks that a damaged lock file is taken over, and that record_process names the tool the
    app started, so release by the app removes the lock only while it is still its own.

    If it fails: holder() raises on a damaged file, or record_process() does not write.
    """
    (tmp_path / LOCK_NAME).write_text("not json", encoding="utf-8")
    lock = _lock(tmp_path, alive={300}).acquire(200)
    lock.record_process(300)
    assert lock.holder().process == 300
    lock.release()
    assert not (tmp_path / LOCK_NAME).exists()


def test_process_exists_for_this_process_and_not_for_an_impossible_id():
    """Checks the platform check without a dependency (/proc on Linux, OpenProcess on Windows).

    If it fails: every lock would look stale (or never stale) on this platform.
    """
    assert process_exists(os.getpid())
    assert not process_exists(0)
