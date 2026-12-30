# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a pinned record, written, reads back equal to itself.

A record written in a shape its own reader refuses reads back as damage on the
very next tick, and the issue then carries a record nobody can act on in place
of the one the write was for. What a caller stages, and whether it asks at all,
stays the caller's.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class RoundTrip:
    """One record written and read back, true where it read back equal to itself.

    `written` is the object the record was encoded as, None where the encoder
    had none; `read` is what the decoder answered for it -- its refusal, where
    a decoder explains itself -- and None where nothing was written.
    """

    written: Any
    read: Any
    held: bool

    def __bool__(self) -> bool:
        """Whether the record read back equal to itself."""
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
