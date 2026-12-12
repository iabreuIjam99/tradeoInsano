"""Cross-process file locks for CLI/API coordination.

The app still targets a single backend process and a single local user. These
locks only prevent the CLI, the API and the scheduler from running the same
exclusive operation (daily cycle, portfolio reset, report generation) at the
same time across processes sharing the same ``data_dir``.
"""

from __future__ import annotations

import errno
import math
import os
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.core.config import settings

_RETRY_DELAY = 0.05
_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_BUSY_ERRNOS = {
    errno.EACCES,
    errno.EAGAIN,
    errno.EDEADLK,
    errno.EWOULDBLOCK,
}


class LockBusy(Exception):
    """Raised when another process already holds a named lock."""


def lock_path(name: str) -> Path:
    """Return ``<data_dir>/locks/<name>.lock`` for a validated lock name."""
    if not isinstance(name, str) or not _NAME_PATTERN.fullmatch(name):
        raise ValueError(
            "lock name must match [A-Za-z0-9_-]{1,64}"
        )
    # Read settings at call time so tests can point data_dir at a tmp dir.
    return settings.data_dir / "locks" / f"{name}.lock"


def _timeout_seconds(timeout: float) -> float:
    try:
        value = float(timeout)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "timeout must be a finite number >= 0"
        ) from exc
    if not math.isfinite(value) or value < 0:
        raise ValueError("timeout must be a finite number >= 0")
    return value


def _acquire(fd: int) -> bool:
    """Try to take the exclusive lock without blocking."""
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in _BUSY_ERRNOS:
            return False
        raise
    return True


def _release(fd: int) -> None:
    """Release the lock; closing the fd also releases it."""
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        # Best effort: closing the descriptor is the final guarantee.
        pass


@contextmanager
def file_lock(name: str, *, timeout: float = 0.0) -> Iterator[None]:
    """Hold an exclusive cross-process lock named ``name``.

    Retries every 50 ms until ``timeout`` seconds elapse (0 means a single
    attempt) and raises :class:`LockBusy` when the lock cannot be acquired.
    The lock is always released when the context exits, even on exception.
    """
    path = lock_path(name)
    wait = _timeout_seconds(timeout)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        # Windows byte-range locks require the file to be at least 1 byte.
        if os.fstat(fd).st_size < 1:
            os.write(fd, b"\0")
        deadline = time.monotonic() + wait
        while True:
            if _acquire(fd):
                break
            if time.monotonic() >= deadline:
                raise LockBusy(
                    f"lock '{name}' is held by another process"
                )
            time.sleep(_RETRY_DELAY)
        try:
            yield
        finally:
            _release(fd)
    finally:
        os.close(fd)
