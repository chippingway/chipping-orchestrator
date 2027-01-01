# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the checkout holds, and whose the commit on it is.

A commit found while a round of this stage was in flight is judged for publication
in that round's name; one found with none in flight is at most reported. Why the
open-round record decides it is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.workflow.stages.discussion import (
    checkout_parks as _checkout_parks,
    models as _models,
    publication as _publication,
    publication_parks as _publication_parks,
    round_evidence as _round_evidence,
    state as _state,
)


def _checkout_reading(run: _models._DiscussionRun) -> _models._CheckoutReading:
    """What the checkout is, and whether its tip is off the last round's anchor.

    The anchor is only asked of a readable tree, and an unanswerable reading is
    reported as an unreadable checkout. What it finds can be published or parked
    over, so the branch and a tree at the issue's path are admitted first
    (`naming.BranchRefused`).
    """
    _naming._resolve_branch_name(run.state, run.spec, run.issue.number)
    _worktree_creation._retained_checkout(run.spec, run.issue.number)
    state = _round_evidence._stranded_worktree_state(run)
    moved = (
        _round_evidence._round_anchor_moved(run) if state.readable else None
    )
    if moved is None:
        return _models._CheckoutReading(state=_round_evidence._UNREADABLE_TREE)
    return _models._CheckoutReading(state=state, moved=moved)


def _settle_commit_under_park(
    run: _models._DiscussionRun, *, already_asked: bool,
) -> None:
    """Settle a commit this stage owns, or report the one it merely found.

    The one merely found goes unreported where `already_asked` says the standing
    park asked for a repair.
    """
    if _state._round_in_flight(run.state):
        _settle_recovered_commit(run)
        return
    if not already_asked:
        _checkout_parks._park_blocked_resume(
            run, _round_evidence._CLEAN_TREE,
        )


def _settle_moved_checkout(run: _models._DiscussionRun) -> None:
    """Settle a checkout that has moved off the anchor, by whether a round was in flight."""
    if _state._round_in_flight(run.state):
        _settle_recovered_commit(run)
        return
    _checkout_parks._park_foreign_commit(run)


def _settle_recovered_commit(run: _models._DiscussionRun) -> None:
    """Publish or refuse the commit a round left with no disposition of its own."""
    unpublishable = _publication._publish_plan_if_committed(run)
    if unpublishable is not None:
        _publication_parks._park_recovered_commit(run, unpublishable)
