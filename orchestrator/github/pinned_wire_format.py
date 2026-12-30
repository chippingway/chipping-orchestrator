# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The comment wire format the pinned state is written and read in.

The marker a state comment opens on, the patterns its body is read by, the
template it is rendered through, the escape that keeps a payload from closing
that comment early, and the length GitHub takes, so the writer measuring a
body and the reader identifying a record agree on one spelling. What each of
them protects is in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import json
import re

from orchestrator.github import comments as _comments

PINNED_STATE_MARKER = "<!--orchestrator-state"
PINNED_STATE_RE = re.compile(
    r"<!--orchestrator-state\s+(\{.*?\})\s*-->",
    re.DOTALL,
)
# What a body has to be for the comment carrying it to be the pinned state:
# the marker and nothing else, anchored at both ends. The payload is JSON
# strings, which span anything, and the text between them, which spans a raw
# `-->` but never the ordinary comment marker. A string cut open runs to the
# terminator, whose first character no backslash before it escapes, and the
# body may not end on that marker. Why, and what each rule tells apart, is in
# `docs/security.md#pinned-state-authentication`.
#
# A read matches each bot comment carrying the marker that it reaches against this,
# so no quantifier gives back text another has to scan again: the whitespace
# after the marker and the payload's strings and text are taken possessively,
# and the payload ends directly on the terminator. A long run then costs one
# pass rather than one for every position before it.
_ORDINARY_COMMENT = re.escape(_comments.ORCHESTRATOR_COMMENT_MARKER)
_CLOSING_TERMINATOR = r"-->\s*\Z"
_JSON_STRING = r'"(?:[^"\\]|\\.)*+"'
PINNED_STATE_BODY_RE = re.compile(
    rf"""
    \A\s*<!--orchestrator-state\s++(?!.*{_ORDINARY_COMMENT}\s*\Z)(
        (?:{_JSON_STRING}|(?!{_ORDINARY_COMMENT}|{_CLOSING_TERMINATOR})[^"])*+
        (?:"(?:(?!{_CLOSING_TERMINATOR})(?:[^"\\]|\\(?!{_CLOSING_TERMINATOR}).))*+\\?)?
    ){_CLOSING_TERMINATOR}
    """,
    re.DOTALL | re.VERBOSE,
)
PINNED_STATE_TEMPLATE = "<!--orchestrator-state {payload}-->"

# What ends the comment the payload is wrapped in, and what it is written as
# inside that payload: the JSON escape for `>`, which can introduce no
# terminator of its own, since it carries no `>` at all.
_COMMENT_CLOSE = "-->"

_ESCAPED_COMMENT_CLOSE = r"--\u003e"

# How long a comment body GitHub accepts. A write past it is refused.
MAX_PINNED_BODY = 65536


def pinned_state_body(state_data: dict, *, escaped_in_full: bool = False) -> str:
    """Return the comment body one pinned state is written as.

    The one rendering of it, so a caller measuring what a write would produce
    measures the write rather than an approximation of it.

    The comment's terminator is escaped in the SERIALIZED form and nowhere
    else. A payload the escape puts past the limit is written unescaped, which
    every reader here still parses: losing the write is the worse trade of the
    two, since the record is what a later tick reads, while the escape only
    decides how the comment LOOKS.

    `escaped_in_full` is the escaped rendering whatever its length, for a
    caller deciding whether to accept a record at all: one it takes only
    because its terminators would go out unescaped is a record that leaves
    the rest of the comment as visible issue text.
    """
    payload = json.dumps(state_data, sort_keys=True)
    escaped = PINNED_STATE_TEMPLATE.format(
        payload=payload.replace(_COMMENT_CLOSE, _ESCAPED_COMMENT_CLOSE),
    )
    if escaped_in_full or len(escaped) <= MAX_PINNED_BODY:
        return escaped
    return PINNED_STATE_TEMPLATE.format(payload=payload)
