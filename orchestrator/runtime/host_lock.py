# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Open, acquire, and wait for the host artifact lock.

Only contention may be retried: a broken lock cannot establish whether another
process is live. The exclusion owner decides what each claim may do with that
answer and holds the descriptor for the lifetime of the claim.
"""
from __future__ import annotations

import fcntl
import logging
import time
from pathlib import Path
from typing import TextIO

from orchestrator import config

log = logging.getLogger("orchestrator")

# Named for what it guards rather than for who takes it, and dotted, because it
# is this deployment's own bookkeeping beside the per-repository checkout roots,
# whose sanitized names never start with a dot.
_LOCK_FILE_NAME = ".artifact-maintenance.lock"

# How often a run waiting for the host asks again, and how often it says so
# while it waits. The notice is spaced so a long wait is visible in the log
# without filling it.
_PRESENCE_RETRY_SECONDS = 0.5

_PRESENCE_NOTICE_SECONDS = 15.0


def _lock_path() -> Path:
    """Where this host's artifact lock lives, read at the call."""
    return config.WORKTREES_DIR / _LOCK_FILE_NAME


def _created() -> TextIO:
    """Open the host's lock file, creating its directory if it is not there.

    Appending rather than writing, so nothing is truncated under a holder, and
    the file stays empty on purpose: what it carries is the lock, and a line
    written by one of several shared holders would only describe one of them.
    """
    lock_path = _lock_path()
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    return lock_path.open("a", encoding="utf-8")


def _opened() -> TextIO | None:
    """The host's lock file, or `None`, logged, where it cannot be created or opened."""
    try:
        return _created()
    except OSError:
        log.warning(
            "could not open the host artifact lock at %s; this process cannot "
            "coordinate with another over these artifacts",
            _lock_path(), exc_info=True,
        )
        return None


def _unusable(error: OSError) -> None:
    """Say that this host's lock is broken rather than held."""
    log.warning(
        "the host artifact lock at %s could not be worked with (%s); this "
        "process cannot coordinate with another over these artifacts",
        _lock_path(), error,
    )


def _taken(lock_file: TextIO, flags: int) -> bool:
    """Whether the lock could be taken right now, without waiting on it.

    `False` is a conflicting lock being HELD and nothing else. `BlockingIOError`
    is exactly what a non-blocking request that would have waited raises,
    whichever process holds that lock, this one included.

    Every other `OSError` is raised rather than reported as contention: waiting
    for a holder that does not exist is a wait nothing could ever end.
    """
    try:
        fcntl.flock(lock_file, flags | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _waited(lock_file: TextIO, flags: int) -> None:
    """Take the lock, however long the pass holding this host takes.

    Unbounded on purpose; why, and what makes it finite, are in
    `docs/architecture.md#process-model` ("Which side waits").

    Retried rather than blocked in the kernel so a long wait is said on the log.
    A run stalled here still takes a second signal, which is what an operator
    reaches for when they have decided not to wait.

    Only a lock somebody HOLDS is waited for. A lock that does not work raises
    out of here instead.
    """
    if _taken(lock_file, flags):
        return
    waited_since = time.monotonic()
    announced = waited_since
    log.info("waiting for the process holding this host's artifacts")
    while not _taken(lock_file, flags):
        time.sleep(_PRESENCE_RETRY_SECONDS)
        if time.monotonic() - announced >= _PRESENCE_NOTICE_SECONDS:
            announced = time.monotonic()
            log.warning(
                "still waiting for this host's artifacts after %.0fs",
                announced - waited_since,
            )
    log.info(
        "took this host's artifacts after %.0fs",
        time.monotonic() - waited_since,
    )
