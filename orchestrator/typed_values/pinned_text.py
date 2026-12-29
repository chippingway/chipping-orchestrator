# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a free-text pinned value has to be, and what one reads back as."""
from __future__ import annotations

import re
from typing import Any


def is_bounded_text(given: Any, limit: int) -> bool:
    """Whether a value is one non-empty line within `limit`, already stripped.

    Single-line is asked as `splitlines` rather than as a search for one
    newline character, because a reader on the far side of these fields can
    break on more than that one: a lone carriage return, a form feed, and the
    two Unicode separators.
    """
    if not isinstance(given, str) or not given:
        return False
    if len(given) > limit or given != given.strip():
        return False
    return len(given.splitlines()) == 1


def bounded_line(given: Any, limit: int) -> str | None:
    """Return what one free-text diagnostic may be recorded as, or None.

    The first line that says anything, since what follows it is usually advice,
    hints, and the remote's banner.
    A line past the limit is cut rather than dropped, because the head of
    "fatal: could not read Username" locates the fault and nothing at all
    locates nothing.

    None where there is nothing to carry -- an absent value, one that is not
    text, and a value whose every line is blank. Any other answer satisfies
    `is_bounded_text` for the same positive limit.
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
    `json` reads back into a `str` Python refuses to encode. Unrefused at
    the read, it raises at the digest that hashes the text or the request that
    carries it.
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

    Being a string is the whole contract: neither `is_bounded_text` nor
    `carries_utf8` is asked of it.
    """
    return raw if isinstance(raw, str) else None
