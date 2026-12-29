# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reading the day cell off a row its scan grouped by day.

A `day` some drivers widen to a timestamp is narrowed back to the date the
scan grouped by, so a page keying its series on days is not comparing a date
against midnight.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any


def day_value(day: Any) -> Any:
    """Narrow a widened `day` column back to its date."""
    if isinstance(day, datetime):
        return day.date()
    return day
