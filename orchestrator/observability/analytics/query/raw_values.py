# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Reading one raw column back, and telling a cleared multiselect apart.

A NULL stays `None` rather than becoming a
zero the dashboard would render as a measured value. A JSONB cell is the one a
driver may hand back as either an adapted Python object or the raw JSON text, so
an object or an array decodes to the same value either way, and an `extras` blob that is NULL,
or that `decoded_json` returns as no object, reads as an empty mapping: a record whose fields
all have columns of their own and a row whose blob is damaged both carry nothing
a reader can look up.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any


def int_or_none(raw: Any) -> int | None:
    """Narrow one column to an int, keeping a NULL as `None`."""
    if raw is None:
        return None
    return int(raw)


def float_or_none(raw: Any) -> float | None:
    """Narrow one column to a float, keeping a NULL as `None`."""
    if raw is None:
        return None
    return float(raw)


def bool_or_none(raw: Any) -> bool | None:
    """Narrow one column to a bool, keeping a NULL as `None`."""
    if raw is None:
        return None
    return bool(raw)


def decoded_json(raw: Any) -> Any:
    """Decode a JSONB cell a driver may hand back as raw JSON text.

    Text the JSON decoder refuses with a `ValueError`, as it does text that is not valid JSON, reads as None. Nesting
    past the decoder's depth raises `RecursionError` instead, which is not caught here.
    """
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            return None
    return raw


def json_object(raw: Any) -> dict[str, Any]:
    """Narrow a JSONB object cell to a dict, one `decoded_json` returns as anything else reading as empty."""
    decoded = decoded_json(raw)
    if not isinstance(decoded, dict):
        return {}
    return decoded


def empty_filter_selected(selection: Sequence[str] | None) -> bool:
    """True when a multiselect was cleared rather than left unfiltered."""
    if selection is None:
        return False
    return len(selection) == 0
