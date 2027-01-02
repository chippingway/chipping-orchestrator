# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Decide whether a relabelled or unmoved replay attempt can be cleared.

An untouched anchor can be dropped, in a write of its own that has to land
before anything goes on behind it (`snapshot._clear_unchanged_recovery`); a
recorded replay, announcement, or unspent transfer requires reconciliation
without silently losing its record. The recovery that asks is in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

from orchestrator.git.base_sync import attempts, transfer_values as _transfer_values, transfers
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.verification import probes as verification_probes
from orchestrator.workflow.auto_rebase import (
    replay_checkout_parks as _replay_checkout_parks,
    replay_publication_parks as _replay_publication_parks,
    snapshot,
)

# The two handoffs a clear would strand: a transfer this build reads as owed a
# push, and a claim it cannot vouch for, which is what an unspent grant for the
# replay reads as over the anchor. A settled record is passed over there
# (`git/base_sync/transfers._standing_permission`).
_UNSPENT_TRANSFERS = frozenset((
    _transfer_values._Handoff.OUTSTANDING, _transfer_values._Handoff.UNVOUCHED,
))


def _answers_an_ineligible_label(
    context: _AutoRebaseRecoveryContext,
) -> bool:
    """Answer an anchor found under a label the base refresh does not drive.

    The attempt is classified with nothing fetched and no remote compared, since the
    refresh publishes nothing under this label. So the road is a clear or a park, and
    what decides between them is whether the attempt left anything a clear
    would strand (`replay_publication_parks._park_stranded_recovery`).

    An anchor carrying none of its terms parks, since the clear would discard a
    record nothing can account for. So does a checkout that has MOVED off the
    anchor under the terms alone: that is what the window between `git rebase`
    returning and the write that names what it produced leaves, and the terms on
    their own cannot tell it from an attempt that never started.

    The head is read locally, which costs no fetch and no request. A reading
    that could not be taken is no evidence the branch is where the attempt
    left it, so it parks with everything else this route cannot prove.
    """
    if context.pending_rewrite.left_a_replay or context.pending_rewrite.carries_no_terms:
        return _replay_publication_parks._park_stranded_recovery(context)
    if attempts._carries_an_announcement(context.state):
        return _replay_publication_parks._park_stranded_recovery(context)
    if transfers._left_mid_transfer(context.state):
        return _replay_publication_parks._park_stranded_recovery(context)
    if verification_probes._head_sha(
        context.worktree,
    ) != context.pending_pre_rebase_sha:
        return _replay_publication_parks._park_stranded_recovery(context)
    return snapshot._clear_ineligible_recovery(context)


def _finish_an_unmoved_head(
    context: _AutoRebaseRecoveryContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Answer a checkout standing exactly where the attempt anchored it.

    An attempt that got no further is cleared, and False lets the tick's rebase go
    on once that clear has landed. One that left anything else behind is finished
    as a rebase something UNDID: the clear drops the attempt alone, and would leave
    the transfer state standing with no anchor to bring a recovery back to it.
    """
    if _unstarted_attempt(context, recovery_snapshot):
        return snapshot._clear_unchanged_recovery(context)
    return _replay_checkout_parks._park_undone_recovery(context, recovery_snapshot)


def _unstarted_attempt(
    context: _AutoRebaseRecoveryContext,
    recovery_snapshot: _AutoRebaseRecoverySnapshot,
) -> bool:
    """Whether this attempt reads as one that got no further than its anchor's own write.

    Three things say it got further: a record of the replay it produced, whole or in
    pieces; a mark that a finish announced ANYTHING, whichever head it names
    (`git/base_sync/attempts._carries_an_announcement`); and a transfer still
    outstanding, or a claim nobody can vouch for (`git/base_sync/transfers._carried_by`).

    The TREE is not asked about: a checkout `_worktree_dirty_files` names any path in is one
    the dirty-path gate ahead of the rebase refuses
    (`eligibility._normal_auto_rebase_can_start`).

    Costs no git and no request.
    """
    if context.pending_rewrite.left_a_replay:
        return False
    if attempts._carries_an_announcement(context.state):
        return False
    carried = transfers._carried_by(context, recovery_snapshot.head)
    return carried not in _UNSPENT_TRANSFERS
