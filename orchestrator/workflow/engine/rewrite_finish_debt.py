# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The report debt a landed base rewrite leaves its pull request owing, staged only where its write has room.

The room is measured on the whole write that carries the debt (`announcement`) and
on the comment as it stands, since a round wider than everything the announcement
adds makes that write the narrower of the two. A debt short of either room stops
the finish before it announces anything, for a human to make room (`unrecorded`).
Over a standing claim the rewrite cannot be carried onto, the debt's own owner
refuses the rewrite and leaves that claim as it is, and the finish goes on with no
debt recorded (`report_rewrite_room` tells the two refusals apart).

What the debt is, and what follows either refusal, is in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

import copy
import logging

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.auto_rebase import state as _base_sync_state
from orchestrator.workflow.engine import (
    comments as _comments,
    report_rewrite_debt as _rewrite_debt,
    report_rewrite_room as _rewrite_room,
)
from orchestrator.workflow.engine.rewrite_finish_models import LandedFinish

log = logging.getLogger("orchestrator.workflow")

# Why a landed head's route stops short of review, in the operator's own terms.
_UNRECORDED = (
    "{mentions} PR #{pr} now stands on `{published}`, which the orchestrator's "
    "auto rebase pushed over `{replaced}`, and the report debt that head is "
    "owed does not fit on this issue's pinned state comment. Routed to "
    "`workflow:validating` without it, the reviewer would be handed the report "
    "of the head it replaced, so the route stops here with the push kept and "
    "nothing routed. Remove records this issue no longer needs from the pinned "
    "state comment, then reply on this issue with anything to finish the route."
)


def announcement(state: PinnedState, head: str, *, announced: bool = False) -> PinnedState:
    """A copy of `state` with the checkpoint that announces `head` laid over it.

    The notice's ledger entry is reserved at the widest id a comment is
    recorded at. Nothing is added where the head is `announced` already.
    """
    written = PinnedState(state_data=copy.deepcopy(state.state_data))
    if not announced:
        _comments._reserve_comment_slot(written, _pinned_values.MAX_RECORDED_NUMBER)
        written.set(_base_sync_state._PENDING_ANNOUNCED_EVENT, head)
        written.set(_pinned_keys.REVIEW_ROUND, 0)
        written.set(_base_sync_state._PENDING_ANNOUNCED_SHA, head)
    return written


def fits(finish: LandedFinish, *, announced: bool) -> bool:
    """False only where the comment the tick holds has no room for `finish`'s debt on its write; stages nothing."""
    staged = PinnedState(state_data=copy.deepcopy(finish.state.state_data))
    measured = announcement(staged, finish.head, announced=announced)
    return stages(finish, staged, measured)


def stages(finish: LandedFinish, staged: PinnedState, measured: PinnedState) -> bool:
    """Stage `finish`'s debt on `staged`, measured on `measured` first; False only where there is no room for it.

    `measured` is the write the debt rides, staged with the debt too, and
    `staged` the comment as it stands. The rewrite proposed runs from the anchor
    the landing replaced to the head it published, on its branch; the debt
    staged for it is the debt owner's to say, and over one still unpaid can name
    an earlier head as replaced (`report_rewrite_debt.RewriteDebt.retargeted`).
    A refusal for anything but room leaves both as they were and answers True:
    the finish goes on without the claim.
    """
    rewrite = _rewrite_debt.RewriteDebt(
        pr_number=finish.pr_number,
        branch=finish.landed.candidate.branch,
        previous_head=finish.anchor,
        rewritten_head=finish.head,
    )
    for reading in (measured, staged):
        if not _rewrite_debt.records_rewrite(reading, rewrite):
            return not _for_want_of_room(finish, reading, rewrite)
    return True


def unrecorded(finish: LandedFinish) -> str:
    """The park notice of a landed head whose debt the pinned comment has no room for."""
    return _UNRECORDED.format(
        mentions=config.HITL_MENTIONS,
        pr=finish.pr_number,
        published=finish.head,
        replaced=finish.anchor,
    )


def _for_want_of_room(
    finish: LandedFinish, reading: PinnedState, rewrite: _rewrite_debt.RewriteDebt,
) -> bool:
    """Whether the debt owner refused `rewrite` over `reading` for nothing but the comment's room; logged."""
    if not _rewrite_room.outgrows_the_comment(reading, rewrite):
        log.warning(
            "issue=#%d auto rebase published %.8s over %.8s on PR #%d and the report debt standing "
            "there cannot be carried onto it; leaving it as it is",
            finish.issue.number, finish.head, finish.anchor, finish.pr_number,
        )
        return False
    log.error(
        "issue=#%d auto rebase published %.8s on PR #%d and the report debt it is owed does not "
        "fit on the pinned state comment; holding the route",
        finish.issue.number, finish.head, finish.pr_number,
    )
    return True
