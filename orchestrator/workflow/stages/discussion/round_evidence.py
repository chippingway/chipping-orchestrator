# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the checkout was holding before a round could open over it.

Nothing here restores or removes anything, so a tree that preparing the round
would force-remove is read while it still stands. Why the tree is asked before
the anchor is in `docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import (
    paths as _worktree_paths,
    recovery as _worktree_recovery,
)
from orchestrator.workflow.stages.discussion import models as _models, state as _state

# A checkout read and holding nothing, which is also the answer for a directory
# that is not there at all: nothing to preserve, and no probe that could fail.
_CLEAN_TREE = _worktree_status._WorktreeStatus(readable=True)

# What a checkout that could not answer for itself reports, whichever of
# the two readings established nothing, its status or its `HEAD`.
_UNREADABLE_TREE = _worktree_status._WorktreeStatus(readable=False)


def _stranded_worktree_state(
    run: _models._DiscussionRun,
) -> _worktree_status._WorktreeStatus:
    """What the checkout was holding before this round could open, if anything."""
    worktree = _worktree_paths._worktree_path(run.spec, run.issue.number)
    if not worktree.exists():
        return _CLEAN_TREE
    return _worktree_status._worktree_status(worktree)


def _round_anchor_moved(run: _models._DiscussionRun) -> bool | None:
    """True when the checkout no longer sits at the recorded round anchor.

    False also where no round recorded an anchor, and None where `HEAD` could not
    be read. A missing checkout is answered for by the branch that round recorded.
    """
    anchor = run.state.get(_state._ROUND_SHA)
    if not anchor:
        return False
    worktree = _worktree_paths._worktree_path(run.spec, run.issue.number)
    if not worktree.exists():
        return _recorded_branch_moved(run, str(anchor))
    head = _verification_probes._head_sha(worktree)
    if not head:
        return None
    return head != str(anchor)


def _recorded_branch_moved(run: _models._DiscussionRun, anchor: str) -> bool:
    """True when the branch the round opened on no longer sits at `anchor`.

    With no branch recorded beside the anchor there is none to call the round's,
    and one whose tip does not resolve leaves nothing to attribute, so both
    answer False.
    """
    branch = run.state.get(_state._ROUND_BRANCH)
    if not branch:
        return False
    branch_tip = _worktree_recovery._branch_tip_sha(run.spec, str(branch))
    return bool(branch_tip) and branch_tip != anchor
