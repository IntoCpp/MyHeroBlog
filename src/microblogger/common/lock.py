"""The project lock (requirements GUI-25, design §17.3): one run at a time per project folder.

The lock file .microblogger.lock in the project folder holds the process id of the run and when
the lock was taken. It is created exclusively, so of two processes that race only one gets it. A
lock is stale when its process no longer exists, or when it was taken before the machine started
(a process id reused after a reboot); a stale lock is taken over. No new dependency (NFR-2):
whether a process exists is read from /proc on Linux and through OpenProcess on Windows, never
with os.kill(pid, 0), which ends the process on Windows.

The publish step (blogger/step.py) takes the lock itself. The Project Manager takes it before it
starts a tool and records the tool's process id in it (record_process), because the tools do not
take it. A tool started by hand does not take it (known limit).
"""

import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

LOCK_NAME = ".microblogger.lock"


class LockBusy(Exception):  # noqa: N818 - "busy" is the state the callers report
    """The lock is held by a live process."""

    def __init__(self, process: int) -> None:
        super().__init__(f"the project is busy (process {process})")
        self.process = process


@dataclass(frozen=True)
class Holder:
    process: int
    taken_at: datetime


def process_exists(pid: int) -> bool:
    """True when a process with this id is running."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        return _windows_process_exists(pid)
    proc = Path("/proc")
    if proc.is_dir():
        return (proc / str(pid)).exists()
    try:  # other POSIX systems: signal 0 only checks, it sends nothing
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _windows_process_exists(pid: int) -> bool:
    import ctypes

    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    query_limited_information = 0x1000
    still_active = 259
    handle = kernel32.OpenProcess(query_limited_information, False, pid)
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == still_active
    finally:
        kernel32.CloseHandle(handle)


def boot_time() -> datetime | None:
    """When the machine started (UTC), or None when it cannot be read."""
    if sys.platform == "win32":
        import ctypes

        milliseconds = ctypes.windll.kernel32.GetTickCount64()  # type: ignore[attr-defined]
        return datetime.now(UTC) - timedelta(milliseconds=milliseconds)
    try:
        for line in Path("/proc/stat").read_text(encoding="ascii").splitlines():
            if line.startswith("btime "):
                return datetime.fromtimestamp(int(line.split()[1]), UTC)
    except (OSError, ValueError):
        pass
    return None


class ProjectLock:
    """The lock of one project folder. Use acquire(), then release() (or a with block)."""

    def __init__(
        self,
        project_dir: str | Path,
        exists: Callable[[int], bool] = process_exists,
        booted: Callable[[], datetime | None] = boot_time,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.path = Path(project_dir) / LOCK_NAME
        self._exists = exists
        self._booted = booted
        self._clock = clock
        self._process: int | None = None
        self.took_over: Holder | None = None  # the stale holder replaced by acquire()

    def holder(self) -> Holder | None:
        """Who holds the lock file, or None when there is none. An unreadable file counts as a
        holder with process 0 (stale)."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return Holder(int(data["process"]), datetime.fromisoformat(data["taken_at"]))
        except FileNotFoundError:
            return None
        except (OSError, ValueError, KeyError, TypeError):
            return Holder(0, datetime.min.replace(tzinfo=UTC))

    def is_stale(self, holder: Holder) -> bool:
        if not self._exists(holder.process):
            return True
        booted = self._booted()
        return booted is not None and holder.taken_at < booted

    def acquire(self, process: int | None = None) -> "ProjectLock":
        """Take the lock for process (default: this process). Raises LockBusy when a live
        process holds it. A stale lock is taken over; took_over then names its holder."""
        process = os.getpid() if process is None else process
        for _ in range(2):
            try:
                handle = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                holder = self.holder()
                if holder is None:
                    continue  # removed meanwhile: try again
                if not self.is_stale(holder):
                    raise LockBusy(holder.process) from None
                self.took_over = holder
                self.path.unlink(missing_ok=True)
                continue
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                file.write(self._content(process))
            self._process = process
            return self
        holder = self.holder()
        raise LockBusy(holder.process if holder else 0)

    def record_process(self, process: int) -> None:
        """Name another process (a tool the app started) as the holder; it keeps the lock valid
        even if the app stops first."""
        self.path.write_text(self._content(process), encoding="utf-8")
        self._process = process

    def release(self) -> None:
        """Remove the lock file, if it is still ours."""
        holder = self.holder()
        if holder is not None and holder.process == self._process:
            self.path.unlink(missing_ok=True)
        self._process = None

    def _content(self, process: int) -> str:
        return json.dumps({"process": process, "taken_at": self._clock().isoformat()}) + "\n"

    def __enter__(self) -> "ProjectLock":
        return self.acquire()

    def __exit__(self, *exc: object) -> None:
        self.release()
