# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a relabeled issue is carrying that no conversation stage vouched for.

The branch is checked even when the worktree is gone, because a safe teardown
(or an operator) can remove the directory while the
local branch survives carrying those commits -- `_ensure_worktree` would
restore it and the recovered-worktree shortcut would take them for a dev run's.

The checkout is read for its own HEAD as well, and an unreadable one counts
against it. A tree detached or on another branch never reaches that read:
`_read_only_relabel_hazard` has it refused first.

Whether a tip either read finds is one anybody here vouched for is
`relabel_evidence`'s question. What is assembled here is the finding: the
unfinished publication, the checkout, and at most one branch, reported together,
because an operator fixing what the refusal names wants all of it the first time.

The screen is described in `docs/state-machine.md#_handle_discussion-label-discussion`.
"""
from __future__ import annotations

from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import (
    creation as _worktree_creation,
    naming as _naming,
    paths as _worktree_paths,
    recovery as _worktree_recovery,
)
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.stages.discussion.state import (
    _PUBLISHING_SHA,
    _ROUND_BRANCH,
    _ROUND_SHA,
)
from orchestrator.workflow.stages.implementing import (
    relabel_evidence as _evidence,
)
from orchestrator.workflow.stages.implementing.plan_reading import _ReviewedPlan


@dataclass(frozen=True)
class _ReadOnlyRelabelHazard:
    branch: str
    trigger: str


def _uncertified_commits(
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    reviewed: _ReviewedPlan,
) -> str | None:
    """The branch sitting where nothing the conversation stage recorded vouches for it, or None.

    Ahead-of-base is the question wherever the discussion stage recorded no
    anchor. Where one exists, the branch it names is the one returned if
    `relabel_evidence` does not vouch for its tip, over any other found ahead of base.

    A recorded ref no tip was read for, missing or not, is not a mismatch.
    Commits on the issue's own current-layout branch still convict where the
    anchor names some other ref.
    """
    unpushed = _worktree_recovery._branch_has_unpushed_commits(spec, issue.number)
    round_branch = state.get(_ROUND_BRANCH)
    round_sha = state.get(_ROUND_SHA)
    if not round_sha or not round_branch:
        return unpushed
    anchored = str(round_branch)
    tip = _worktree_recovery._branch_tip_sha(spec, anchored)
    if tip and _evidence._tip_is_uncertified(
        state, reviewed, tip, unpushed == anchored,
    ):
        return anchored
    if unpushed is None or unpushed == anchored:
        return None
    return unpushed


def _read_only_relabel_hazard(
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    reviewed: _ReviewedPlan,
) -> _ReadOnlyRelabelHazard | None:
    """What the relabel is carrying, or None; `BranchRefused` ahead of either.

    The branch is resolved first because the relabel hands the issue to live
    work: a record naming no branch that work may use is refused before a
    park is taken or cleared over it. The tree standing
    at the issue's path is held to the same branch next, reading only
    (`creation._retained_checkout`): the readings below compare tips, and a
    tree switched onto the flat branch at the very commit the round vouched
    for passes every one of them.
    """
    branch = _naming._resolve_branch_name(state, spec, issue.number)
    _worktree_creation._retained_checkout(spec, issue.number)
    unpushed = _uncertified_commits(spec, issue, state, reviewed)
    triggers = _unfinished_publication_triggers(state) + _checkout_triggers(
        spec, issue.number, state, reviewed,
    )
    if unpushed:
        triggers += (
            f"unreviewed commits on the per-issue branch `{unpushed}`",
        )
    if not triggers:
        return None
    return _ReadOnlyRelabelHazard(
        branch=unpushed or branch, trigger=" AND ".join(triggers),
    )


def _unfinished_publication_triggers(state: PinnedState) -> tuple[str, ...]:
    """The publication the discussion stage began and never finished, if there is one.

    Refused on the record alone, because the record is the only thing that
    survives every way this can look locally.
    """
    in_flight = state.get(_PUBLISHING_SHA)
    if not in_flight:
        return ()
    handover = (
        f"`{in_flight}` mid-publication -- possibly already pushed, with a "
        "pull request open against it"
    )
    return (handover,)


def _checkout_triggers(
    spec: _config_models.RepoSpec,
    issue_number: int,
    state: PinnedState,
    reviewed: _ReviewedPlan,
) -> tuple[str, ...]:
    """What the retained checkout itself is carrying, if anything.

    An unreadable HEAD is a finding of the same kind, and so is a tree `git
    status` could not report on: naming no paths does not make it clean.
    """
    worktree = _worktree_paths._worktree_path(spec, issue_number)
    if not worktree.exists():
        return ()
    triggers: list[str] = []
    head = _verification_probes._head_sha(worktree)
    if not head:
        triggers.append("a per-issue worktree whose HEAD could not be read")
    elif not _evidence._checkout_certified(
        spec, worktree, head, state, reviewed,
    ):
        triggers.append(f"a per-issue worktree sitting on `{head}`")
    tree_status = _worktree_status._worktree_status(worktree)
    if not tree_status.readable:
        triggers.append(
            "a per-issue worktree whose state could not be read "
            "(`git status` failed)",
        )
    elif tree_status.paths:
        triggers.append("dirty edits in the per-issue worktree")
    return tuple(triggers)
