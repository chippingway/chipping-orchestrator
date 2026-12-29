# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one replay is counted by, and the state its loop carries between lines."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SyncResult:
    """Counts returned by `sync_jsonl_to_postgres`.

    - `inserted` -- records that hit the database as a new row; an upper bound
      where the driver reports no row count (`ingest.flush_batch`).
    - `skipped_duplicate` -- records whose `content_hash` was already stored
      or already queued by this run.
    - `skipped_malformed` -- lines that were unparseable JSON, not a JSON
      object, or without a readable `ts` / `repo` / `issue` / `event`; a
      blank line counts in `total_lines` alone.
    - `total_lines` -- raw line count consumed from the file
      (including blanks), so the caller can sanity-check progress.
    - `duration_s` -- wall-clock seconds from connect entry through
      commit / close, rounded to 3 decimals; the no-op paths return 0.0.
    """

    inserted: int = 0
    skipped_duplicate: int = 0
    skipped_malformed: int = 0
    total_lines: int = 0
    malformed_line_numbers: tuple[int, ...] = field(default_factory=tuple)
    duration_s: float = field(default_factory=float)


@dataclass
class SyncCounters:
    """Mutable tallies threaded through the ingest loop, which a finished run folds into its `SyncResult`."""

    inserted: int = 0
    skipped_duplicate: int = 0
    skipped_malformed: int = 0
    total_lines: int = 0
    malformed_lines: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class IngestContext:
    """Stable inputs and mutable counters shared by one ingest pass."""

    log_path: Path
    insert_sql: str
    source_path: str | None
    json_adapter: Callable[[Any], Any]
    counters: SyncCounters
    start: float
