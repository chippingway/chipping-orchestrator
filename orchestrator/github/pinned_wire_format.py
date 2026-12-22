# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The comment wire format the pinned state is written and read in.

The marker a state comment opens on, the patterns its body is read by, the
template it is rendered through, the escape that keeps a payload from closing
that comment early, and the length GitHub takes, so the writer measuring a
body and the reader identifying a record agree on one spelling. Admission
(`pinned_admission`) reads a comment's body through this owner, which itself
reads neither admission nor the model.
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
# the marker and nothing else, anchored at both ends, so an ordinary
# bot-authored comment that merely embeds the marker is not mistaken for state.
#
# Where the payload runs is decided by the ordinary comment marker: every other
# comment this orchestrator posts carries it, appended at its end, or wherever
# its text already put it, in which case it is not appended again. A state
# comment carries it only inside a JSON string -- a key or value the comment
# had no room to escape.
#
# So whatever the payload is -- an object, closed by its brace or cut short of
# it, an array, a string, `7`, `null` -- it is read as JSON strings and the
# text between them. A string spans anything, raw `-->` and the ordinary marker
# included, since a preserved pull-request body can carry both, and a string a
# truncated write cut open runs to the terminator -- an escape it was cut in
# the middle of included, whose backslash is never taken to escape the
# terminator's first character. The text between strings spans a raw `-->` but
# never the marker, which only an ordinary comment's prose puts there, and the
# body may not end on it, which is where an ordinary comment appends it
# whatever string its text left open. A record a truncated write or a hand edit
# damaged -- `[]`, `["-->"]`, `7`, a raw object cut short -- is therefore
# IDENTIFIED as a corrupted state comment whatever its strings quote, while
# ordinary prose opening on a forged marker is no record.
#
# An identified comment is refused by the parser, so neither writer posts a
# record beside it, and a caller that would have read the miss as "this issue
# recorded nothing" is told otherwise.
#
# Every bot comment carrying the marker is matched against this on every read,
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
# inside that payload. The replacement is the JSON escape for `>`, so a reader
# decodes it back to the terminator it stands for without knowing anything
# about this: what is escaped is the SERIALIZED form, never the value. It can
# introduce no terminator of its own, since it carries no `>` at all.
_COMMENT_CLOSE = "-->"

_ESCAPED_COMMENT_CLOSE = r"--\u003e"

# How long a comment body GitHub accepts. A write past it is refused, so a
# caller about to add something large to the pinned state -- a preserved pull
# request body, a recorded child manifest -- asks `pinned_state_body` what the
# comment would become and measures it against this rather than finding out
# from a failed request after the work it was recording has been paid for.
MAX_PINNED_BODY = 65536


def pinned_state_body(state_data: dict, *, escaped_in_full: bool = False) -> str:
    """Return the comment body one pinned state is written as.

    The one rendering of it, so a caller measuring what a write would produce
    measures the write rather than an approximation of it.

    The payload is wrapped in an HTML comment, so a value carrying that
    comment's terminator would close it early and leave everything after it --
    the rest of the record, whatever a stage happens to have written -- as
    visible issue text. Values are not this owner's to sanitize: an agent's
    explanation, a preserved pull-request body, a human's own words all reach
    here as somebody wrote them. So the terminator is escaped in the SERIALIZED
    form and nowhere else, as the JSON escape for its last character, which
    every reader decodes back to exactly what was stored. Nothing else about
    the payload changes, and a body written before this reads back the same.

    That escape is five characters an occurrence, and a record already on an
    issue never paid them. One accepted at the ceiling with terminators in it
    -- a preserved pull-request body is where they come by the thousand --
    escapes into a comment GitHub refuses, and the write that would carry it
    is the write a stage's park, its notice, or its recorded outcome rides out
    on. Losing those to a rendering is the worse trade of the two: the record
    is what a later tick reads, while the escape only decides how the comment
    LOOKS. So a payload the escape puts past the limit is written exactly as
    it was stored, which is the rendering the binary that accepted it gave it,
    and which every reader here still parses -- the object form spans the
    terminator on the way back.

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
