# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How a by-age prune replaces a JSONL sink without truncating it in place.

The write half of retention, shared by both sinks: a temp file in the sink's
own directory, the `os.replace` that swaps it in, the cleanup when either
raises, and the lock held across the read and that swap. The same-directory
temp file is what makes the swap a single atomic rename rather than a copy a
crash can catch half-done, and holding the lock across both is what keeps a
concurrent append in this process off the soon-unlinked inode.

No `OSError` escapes a prune: a misconfigured path costs the polling tick, one
of its callers, a warning at most.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

from orchestrator.observability.analytics.retention_scan import (
    probe_exists,
    read_kept_records,
)
from orchestrator.observability.analytics.sink import log


def unlink_quietly(path: str) -> None:
    """Remove `path`, ignoring a missing or unremovable file.

    Best-effort cleanup of the prune's temp file when the rewrite fails; an
    unlink failure leaves an orphaned `.prune.*.tmp` but never masks the write
    error that triggered the cleanup.
    """
    with contextlib.suppress(OSError):
        os.unlink(path)


def flush_fd_and_replace(
    tmp_fd: int,
    tmp_path: str,
    path: Path,
    lines: list[str],
) -> None:
    """Write `lines` through `tmp_fd`, then atomically replace `path`."""
    with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
        fh.writelines(lines)
    os.replace(tmp_path, str(path))


def atomic_rewrite(path: Path, lines: list[str]) -> None:
    """Replace `path`'s contents with `lines` via a temp file + `os.replace`.

    On any write / replace OSError the partial temp file is unlinked
    (best-effort) before the error propagates.
    """
    tmp_fd, tmp_path = tempfile.mkstemp(
        dir=str(path.parent),
        prefix=f"{path.name}.prune.",
        suffix=".tmp",
    )
    try:
        flush_fd_and_replace(tmp_fd, tmp_path, path, lines)
    except OSError:
        unlink_quietly(tmp_path)
        raise


def rewrite_pruned_file(
    path: Path,
    cutoff: datetime,
    lock: threading.Lock,
) -> int:
    """Under `lock`, drop records older than `cutoff` and return the count."""
    with lock:
        # Re-check existence under the lock: a concurrent operator `rm`
        # between the pre-lock probe and acquiring the lock would
        # otherwise make the read warn of a file that is only absent.
        if not probe_exists(path):
            return 0
        kept_removed = read_kept_records(path, cutoff)
        if kept_removed is None:
            return 0
        kept, removed = kept_removed
        if removed == 0:
            return 0
        try:
            atomic_rewrite(path, kept)
        except OSError as error:
            log.warning("could not rewrite file %s after prune: %s", path, error)
            return 0
        return removed


def prune_jsonl_records(
    path: Path | None,
    days: int,
    lock: threading.Lock,
    now: datetime | None,
) -> int:
    """Remove records whose `ts` is older than `days` from `path` under
    `lock`.

    Returns the number of records removed; a no-op (returns 0) when `path` is
    None (sink disabled), `days` is non-positive (keep forever), or the
    file does not exist. A nonblank line whose age cannot be read survives
    (`retention_scan`).
    """
    if path is None or days <= 0:
        return 0
    # Pre-lock probe for the fast no-op path on an absent file.
    if not probe_exists(path):
        return 0

    cutoff = (now or datetime.now(UTC)) - timedelta(days=days)
    return rewrite_pruned_file(path, cutoff, lock)
