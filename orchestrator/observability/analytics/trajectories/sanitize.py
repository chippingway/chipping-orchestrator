# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Recursive redaction and bounded trajectory text formatting.

One owner for what a raw stream payload is put through before it is allowed
into a record: every string leaf masked, then what survives cut down to a
head, a tail, and a marker for the middle. The order is the point -- redaction
runs first everywhere, so a secret spanning the elided middle cannot leak as
two halves, and a multiline value is masked on the raw leaf before
serialization escapes the newlines the redactor matches on.

Nothing here reads a setting: the caps a value is truncated to arrive as a
`TrajectoryLimits` snapshot.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from orchestrator.observability.analytics.trajectories.models import TrajectoryLimits

Redactor = Callable[[str], str]


def truncate_head_tail(text: str, head: int, tail: int) -> str:
    """Keep the first `head` + last `tail` chars of `text`, eliding the
    middle with a marker recording how many chars were dropped. Returns
    `text` unchanged when it already fits within `head + tail`."""
    if len(text) <= head + tail:
        return text
    elided = len(text) - head - tail
    head_text = text[:head]
    tail_text = text[-tail:]
    return f"{head_text}\n...[{elided} chars elided]...\n{tail_text}"


def redact_tree(node: Any, redact: Redactor) -> Any:
    """Recursively redact every string leaf of a decoded JSON payload.

    Dict keys are taken for structural field names and pass through
    unredacted. Non-string scalars (numbers, bools, `None`) are returned as-is.
    """
    if isinstance(node, str):
        return redact(node)
    if isinstance(node, dict):
        return {key: redact_tree(child, redact) for key, child in node.items()}
    if isinstance(node, list):
        return [redact_tree(child, redact) for child in node]
    return node


def redact_and_truncate(
    field_value: Any,
    redact: Redactor,
    limits: TrajectoryLimits,
) -> str | None:
    """Redact then per-field head/tail truncate one trajectory value.

    Dict / list content is redacted leaf-by-leaf via `redact_tree`, then
    serialized. A final redact pass over the serialized text is a cheap safety net for any leaf the walk could
    not reach (e.g. a value stringified by `default=str`). An empty string
    yields `None`, as `None` does.
    """
    if field_value is None:
        return None
    if isinstance(field_value, str):
        text = redact(field_value)
    else:
        try:
            text = json.dumps(
                redact_tree(field_value, redact),
                sort_keys=True,
                default=str,
            )
        except (TypeError, ValueError):
            text = str(redact_tree(field_value, redact))
        text = redact(text)
    if not text:
        return None
    return truncate_head_tail(text, limits.field_head, limits.field_tail)
