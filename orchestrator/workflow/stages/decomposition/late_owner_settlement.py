# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist owner-check settlement, cancellation, unreadable parks, and recovery notices.

Cancellation drops the pending claim and records its phase before telemetry.
Recovery announcements are deduplicated within the existing park episode.

The owner read's three answers and the recovery follow-up are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The owner read a
finished run has to pass").
"""
from __future__ import annotations

import logging
from dataclasses import replace

from orchestrator.workflow.engine import comments as _comments, usage as _usage
from orchestrator.workflow.late_split.models import LateFailure
from orchestrator.workflow.late_split.phases import LatePhase
from orchestrator.workflow.stages.decomposition import (
    late_notice as _late_notice,
    late_outcome as _late_outcome,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext

log = logging.getLogger("orchestrator.workflow")


_LAST_ACTION_COMMENT_ID = "last_action_comment_id"

# Stamped on every follow-up so a later tick recognizes one it posted even
# when the pinned write that was supposed to record it never landed. This
# mode's own, not the validating route's: a follow-up from another episode
# must not be able to silence this one.
_RECOVERY_FOLLOWUP_MARKER = "<!--orchestrator-late-owner-recovery-->"

_RECOVERED_FOLLOWUP = (
    ":arrows_counterclockwise: Recovered automatically: this issue's own "
    "state could not be read when the adjudication finished, and now can; "
    "processing resumed. No action needed.\n\n"
    f"{_RECOVERY_FOLLOWUP_MARKER}"
)

_UNREADABLE_PARK = (
    "this issue's oversized committed candidate has been adjudicated, but "
    "whether the issue itself is still open could not be read from GitHub -- "
    "so nothing was published, superseded, or created. The result is "
    "recorded: the next tick takes the same read again without re-running any "
    "agent, and says so here when it succeeds."
)


def _cleared(context: _LateContext) -> None:
    """Drop the claim this read answered, saying so if a park is being retired.

    Only a park THIS guard filed is retired or announced. An issue stopped on
    a question or a stalled revision was never told anything by this guard, so
    there is nothing to take back and nothing of somebody else's to clear.

    Retired whether or not it was ever announced, and announced only if it
    was: a park whose own notice GitHub refused told nobody anything, so there
    is no alarming last word to take back.

    "Was it announced" is asked of the obligation, which is safe HERE and only
    here: the tick reconciles that obligation against the issue before any of
    this runs, so a notice the thread carries has already been discharged from
    what GitHub holds. Without that step the question would answer itself from
    a record, and a post that landed beside a write that did not would read as
    a silence -- costing the human the one sentence this park promises them.
    """
    if _late_park_state._stands_for(context, _late_park_state.PARK_OWNER_UNREADABLE):
        if _late_notice._owed_notice(context) is None:
            _announce_recovery(context)
        _late_parks._answer_park(context)
    context.generation = replace(
        context.generation, owner_check_pending=False,
    )
    _late_park_state._persist(context)


def _cancelled(context: _LateContext) -> None:
    """Mark this cycle cancelled for the cleanup that has to settle it.

    The pending marker goes with it. What it exists for is bringing a tick
    back to this read, and this read has now been taken.

    A park notice still owed goes with it too.

    Recorded and reported ONCE per cycle: a record that already carries the
    mark is left exactly where the FIRST one put it, and only the claim the
    repeat's own read was taken under is dropped.
    """
    if context.generation.cancelled:
        _claim_dropped(context)
        return
    log.warning(
        "issue=#%d was closed while its oversized candidate %s was being "
        "adjudicated; cancelling cycle %d",
        context.issue.number,
        context.generation.candidate_sha,
        context.generation.cycle_id,
    )
    context.generation = replace(
        context.generation.cancel(_usage._now_iso()),
        phase=LatePhase.CANCELLING,
        owner_check_pending=False,
    )
    _late_notice._notice_settled(context)
    _late_park_state._persist(context)
    _late_outcome._emit_cancellation(context)


def _claim_dropped(context: _LateContext) -> None:
    """Take the owner-read obligation off a cycle already marked over.

    Written only where
    one is actually standing: a repeat that owes nothing writes nothing, so
    a cancelled cycle costs a pinned write on the barrier that marked it and
    on none of the barriers after it.
    """
    if not context.generation.owner_check_pending:
        return
    context.generation = replace(
        context.generation, owner_check_pending=False,
    )
    _late_park_state._persist(context)


def _unreadable(context: _LateContext) -> None:
    """Leave the claim standing, and park unless something else already does.

    The claim itself is not written again, and the park is written here with
    its sentence owed and STAGED rather than said.
    """
    _late_outcome._emit_failure(context, LateFailure.OWNER_READ_FAILED)
    if _late_park_state._stands_parked(context):
        log.info(
            "issue=#%d is already parked; leaving the owner read owed rather "
            "than replacing what it is parked on",
            context.issue.number,
        )
        _late_parks._stage_unsuperseded_park(context)
        return
    _late_parks._stage_park(
        context,
        _UNREADABLE_PARK,
        reason=_late_park_state.PARK_OWNER_UNREADABLE,
    )
    _late_park_state._persist(context)


def _announce_recovery(context: _LateContext) -> None:
    """Retire the alarming last word the park this tick answered left behind.

    Posts at most once per park episode, and nothing where no park mention is
    recorded (`last_action_comment_id`): nobody was pinged.
    """
    if context.state.get(_LAST_ACTION_COMMENT_ID) is None:
        return
    if _episode_already_announced(context):
        return
    _comments._post_issue_comment(
        context.gh, context.issue, context.state, _RECOVERED_FOLLOWUP,
    )


def _episode_already_announced(context: _LateContext) -> bool:
    """Whether this park episode's follow-up is already on the thread."""
    watermark = context.state.get(_LAST_ACTION_COMMENT_ID)
    return any(
        _RECOVERY_FOLLOWUP_MARKER in (issue_comment.body or "")
        for issue_comment in context.gh.comments_after(
            context.issue, watermark,
        )
    )
