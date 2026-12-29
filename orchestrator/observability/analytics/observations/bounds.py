# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The limits an observation's text, record, and review batch are held to, and how a record says what it left out.

What each limit cuts or drops is the Task snapshot, Review batch, and Finding assessment records
sections behind `docs/observability.md#analytics-sink-analytics_log_path`.

The numbers come from what a reply carries. A developer report is asked to
stay within 4,000 characters, and the two sentences a published one opens
on ran to 228 characters at the median and 362 at most over a sample of 35;
a description is asked for in one or two sentences within 300, and a
thousand characters keeps every one of those whole with room to spare. An
excerpt is evidence for an operator reading why an attachment was refused,
and its first 500 characters hold the prefix, kind, version, and the start
of the payload. The sink escapes every character past ASCII, at six bytes a
character and twelve for one outside the Basic Multilingual Plane, so a
whole description of non-ASCII text still fits in 8 KiB beside its
identifiers, and the record limit sits there: it binds on a description only
where hundreds of its characters are those widest ones.

Over 182 change requests posted on this repository's pull requests, 495
numbered findings ran to 2,056 characters at the median and 6,421 at most,
and a review numbered 7 at most. A finding keeps 6,000 characters, all but
the longest whole; escaping grew none of them by a tenth, so each fit the
record limit.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

DESCRIPTION_CHARS = 1000

EXCERPT_CHARS = 500

FINDING_CHARS = 6000

FINDINGS_PER_BATCH = 20

EXPLANATION_CHARS = 1000

# Bytes one serialized record may take, its line break aside. The sink
# escapes everything past ASCII, so a line's bytes are its characters.
RECORD_BYTES = 8192

TEXT = "text"

# The characters `jsonb` refuses, and what a record writes in their place.
_UNSTORABLE_RE = re.compile("[\x00\ud800-\udfff]")
_REPLACEMENT = "\ufffd"

CHARS = "chars"

TRUNCATED = "truncated"


@dataclass(frozen=True)
class BoundedText:
    """One text as a record keeps it: the head it kept, if any, and how long the whole was.

    `kept` is None where the record dropped the text whole; `chars` is the
    whole text's length, as redacted wherever the credential search could finish.
    """

    kept: str | None
    chars: int

    @property
    def truncated(self) -> bool:
        """Whether the record holds less than the whole text."""
        return self.kept is None or len(self.kept) < self.chars

    def fields(self) -> dict:
        """The text as a record carries it: `text` where any was kept, its length, and whether it was cut."""
        spelled: dict = {CHARS: self.chars, TRUNCATED: self.truncated}
        if self.kept is not None:
            spelled[TEXT] = self.kept
        return spelled


def storable(text: str) -> str:
    """`text` with every character the analytics database cannot hold replaced, one for one."""
    return _UNSTORABLE_RE.sub(_REPLACEMENT, text)


def bounded(text: str, limit: int) -> BoundedText:
    """`text`, made storable, cut to its first `limit` characters beside its whole length."""
    kept = storable(text)
    return BoundedText(kept[:limit], len(kept))


def fits(line: str) -> bool:
    """Whether one serialized record is within `RECORD_BYTES`."""
    return len(line) <= RECORD_BYTES


def dropped(spelled: dict) -> dict:
    """A bounded text's fields with the text itself dropped, its length kept."""
    return BoundedText(None, spelled[CHARS]).fields()
