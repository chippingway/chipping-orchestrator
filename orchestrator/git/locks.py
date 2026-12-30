# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Process-local lock ownership for repository git plumbing."""

from __future__ import annotations

import threading
from pathlib import Path


class TargetRootLockRegistry:
    """Own one stable re-entrant lock per target root, keyed on the path as spelled."""

    def __init__(self) -> None:
        self.guard = threading.Lock()
        self._locks: dict[str, threading.RLock] = {}

    def for_root(self, target_root: Path) -> threading.RLock:
        """Return the process-lifetime lock assigned to ``target_root``."""
        key = str(target_root)
        with self.guard:
            lock = self._locks.get(key)
            if lock is None:
                lock = threading.RLock()
                self._locks[key] = lock
            return lock

    def clear(self) -> None:
        """Drop every lock, for a test that has to start with none."""
        self._locks.clear()


_TARGET_ROOT_LOCKS = TargetRootLockRegistry()

_TARGET_ROOT_LOCKS_LOCK = _TARGET_ROOT_LOCKS.guard


def _target_root_lock(target_root: Path) -> threading.RLock:
    """Return the lock that serializes git plumbing against `target_root`.

    Re-entrant, so a caller already holding it can call a helper that acquires
    it again.
    """
    return _TARGET_ROOT_LOCKS.for_root(target_root)
