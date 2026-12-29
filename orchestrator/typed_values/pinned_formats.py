# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What an object id or a digest in a pinned comment has to look like.

The question a reader of a commit or fingerprint field asks of a raw value
-- is it a whole object id, a whole digest -- in the one place that answers
it, because both ends need the same answer: the reader that types a pinned
field, and the gate that decides whether a record may be written. A rule
spelled twice would let the pinned comment accept what the sink refuses, or
the sink emit what the state could never have held.

Why the lengths are exact is in `docs/state-machine.md#pinned-state` ("Late
generation state").
"""
from __future__ import annotations

import re
from typing import Any

# A git object id, in either hash git writes: SHA-1 or SHA-256.
COMMIT_LENGTHS = frozenset((40, 64))

# A SHA-256 digest.
DIGEST_LENGTHS = frozenset((64,))

_HEX_ONLY = re.compile(r"\A[0-9a-f]+\Z")


# What a refusal names in place of a value it could not vouch for. A refusal
# is raised about values that just failed to prove themselves, so the one
# thing it may not do is repeat them: an exception message is read by a log,
# and a log is the same surface one step over from the sinks the refusal was
# protecting.
UNNAMED = "?"


class InvalidLateValue(Exception):
    """A late value is not something this domain may hold, write, or record.

    Defined here so a caller catches one exception rather than one per layer.
    """


def is_hex_of(given: Any, lengths: frozenset) -> bool:
    """Whether a value is lowercase hex of exactly one of the lengths asked for."""
    if not isinstance(given, str) or len(given) not in lengths:
        return False
    return _HEX_ONLY.match(given) is not None


def as_hex(raw: Any, lengths: frozenset) -> str | None:
    """Return a hex field of exactly one of those lengths, or None."""
    return raw if is_hex_of(raw, lengths) else None


def optional_commit_id(given: Any) -> bool:
    """Whether a value is an unset or a whole git object id."""
    if given is None or given == "":
        return True
    return is_hex_of(given, COMMIT_LENGTHS)
