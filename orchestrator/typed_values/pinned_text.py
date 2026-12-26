# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a free-text pinned value has to be before anything reads or records it.

The text half of the typed-value rules whose object-id half is on
`pinned_formats` and whose numeric half is on `pinned_values`, kept apart so
each owner stays one readable module. Like them, this one imports nothing from
the package, so a reader in any layer that holds a text field to one of these
rules asks the same predicate rather than a copy of it.

`bounded_line` is `is_bounded_text` read the other way round, and it is here
for that reason rather than beside any one emitter: it shapes a raw diagnostic
into exactly what `is_bounded_text` would accept, so a field recording free
text is bounded by the predicate that guards it instead of by a caller's own
idea of the limit.

A field whose reader asks `carries_utf8` is held to what UTF-8 can carry,
which is not the same as what `str` can hold: the pinned comment is JSON, and
JSON spells a lone surrogate as an escape any decoder reads back into a string
Python will not encode. Recorded, that value survives every read and raises at
the far end -- where a report is hashed for its content revision, or handed to
a request -- so such a reader refuses it at the point it is read instead.
`as_text` asks no such question: it is the reader for the free text no sink
carries, where being a string is the whole contract.

`shaped` is the reader for a field whose whole spelling a pattern decides --
the pinned key a frozen record is named by, say -- answering the string or
None, never raising.
"""
from __future__ import annotations

import re
from typing import Any


def is_bounded_text(given: Any, limit: int) -> bool:
    """Whether a value is one bounded, single-line, untrimmed-free string.

    What a resource target has to satisfy to be usable as an identifier: it is
    never recorded, but it is digested into one, and a value carrying line
    breaks or unbounded length is not a ref, a branch, or an issue number. It
    is what a recorded diagnostic has to satisfy too, where "one line" is the
    whole of the bound rather than half of it.

    Single-line is asked as `splitlines` rather than as a search for one
    newline character, because the readers on the far side of these fields
    break on more than that one: a lone carriage return, a form feed, and the
    two Unicode separators each start a new line in a terminal, an editor, a
    `jq` rendering, and a Postgres value read back. A value that displays as
    two lines is two lines, whichever character made it so, so the answer here
    is the same one the reducer beside this takes.
    """
    if not isinstance(given, str) or not given:
        return False
    if len(given) > limit or given != given.strip():
        return False
    return len(given.splitlines()) == 1


def bounded_line(given: Any, limit: int) -> str | None:
    """Return what one free-text diagnostic may be recorded as, or None.

    The reducer `is_bounded_text` is the predicate for. What a failed step
    wrote is the only account of WHY it failed, and it arrives as whatever the
    process that wrote it produced: the first line that says anything is the
    diagnostic, and what follows it is advice, hints, and the remote's banner.
    A line past the limit is cut rather than dropped, because the head of
    "fatal: could not read Username" locates the fault and nothing at all
    locates nothing.

    None where there is nothing to carry -- an absent value, one that is not
    text, and a value whose every line is blank -- so an emitter never offers
    a field it has no diagnostic for.

    What it answers with always satisfies `is_bounded_text`, which is the
    point of the two sitting together: `splitlines` breaks on every separator
    that predicate refuses, so a line taken from it carries none of them.
    """
    if not isinstance(given, str):
        return None
    for line in given.splitlines():
        reported = line.strip()
        if reported:
            return reported[:limit].rstrip()
    return None


def carries_utf8(written: str) -> bool:
    """Whether recorded text is text UTF-8 can carry.

    The pinned comment is JSON, and JSON spells a lone surrogate as an escape
    every decoder reads back into a `str` Python refuses to encode. Nothing
    between the read and the far end notices: it round trips through the
    comment, matches every field pattern, and raises at the digest that hashes
    a report or the request that carries it -- on a tick nobody is watching,
    with the record already written.
    """
    try:
        written.encode()
    except UnicodeEncodeError:
        return False
    return True


def shaped(raw: Any, shape: re.Pattern[str]) -> str | None:
    """A string whole-matching `shape`, or None."""
    if not isinstance(raw, str) or shape.fullmatch(raw) is None:
        return None
    return raw


def as_text(raw: Any) -> str | None:
    """Return a free-text field, or None when it is absent or not a string.

    The fields read this way -- a declared scope, a held PR body, a stamp --
    are the ones no sink carries and no vocabulary bounds, so what they must
    be is a string and nothing more.
    """
    return raw if isinstance(raw, str) else None
