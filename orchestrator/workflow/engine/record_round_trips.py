# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a pinned record, written, reads back as exactly itself.

Writers of the report, evidence, final-documentation, and rewrite-debt records
ask their own reader about a record before they stage it: one written in a
shape that reader refuses reads back as damage on the very next tick, and the
issue then carries a record nobody can act on in place of the one the write
was for. Where a writer asks, it asks here -- encode, decode what was written,
compare -- rather than spelling the check again.

The answer is true exactly where the record read back as itself, and it keeps
what the check produced: the object the record was written as, which a caller
may stage, and what the decoder read it back as, which is the refusal a caller
whose reader explains itself may pass on. What a caller stages, and whether it
asks at all, stays the caller's. An encoder answering None -- a record it has
no object for -- is a record that does not round-trip, and nothing is decoded
for it.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RoundTrip:
    """One record written and read back, true exactly where it read back as itself.

    `written` is the object the record was encoded as, None where the encoder
    had none; `read` is what the decoder answered for it, None where nothing
    was written.
    """

    written: Any
    read: Any
    held: bool

    def __bool__(self) -> bool:
        """Whether the record read back as exactly itself."""
        return self.held


def round_trips[Record](
    encode: Callable[[Record], Any],
    decode: Callable[[Any], Any],
    record: Record,
) -> RoundTrip:
    """Write `record` with `encode`, read that back with `decode`, and say whether it came back as `record`."""
    written = encode(record)
    if written is None:
        return RoundTrip(written=None, read=None, held=False)
    read = decode(written)
    return RoundTrip(written=written, read=read, held=read == record)
