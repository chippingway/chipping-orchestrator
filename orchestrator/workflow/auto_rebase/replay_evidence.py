# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read whether the interrupted replay belongs to this checkout and publication.

These predicates have no effects. What an attempt records of its replay and when,
why the lease alone does not identify that replay, and what vouches for one the
attempt never recorded are in `docs/state-machine.md#pinned-state` ("Pinned
state", "Late generation state").
"""
from __future__ import annotations

from orchestrator.git.base_sync import attempts
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.workflow.auto_rebase import transfer_values as _transfer_values
from orchestrator.workflow.state import WorkflowLabel

# The two handoffs that may vouch for an unpublished checkout in the window with no
# head recorded.
_VOUCHED_IN_FLIGHT = frozenset((
    _transfer_values._Handoff.UNRECORDED, _transfer_values._Handoff.OUTSTANDING,
))


def _made_for_another_publication(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Whether the attempt was made for a publication this tick is not on.

    A permit refuses the same disagreement where one is asked, but an ordinary
    interrupted rebase has no permit to refuse it.

    Silent where the record's terms do not read: an anchor carrying none is parked
    at entry, and a record in pieces vouches for no checkout on either road
    (`_unclaimed_checkout`, `landed_recovery._vouched_landing`).

    Asked of the terms alone rather than through `answers_for`, which requires
    the replay beside them. The terms go down before git runs and the head
    only once it returns, so a comment carrying the first and not the second
    is an attempt still in flight -- one this route has a road for -- and it
    can say which publication it was made for just as exactly as a finished
    record can.

    The stage is compared against the label this tick read, since what the record
    names is the stage the rewrite was entered from.

    One stage disagreement is forgiven: a `validating` label beside an
    announcement mark naming the head in hand. A finish lost between its
    relabel and the write that clears the attempt leaves that pair, and with
    the remote since rolled back it is the
    announced publication the next question refuses. Read as foreign instead,
    it parks without resetting over a branch the pull request no longer has.
    The pair does not prove the relabel was a finish's: when one announces and
    when it relabels is `workflow/engine/rewrite_finish.py`'s to say.

    The forgiveness is no wider than that pair. An issue somebody
    moved to `fixing` or `documenting` while the process was down is a
    publication this attempt was not made for, whatever mark stands beside it.
    Only the pull request the record names, because no step of this route
    repoints one. And a mark naming any other head forgives nothing.
    """
    recorded = context.pending_rewrite
    if not recorded.is_declared:
        return False
    if recorded.pr_number != context.pr_number:
        return True
    stage = _recovered_stage(context.label)
    if recorded.stage == stage:
        return False
    return not _relabelled_by_its_own_finish(context, completed, stage)


def _relabelled_by_its_own_finish(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    stage: WorkflowLabel | None,
) -> bool:
    """Whether `stage` is `validating` and the announcement mark names the commit the checkout is standing on."""
    if stage != WorkflowLabel.VALIDATING:
        return False
    return attempts._already_announced(context.state, completed.head)


def _recovered_stage(label: str) -> WorkflowLabel | None:
    """The label this tick read, as the vocabulary a record is written in, or None for one outside it."""
    try:
        return WorkflowLabel(label)
    except ValueError:
        return None


def _is_an_attempt_in_flight(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
    carried: _transfer_values._Handoff,
) -> bool:
    """Whether a handoff may vouch for a checkout whose attempt recorded its terms and no head.

    True only while the remote stands exactly on the anchor and the terms read back
    whole, since the permit's publication checks are asked against them.
    """
    if carried not in _VOUCHED_IN_FLIGHT:
        return False
    if completed.remote_head != context.pending_pre_rebase_sha:
        return False
    recorded = context.pending_rewrite
    return recorded.is_declared and not recorded.sha


def _unclaimed_checkout(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Whether a record of a replay was written and does not vouch for this checkout.

    True of a record damaged in its terms or its head, and of a whole one naming
    another commit. False of a whole one naming this commit, and where no replay
    was recorded.
    """
    recorded = context.pending_rewrite
    return recorded.left_a_replay and not recorded.names(completed.head)


def _is_this_attempts_rewrite(
    context: _AutoRebaseRecoveryContext,
    completed: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Whether the checkout is the replay this attempt made, over its anchor.

    The remote has to stand exactly on the anchor, and the checkout on the head the
    attempt recorded as its own replay.
    """
    if completed.remote_head != context.pending_pre_rebase_sha:
        return False
    return context.pending_rewrite.names(completed.head)
