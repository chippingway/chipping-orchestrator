# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the holds on an issue's writer claim tell the pollers that share it.

Two questions a claim's `True` or `False` cannot answer, both about a reading
taken before the claim was asked for. The holder's is whether another poller
has held the issue since that read (`moment`, `undisturbed_since`). The
contender's is which late cycle the standing hold is retiring
(`note_retirement`, `noted_retirement`), which the record may no longer name.

What each answer decides is in `docs/architecture.md#process-model` ("Issue
writer claims"), and what the notes are written on in `writer_claims`.
"""
from __future__ import annotations

import logging

from orchestrator.scheduler import writer_claims

log = logging.getLogger("orchestrator.scheduler")

_RETIRING_KEY = "retiring-cycle"
_RETIRING = f"{_RETIRING_KEY}="


def note_retirement(repo_id: int, issue_number: int, cycle_id: int) -> None:
    """Say on the claim this process holds that its hold retires `cycle_id`.

    The note stands for the rest of the hold. Nothing is written where this
    process holds no writer claim on the issue. A note that cannot be written, or is cut
    short and taken back, costs only what the contender would have kept, so it is
    logged rather than raised: the retirement it describes is the work, and
    the note is not.
    """
    path = writer_claims.claim_path(repo_id, issue_number)
    try:
        writer_claims._holdings.noted(path, f"{_RETIRING}{int(cycle_id)}\n")
    except OSError as error:
        log.warning(
            "writer claim note repo_id=%s issue=#%d could not record the "
            "retirement of cycle %d (%s at %s)",
            repo_id, issue_number, cycle_id, error, path,
        )


def noted_retirement(repo_id: int, issue_number: int) -> int | None:
    """The cycle the hold on this issue's claim noted it is retiring, if any.

    Read without the lock, which a contender cannot take. A file that cannot
    be opened, or one carrying no note, answers `None`.
    What reads as a whole record, and which hold still stands, are `_Left`'s.
    """
    path = writer_claims.claim_path(repo_id, issue_number)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    left = writer_claims._Left.read(text)
    noted = left.fields.get(_RETIRING_KEY, "")
    return int(noted) if left.standing and noted.isdecimal() else None


def moment() -> int:
    """Now, on the clock release stamps are taken from (`writer_claims._Holdings.moment`)."""
    return writer_claims._holdings.moment()


def undisturbed_since(repo_id: int, issue_number: int, read_at: int) -> bool:
    """Whether no other poller has held this issue since `read_at`, as far as this process has found.

    How far that reaches under the issue's claim is `_Holdings.undisturbed_since`'s.
    A `False` can also be a hold whose end nothing says (`_Left.ended_elsewhere`).
    """
    return writer_claims._holdings.undisturbed_since(writer_claims.claim_path(repo_id, issue_number), read_at)
