# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one numeric, flag, or vocabulary field in a pinned comment reads back as.

The pinned comment is JSON a human can edit, an older binary may have written,
and a newer one has to survive reading, so nothing here trusts the type it
finds. Each reader answers with the field's own default instead of raising: a
pinned field is read on an issue that may already have committed work, and a
`TypeError` out of a state read would strand that work behind a crash on every
poll rather than behind a decision somebody can act on.

No count, identity, or flag is converted: a value that is not already a real
integer, or JSON `true`, reads back unset, whatever `int(...)` or `bool(...)`
would have made of it.
"""
from __future__ import annotations

from enum import StrEnum
from typing import Any

# The range GitHub issues its identities out of, which a revision counted
# beside them is a small ordinal inside.
_RECORDED_NUMBER_BITS = 63

MAX_RECORDED_NUMBER = 2 ** _RECORDED_NUMBER_BITS - 1


def whole_number(given: Any) -> bool:
    """Whether a value is a real integer -- not a bool, float, or string.

    Narrower than `int(...)`, which would mint 1 out of `True` and 2 out of 2.9,
    and raise `OverflowError` out of a JSON number decoded as infinity.
    """
    return isinstance(given, int) and not isinstance(given, bool)


def optional_count(given: Any) -> bool:
    """Whether a value is an absent or a real, non-negative count."""
    if given is None:
        return True
    return whole_number(given) and given >= 0


def as_count(raw: Any) -> int | None:
    """Return a counted field, or None unless it is a real, non-negative one.

    Zero is a real answer, and a negative is a value nothing measured.
    """
    if not whole_number(raw) or raw < 0:
        return None
    return raw


def as_identity(raw: Any) -> int | None:
    """Return an identity field, or None unless it is a positive whole number.

    Cycles, issues, pull requests, and comment ids all start at 1: a zero or a
    negative is not one of them.
    """
    number = as_count(raw)
    return number if number else None


def as_recorded_number(raw: object) -> int | None:
    """Return one recorded identity or revision, or None unless it is one.

    Positive, whole, and at most `MAX_RECORDED_NUMBER`: a recorded number can be
    copied into the records written after it, so an arbitrarily wide one would
    be accepted into a record that fits the comment now and later settles into
    one GitHub refuses.
    """
    number = as_identity(raw)
    if number is None or number > MAX_RECORDED_NUMBER:
        return None
    return number


def as_flag(raw: Any) -> bool:
    """Return a boolean field, set only by JSON `true`.

    A hand-edited "false" is a string, which truthiness would read as set.
    """
    return raw is True


def as_member[Member: StrEnum](members: type[Member], raw: Any) -> Member | None:
    """Return the vocabulary member a wire string names, or None.

    An unknown spelling is a field this binary cannot act on, and answering
    None is what routes it to the same place an absent field goes.
    """
    try:
        return members(raw)
    except (TypeError, ValueError):
        return None
