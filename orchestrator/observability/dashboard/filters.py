# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a run of the page narrows and displays its window by.

One owner for the three selections a page carries beside the window that need
normalizing before a read is keyed by them -- the display offset a timestamp is
rendered in, the issue number typed into a free text box, and the stage
multiselect. The stage filter keeps three states apart: `None` is "no clause",
`[]` is the cleared multiselect that must show nothing, and a proper subset is
the clause itself.
"""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

MIN_UTC_OFFSET = -12
MAX_UTC_OFFSET = 14
TZ_OFFSET_OPTIONS = tuple(range(MIN_UTC_OFFSET, MAX_UTC_OFFSET + 1))
DEFAULT_TZ_OFFSET_HOURS = 7


def format_tz_offset(hours: int) -> str:
    if hours == 0:
        return "UTC"
    sign = "+" if hours > 0 else "-"
    return f"UTC{sign}{abs(int(hours))}"


def shift_ts(timestamp: Any, offset: timedelta) -> Any:
    if timestamp is None:
        return None
    if isinstance(timestamp, datetime):
        if timestamp.tzinfo is None:
            return timestamp + offset
        return timestamp.astimezone(timezone(offset))
    return timestamp


def parse_issue_number(raw_issue: str) -> int | None:
    if not raw_issue:
        return None
    cleaned = raw_issue.strip().lstrip("#").strip()
    if not cleaned:
        return None
    try:
        issue_number = int(cleaned)
    except ValueError:
        return None
    return issue_number if issue_number > 0 else None


def resolve_stage_filter(
    selected: Sequence[str],
    available: Sequence[str],
) -> list[str] | None:
    if not available or set(selected) == set(available):
        return None
    return list(selected)
