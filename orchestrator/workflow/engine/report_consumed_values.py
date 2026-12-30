# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The bookkeeping a recorded transaction may close, and what it may set it to.

Both kinds of write are recorded as `[[field, value], ...]` and APPLIED to the
pinned comment: the watermarks over the input the run consumed, which this
module bounds per field, and the route bookkeeping its road closes, whose
vocabulary the caller names (`recorded_pairs`).

Why the pairs are bounded and read all or nothing, and the watermarks only
ratcheted forward, is in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

from collections.abc import Callable
from types import MappingProxyType

from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_keys as _pinned_keys,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.engine import delivery_fields as _delivery_fields

# How many members a recorded pair has: the field, and what it is set to.
_PAIR = 2


def _counted(consumed: object) -> bool:
    """Whether a watermark was recorded as a real comment id, inside its range.

    Zero is a real answer -- it is what an empty surface is initialized at,
    the scan from its beginning that crosses nothing -- and a negative is a
    value nothing wrote.
    """
    if not _pinned_values.whole_number(consumed) or consumed < 0:
        return False
    return consumed <= _pinned_values.MAX_RECORDED_NUMBER


def _digest(consumed: object) -> bool:
    """Whether a requirements baseline was recorded as a whole digest.

    The one consumed input that is not an id. A truncated one would match no
    freshly computed hash, reading as an edit nobody made.
    """
    return _formats.is_hex_of(consumed, _formats.DIGEST_LENGTHS)


# Every pinned field a completed transaction may advance on behalf of the run
# that consumed the input, with what each one may be set to. The fields are the
# producer's (`delivery_fields`), plus the requirements revision
# the same snapshot settles -- so a surface added there is consumable here on
# the commit that adds it rather than on the tick that refuses a record for it.
_CONSUMABLE_FIELDS = MappingProxyType({
    **dict.fromkeys(_delivery_fields.WATERMARK_FIELDS, _counted),
    _pinned_keys.USER_CONTENT_HASH: _digest,
})


# The fields themselves, for a write that declares each one it may advance.
CONSUMABLE_FIELDS = frozenset(_CONSUMABLE_FIELDS)


def names_a_field(pair: object) -> bool:
    """Whether one recorded pair is shaped like a field and what it is set to.

    Asked before either vocabulary is, because a vocabulary is a mapping and a
    mapping is asked with a KEY: JSON carries arrays and objects, so a recorded
    `[[], 1]` would reach the lookup as an unhashable field name and raise out
    of a state read instead of reading back as damage.
    """
    if not isinstance(pair, list) or len(pair) != _PAIR:
        return False
    return isinstance(pair[0], str)


def consumable(pair: object) -> bool:
    """Whether one recorded pair is a watermark a completion may advance.

    Both halves, because the field is what says what the value MEANS: an id
    recorded as text is not a smaller claim than an unknown key, it is the same
    damage one owner further on, where the scan that decides what feedback is
    fresh compares against it.
    """
    if not names_a_field(pair):
        return False
    consumed_field, consumed = pair
    allowed = _CONSUMABLE_FIELDS.get(consumed_field)
    return allowed is not None and allowed(consumed)


def recorded_pairs(
    raw: object, allowed: Callable[[object], bool],
) -> tuple | None:
    """Return one recorded `[[field, value], ...]` group, or None for damage.

    All or nothing, since applied half-way the round advances while the
    bookmark it was spent for stays pending. An EMPTY list is the ordinary
    "nothing owed", while an absent or `null` group is damage.

    `allowed` is the vocabulary bounding the group's members, asked only of a
    pair `names_a_field` passed.
    """
    if not isinstance(raw, list):
        return None
    if not all(names_a_field(pair) and allowed(pair) for pair in raw):
        return None
    return tuple((pair[0], pair[1]) for pair in raw)


def advance_consumed(state, pairs: tuple) -> None:
    """Advance the watermarks a run consumed, forward only.

    A boundary already further on stays where it is, since the record was made
    before the publication it describes: moved BACKWARDS, it would hand a
    comment consumed since to the next scan as fresh feedback.

    The one field that is not a boundary is the requirements baseline, which is
    a digest: there is no "forward" for it, so it is set as recorded.
    """
    for consumed_field, consumed in pairs:
        prior = state.get(consumed_field)
        if isinstance(consumed, int) and isinstance(prior, int) and prior > consumed:
            continue
        state.set(consumed_field, consumed)


def close_bookkeeping(state, pairs: tuple) -> None:
    """Set each field a completed transaction closes to the value it froze, so a replay counts a round once."""
    for owed_field, spent in pairs:
        state.set(owed_field, spent)
