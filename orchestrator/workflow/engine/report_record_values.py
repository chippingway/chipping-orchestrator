# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What each field of a recorded report transaction may be.

The pinned comment is JSON a human can edit and an older binary may have
written, so every reader here answers with an absence or a refusal rather than
raising, for the reason the shared pinned readers do
(`typed_values/pinned_values`). Each field is read for what it IS rather than
for its Python type, and the report text alone is read for WHY it is refused.
The records these fields make up, and why their text and numbers are bounded,
are in `docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import re
from enum import StrEnum

from orchestrator.github import comments as _trust
from orchestrator.github.pinned_wire_format import MAX_PINNED_BODY
from orchestrator.typed_values import pinned_text as _pinned_text

# What the rest of a pinned comment is left when a report is recorded in it.
# The record shares the comment with the late generation, the watermarks, the
# bookmarks, and the comment-id ledger, and a report as long as the comment
# itself is one whose own write is refused.
_RECORD_HEADROOM = 8192

# How long a recorded report may be. A report past it is refused where it is
# declared rather than cut, for the reason `github/developer_reports` gives.
MAX_REPORT_TEXT = MAX_PINNED_BODY - _RECORD_HEADROOM

# How long a branch name this domain will carry may be, counted in CODEPOINTS
# rather than in what a comment charges for them: the pattern below admits
# ones outside the BMP, and each of those is written as a surrogate pair.
# Published, like the slug halves below, because a record written BEFORE the
# publication it will be bound to has to reserve the room that publication's
# subject will take.
MAX_BRANCH = 256

# How long each half of one repository slug may be.
MAX_SLUG_HALF = 100

# How a receipt has to be spelled for the report header to carry it verbatim,
# which is the same spelling `github/developer_reports.py` holds one to: a
# receipt the header cannot carry names a comment no retry could find.
_RECEIPT = re.compile("[A-Za-z0-9_.-]{1,128}")

# One repository, both halves bounded (`MAX_SLUG_HALF`). Anything else is not a
# repository this transaction could be held against.
_SLUG = re.compile(
    f"[A-Za-z0-9-]{{1,{MAX_SLUG_HALF}}}/[A-Za-z0-9._-]{{1,{MAX_SLUG_HALF}}}",
)

# One ref line: no whitespace and nothing below U+0020, so nothing that would
# make a recorded branch two lines when something reads it back.
_BRANCH = re.compile(r"[^\s\x00-\x1f]+")


def as_receipt(raw: object) -> str | None:
    """Return the transaction receipt recorded, or None unless it is one."""
    if not isinstance(raw, str) or _RECEIPT.fullmatch(raw) is None:
        return None
    return raw


def as_slug(raw: object) -> str | None:
    """Return the repository a transaction is bound to, or None unless it is one."""
    if not isinstance(raw, str) or _SLUG.fullmatch(raw) is None:
        return None
    return raw


def as_branch(raw: object) -> str | None:
    """Return the branch a transaction is bound to, or None unless it is one.

    Bounded, single-line, and encodable, since the pattern above admits every
    surrogate a JSON escape can spell.
    """
    if not isinstance(raw, str) or len(raw) > MAX_BRANCH:
        return None
    if not _pinned_text.carries_utf8(raw):
        return None
    return raw if _BRANCH.fullmatch(raw) else None


class RecordRefusal(StrEnum):
    """Why a recorded report, or the record carrying it, reads back as nothing.

    `RESERVED_RECEIPT` is a report quoting a receipt marker of this
    orchestrator's anywhere in its text -- inline code, a fence, and a
    quotation included (`github.comments.carries_reserved_marker`). `REPORT_TOO_LONG`
    is a report past `MAX_REPORT_TEXT`. `INVALID_RECORD` is every other
    refusal: a report that is not text, says nothing, or cannot be encoded, and
    any identity, subject, location, routing, or bookkeeping member that will
    not read.

    The two report refusals are kept apart from the third because the developer
    who wrote the report can correct either by writing it again, and correct
    them differently, while an invalid record may be no fault of the report's.
    No pinned record keeps which refusal it was.
    """

    RESERVED_RECEIPT = "reserved_receipt"
    REPORT_TOO_LONG = "report_too_long"
    INVALID_RECORD = "invalid_record"


def report_text_refusal(raw: object) -> RecordRefusal | None:
    """Return why one recorded report is refused, or None for a report.

    One answer per text, asked in a fixed order. What is not a report at all
    -- not text, only whitespace, or text UTF-8 cannot carry -- is invalid
    before its content is judged. A text both quoting a receipt and past the
    ceiling is named by the receipt, the refusal its author could not have
    measured for themselves. The published format refuses a receipt marker too
    (`github/developer_reports.py`), so one recorded here would strand its
    transaction.
    """
    if not isinstance(raw, str) or not raw.strip():
        return RecordRefusal.INVALID_RECORD
    if not _pinned_text.carries_utf8(raw):
        return RecordRefusal.INVALID_RECORD
    if _trust.carries_reserved_marker(raw):
        return RecordRefusal.RESERVED_RECEIPT
    if len(raw) > MAX_REPORT_TEXT:
        return RecordRefusal.REPORT_TOO_LONG
    return None
