# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a park quotes back: the readings it was decided on, and the way out.

Nothing here writes. Shared wording is kept in one place because two parks
describing one checkout in two ways would leave an operator reconciling them.
"""
from __future__ import annotations

from orchestrator import config
from orchestrator.workflow.engine import messages as _messages
from orchestrator.workflow.stages.discussion import models as _models, state as _state

_PATHS_SHOWN = 10


def _paths_markdown(paths: tuple[str, ...]) -> str:
    """Render a bounded path list, naming how many it did not show."""
    return _messages._capped_paths(
        paths, cap=_PATHS_SHOWN, joiner="\n", closing="- ... ({} more)", bullet="- ",
    )


def _reset_target(run: _models._DiscussionRun) -> str:
    """Name the SHA to reset the checkout to, where a round anchored one, not just "reset".

    The branch an issue arrives on can already be ahead of base -- a PR-backed
    issue relabeled here carries its dev's commits -- so "reset the worktree"
    read as "reset to base" would drop them.
    """
    anchor = run.state.get(_state._ROUND_SHA)
    if not anchor:
        return "Reset the worktree before resuming."
    return (
        f"Reset the worktree to `{anchor}` -- the tip this round opened on, so "
        "anything the branch already carried survives -- before resuming: "
        f"`git -C <worktree> reset --hard {anchor} && "
        "git -C <worktree> clean -fd`."
    )


def _committed_reading(artifact: _models._PlanArtifact) -> str:
    """Say what the commits changed and, beside those paths, whether HEAD lacks the plan.

    A round with no recorded base is reported as having no reading at all
    rather than as an empty diff: an operator told "changes nothing" about a
    comparison that never happened would reset a branch on the strength of it.
    """
    if not artifact.base_sha:
        return (
            "The commit this round was measured from was never recorded, so "
            "what this branch changes against the base branch could not be "
            "established."
        )
    if not artifact.changed_paths:
        return (
            "The commits on this branch change nothing against the base "
            "branch."
        )
    listing = (
        "Committed against the base branch:\n"
        f"{_paths_markdown(artifact.changed_paths)}"
    )
    if artifact.plan_in_head:
        return listing
    # A deletion changes exactly the path an addition would, so the diff on
    # its own reads as the artifact being asked for. Saying which happened is
    # the difference between "your plan needs trimming" and "there is no plan".
    return f"{listing}\n\n`{artifact.plan_path}` is not in the branch's HEAD."


def _artifact_reading(artifact: _models._PlanArtifact) -> str:
    """Quote what the branch actually carries, in the halves it is judged by.

    A half with something to report is named even when the other is why the
    publication was refused: an operator deciding what to reset needs to see the
    committed diff and the loose edits together. A commit made off the branch is
    reported because every other reading can come back exactly as it would for a
    plan written the way it was asked for.
    """
    committed = _committed_reading(artifact)
    if not artifact.head_attached:
        committed = (
            f"{committed}\n\nHEAD is not `{artifact.branch}`: the commit was "
            "made on a detached HEAD or on another ref, so that branch is not "
            "on it -- and nothing here moves a ref an agent left behind."
        )
    if not artifact.tree_readable:
        return (
            f"{committed}\n\nThe worktree's state could not be read "
            "(`git status` failed), so nothing was assumed about it."
        )
    if not artifact.dirty_files:
        return committed
    return (
        f"{committed}\n\nUncommitted in the worktree "
        f"({len(artifact.dirty_files)}):\n"
        f"{_paths_markdown(artifact.dirty_files)}"
    )


def _unpublishable_plan_message(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact, found: str,
) -> str:
    """The refusal of an unpublishable artifact, framed by where its commit came from."""
    return (
        f"{config.HITL_MENTIONS} {found}, but the only thing this stage "
        f"publishes is `{artifact.plan_path}` committed on its own, with a "
        "clean worktree, once you have confirmed the design on this thread. "
        "Nothing was pushed and no pull request was opened."
        f"\n\n{_artifact_reading(artifact)}\n\n{_reset_target(run)}"
    )


def _stale_publication_standing(published: bool) -> str:
    """Say whether the plan counts as published, which the tree cannot."""
    if published:
        return (
            "The commit is on the remote branch, so the plan is published "
            "whatever this checkout is on -- nothing here recorded it, and no "
            "round is opening over the top of it."
        )
    return (
        "Nothing was pushed: whatever moved it is not the commit this stage "
        "checked, and it is not published on that commit's behalf."
    )


def _stale_publication_remedy(
    run: _models._DiscussionRun, published: bool,
) -> str:
    """The way to drop the plan instead, which a published commit does not have locally."""
    if published:
        return (
            "to drop the plan instead, close its pull request and delete the "
            "remote branch -- a reset here cannot, and this stage keeps the "
            "record until the commit is gone from the remote."
        )
    return f"to drop it and keep discussing: {_reset_target(run)}"
