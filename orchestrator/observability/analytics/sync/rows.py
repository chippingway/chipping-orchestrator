# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One JSONL line turned into the row the INSERT sends, or into a skip reason.

The statement and the parameter tuple name their columns in the same order, so
`row_values` lays each row out by position.

A line with a JSON syntax error, JSON that decodes to no object, and a record
`required_columns` refuses each resolve to a reason string; a line that nests past the decoder's depth, or holds an
integer past Python's digit limit, raises. A blank line comes back with neither a row nor a
reason, which is what keeps it out of the malformed tally.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from orchestrator.observability.analytics.sync.columns import (
    JSONB_COLUMNS,
    TABLE_COLUMNS,
)
from orchestrator.observability.analytics.sync.evidence import derived_columns
from orchestrator.observability.analytics.sync.records import (
    content_hash,
    extra_columns,
    required_columns,
)


def split_row(record: dict) -> tuple[dict, dict] | None:
    """Promote known columns, derive the evidence ones, and route the rest to `extras`.

    Returns (columns, extras), or None where `required_columns` refuses the record.
    """
    columns = required_columns(record)
    if columns is None:
        return None
    extras = extra_columns(record, columns)
    columns.update(derived_columns(record))
    return columns, extras


def build_insert_sql() -> str:
    """Construct the parameterised INSERT whose placeholders `row_values` fills."""
    columns = (
        *TABLE_COLUMNS,
        "extras",
        "source_path",
        "source_line",
        "content_hash",
    )
    placeholders = ", ".join("%s" for _ in columns)
    column_list = ", ".join(columns)
    return f"INSERT INTO analytics_events ({column_list}) VALUES ({placeholders}) ON CONFLICT (content_hash) DO NOTHING"


@dataclass(frozen=True)
class RowProvenance:
    """Source identity and stable dedup hash for one prepared row."""

    source_path: str | None
    source_line: int
    content_hash: str


def row_values(
    columns: dict,
    extras: dict,
    provenance: RowProvenance,
    json_adapter: Callable[[Any], Any],
) -> tuple:
    cells: list[Any] = []
    for col in TABLE_COLUMNS:
        cell = columns.get(col)
        if col in JSONB_COLUMNS and cell is not None:
            cell = json_adapter(cell)
        cells.append(cell)
    cells.append(json_adapter(extras) if extras else None)
    cells.append(provenance.source_path)
    cells.append(provenance.source_line)
    cells.append(provenance.content_hash)
    return tuple(cells)


@dataclass(frozen=True)
class PreparedRecord:
    """One JSONL record's promoted and derived columns, extras, and hash; an optional promoted field is not checked."""

    columns: dict[str, Any]
    extras: dict[str, Any]
    content_hash: str


def prepare_record(
    raw_line: str,
) -> tuple[PreparedRecord | None, str | None]:
    stripped = raw_line.strip()
    if not stripped:
        return None, None
    try:
        record = json.loads(stripped)
    except json.JSONDecodeError:
        return None, "not JSON"
    if not isinstance(record, dict):
        return None, "JSON not an object"
    split = split_row(record)
    if split is None:
        return None, "missing/invalid required keys"
    columns, extras = split
    return PreparedRecord(columns, extras, content_hash(record)), None
