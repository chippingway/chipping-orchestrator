# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a read-only relabel has grounds to vouch for a tip sitting on.

"Ahead of base" is the question where no record names a tip, as on a
question-stage park, whose own contract already refuses to finish a round on a
branch carrying anything. The discussion stage tolerates the commits an issue
arrives with, so what is asked there instead is whether the tip is one some
record names.

A MERGED plan takes the ahead-of-base question back. Why, and the rest of the
screen, is in `docs/state-machine.md#_handle_discussion-label-discussion`.
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.stages.discussion.state import _ROUND_SHA
from orchestrator.workflow.stages.implementing.plan_reading import _ReviewedPlan


def _certified_tips(state: PinnedState, reviewed_sha: str) -> frozenset:
    """Every commit this guard has grounds to vouch for a checkout sitting on.

    The round anchor, which is the tip the last round opened on or the plan a
    publication pushed since, and the head the recorded plan PR is on, because
    that is the design as its reviewers left it. A publication in flight
    certifies nothing: its commit is the discussion stage's.
    """
    anchor = str(state.get(_ROUND_SHA) or "")
    return frozenset(tip for tip in (anchor, reviewed_sha) if tip)


def _tip_is_uncertified(
    state: PinnedState,
    reviewed: _ReviewedPlan,
    tip: str,
    ahead_of_base: bool,
) -> bool:
    """Whether a recorded branch's tip is one nothing here can vouch for.

    A recorded tip is matched exactly. Once the plan has merged, a branch not
    read as ahead of base is certified too, a count that did not return included.
    """
    if tip in _certified_tips(state, reviewed.head):
        return False
    return ahead_of_base or not reviewed.merged


def _checkout_certified(
    spec: _config_models.RepoSpec,
    worktree: Path,
    head: str,
    state: PinnedState,
    reviewed: _ReviewedPlan,
) -> bool:
    """Whether this checkout is sitting somewhere the guard can vouch for.

    With no tip recorded, or on another tip under a merged plan, ahead of base
    is the question, asked of the CHECKOUT: `_has_new_commits` reads its `HEAD`
    against `<remote>/<base>`, and a count that did not return certifies it.
    """
    certified = _certified_tips(state, reviewed.head)
    if head in certified:
        return True
    if certified and not reviewed.merged:
        return False
    return not _worktree_creation._has_new_commits(spec, worktree)
