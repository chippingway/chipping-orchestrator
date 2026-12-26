# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one numeric, flag, or vocabulary field in a pinned comment reads back as.

The pinned comment is JSON a human can edit, an older binary may have written,
and a newer one has to survive reading, so nothing here trusts the type it
finds. Each reader answers with the field's own default instead of raising: a
pinned field is read on an issue that may already have committed work, and a
`TypeError` out of a state read would strand that work behind a crash on every
poll rather than behind a decision somebody can act on.

Fail-closed is the rule for every reader, and each field is read for what it
actually is rather than for its Python type. A count that is negative is not a
measurement and an identity that is not positive is not an issue or a cycle:
each reads back absent, which downstream is "not measured", "not adjudicated",
or "may not split", and never a value a later tick would act on. A flag is
literal: only JSON `true` is set, because a hand-edited "false" is a string,
and reading it for its truthiness would arm a cancellation or a pending
restart nobody wrote.

The one thing this owner does not do is convert. `whole_number` is where that
line is drawn, and it is deliberately narrower than `int(...)`. A bool is an
`int` in Python, `2.9` truncates to 2, a float can be infinity, and a numeric
string converts -- and every one of those, taken as a count, is a number
nothing wrote: a cycle identity of 1 minted out of `True`, a lineage depth of 2
out of 2.9, an `OverflowError` out of a JSON number decoded as infinity. Only a
real integer is a count here, and everything else is absent; `optional_count`
is the gate's form of the same rule for a field that may be unset.

This owner imports nothing from the package, so the git and GitHub layers read
a typed field with the reader the workflow reads it with. The object-id rules
are on `pinned_formats` and the free-text rules on `pinned_text`.

A field read with `as_recorded_number` is bounded too, for a reason the other
readers do not have: the identities and the revision a record holds that way
are COPIED into the records written after it, so a number wider than anything
the far side ever issued is a record that fits the comment now and later
settles into one GitHub refuses -- after the work it describes is already on
the thread, where nothing can still be repaired.
"""
from __future__ import annotations

from enum import StrEnum
from typing import Any

# The range GitHub issues its identities out of, which a revision counted
# beside them is a small ordinal inside.
_RECORDED_NUMBER_BITS = 63

# The widest number `as_recorded_number` reads back. Anything past this ceiling
# is a value nothing on the far side ever wrote -- and, unbounded, one a later
# write copying it could not be measured against.
MAX_RECORDED_NUMBER = 2 ** _RECORDED_NUMBER_BITS - 1


def whole_number(given: Any) -> bool:
    """Whether a value is a real integer -- not a bool, float, or string."""
    return isinstance(given, int) and not isinstance(given, bool)


def optional_count(given: Any) -> bool:
    """Whether a value is an absent or a real, non-negative count."""
    if given is None:
        return True
    return whole_number(given) and given >= 0


def as_count(raw: Any) -> int | None:
    """Return a counted field, or None unless it is a real, non-negative one.

    A threshold, an additions total, and a generation counter are all counts:
    zero is a real answer, and a negative is a value nothing measured -- one
    that would otherwise make an unmeasured candidate report as oversized.
    """
    if not whole_number(raw) or raw < 0:
        return None
    return raw


def as_identity(raw: Any) -> int | None:
    """Return an identity field, or None unless it is a positive whole number.

    Cycles, issues, pull requests, and comment ids all start at 1: a zero or a
    negative is not one of them, and reading it as a live identity would put a
    record on an audit line nothing can be joined to.
    """
    number = as_count(raw)
    return number if number else None


def as_recorded_number(raw: object) -> int | None:
    """Return one recorded identity or revision, or None unless it is one.

    Positive, whole, and inside the ceiling above. The bound is what the
    records written after this one depend on rather than anything the pull
    request or the comment itself needs: every number read this way is written
    again into them, so a reader that accepted an arbitrarily wide one would
    accept a record whose later write is larger than any measurement taken
    before it.
    """
    number = as_identity(raw)
    if number is None or number > MAX_RECORDED_NUMBER:
        return None
    return number


def as_flag(raw: Any) -> bool:
    """Return a boolean field, set only by the literal this workflow writes."""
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
