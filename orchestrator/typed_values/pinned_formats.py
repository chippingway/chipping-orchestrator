# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What an object id or a digest in a pinned comment has to look like.

The question every reader of a commit or fingerprint field asks of a raw value
-- is it a whole object id, a whole digest -- in the one place that answers
it, because both ends need the same answer: the reader that types a pinned
field, and the gate that decides whether a record may be written. A rule
spelled twice would let the pinned comment accept what the sink refuses, or
the sink emit what the state could never have held.

This owner imports nothing from the package, and neither do the two beside it:
the numeric, flag, and member readers on `pinned_values` and the free-text
rules on `pinned_text`. Each holds the predicates its own readers are built on,
so the git and GitHub layers ask the predicates the workflow asks rather than
spelling them again, and importing one loads nothing but its own package
marker -- no GitHub client and no configuration.

`is_hex_of` is what keeps a commit field a commit and a fingerprint a
fingerprint. The SHAs a record freezes are the evidence a reconciliation acts
on and the fields an analysis joins on, so a value that is not spelled like the
thing it claims to be is not one -- which is also what stops prose reaching a
sink through a field named for a SHA. `as_hex` is the reader over it, and
`optional_commit_id` the gate's form of it for a field that may be unset.

The lengths are exact, and each field says which it wants, because "hex of
some length" is not a contract. A recorded commit is a whole object id, in
either hash git writes; a local fingerprint is a whole SHA-256 digest. An
abbreviation is not a commit anything here recorded -- nothing writes one, so
one in a pinned comment came from somewhere else and cannot be reconciled
against -- and a truncated digest is not a hash of anything, so comparing
content against it would answer "changed" forever.

`InvalidLateValue` is the refusal the late split's event contract, pinned
transforms, and record boundary raise. It sits beside these predicates because
an owner that decides a value is unusable has to say so in a way every other
owner recognizes, and this is the module all of them already name, so a caller
catches one exception rather than one per layer.
"""
from __future__ import annotations

import re
from typing import Any

# A whole git object id, in either hash git writes: SHA-1 or SHA-256. Nothing
# here ever records an abbreviation, so nothing here reads one back.
COMMIT_LENGTHS = frozenset((40, 64))

# A whole SHA-256 digest, which is what the local fingerprints are.
DIGEST_LENGTHS = frozenset((64,))

_HEX_ONLY = re.compile(r"\A[0-9a-f]+\Z")


# What a refusal names in place of a value it could not vouch for. A refusal
# is raised about values that just failed to prove themselves, so the one
# thing it may not do is repeat them: an exception message is read by a log,
# and a log is the same surface one step over from the sinks the refusal was
# protecting.
UNNAMED = "?"


class InvalidLateValue(Exception):
    """A late value is not something this domain may hold, write, or record."""


def is_hex_of(given: Any, lengths: frozenset) -> bool:
    """Whether a value is hex of exactly one of the lengths asked for."""
    if not isinstance(given, str) or len(given) not in lengths:
        return False
    return _HEX_ONLY.match(given) is not None


def as_hex(raw: Any, lengths: frozenset) -> str | None:
    """Return a hex field of exactly one of those lengths, or None.

    What keeps a commit field a commit and a fingerprint a fingerprint: the
    caller names the shape its own field has -- a whole object id for a frozen
    commit, a whole digest for a local fingerprint -- so text that is not one,
    an abbreviation included, is not a value to carry forward.
    """
    return raw if is_hex_of(raw, lengths) else None


def optional_commit_id(given: Any) -> bool:
    """Whether a value is an unset or a whole git object id."""
    if given is None or given == "":
        return True
    return is_hex_of(given, COMMIT_LENGTHS)
