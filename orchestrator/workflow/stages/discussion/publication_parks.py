# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The endings a round's commit earns, published or not.

`_park_unpublishable_plan` and `_park_recovered_commit` are distinct and share
one reason code: one is a round reporting on itself and the other is a commit
found by a tick that opened no round at all, so the operator is told which, and
told why nothing ran this time. When each ending is taken is in
`docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

from orchestrator import config
from orchestrator.workflow.stages.discussion import (
    models as _models,
    park_messages as _park_messages,
    parks as _parks,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

# What a refusal calls a tip whose read failed, so the message still says
# which of the two SHAs it could not name.
_UNREADABLE_TIP = "an unreadable tip"


def _park_unpublishable_plan(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact,
) -> None:
    _parks._park_discussion(
        run,
        _park_messages._unpublishable_plan_message(
            run, artifact, "the discussion round committed in the worktree",
        ),
        reason=_state._DISCUSSION_PLAN_INVALID,
    )


def _park_recovered_commit(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact,
) -> None:
    """Park on a commit a round left without ever reaching a disposition."""
    _parks._park_discussion(
        run,
        _park_messages._unpublishable_plan_message(
            run,
            artifact,
            "a discussion round that did not finish (paused mid-run, or "
            "interrupted) left a commit in the per-issue worktree and no "
            "further round was opened",
        ),
        reason=_state._DISCUSSION_PLAN_INVALID,
    )


def _park_published_plan(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact,
    pr_number: int,
) -> None:
    """Hand back an issue whose agreed design is now on a PR to review.

    The comment says no further round opens, because an issue that keeps its
    `discussion` label is otherwise indistinguishable from one waiting on an
    answer.
    """
    _parks._park_discussion(
        run,
        f"{config.HITL_MENTIONS} the design confirmed on this thread is "
        f"written up in `{artifact.plan_path}` and opened as PR "
        f"#{pr_number}. That branch changes nothing else -- it was checked "
        "against the base branch before anything was pushed. Review the plan "
        f"there, and relabel this issue to `{WorkflowLabel.IMPLEMENTING}` "
        "when it should be built; no further discussion round is opened "
        "while the plan PR stands.",
        reason=_state._DISCUSSION_PLAN_PUBLISHED,
    )


def _park_unattributed_plan(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact,
) -> None:
    """Report a committed plan with no conversation to publish it under."""
    _parks._park_discussion(
        run,
        f"{config.HITL_MENTIONS} the agreed plan is committed in "
        f"`{artifact.plan_path}`, but no session id was recorded for the "
        "round that wrote it -- the backend handed none back, or the round "
        "was cut short before it could. A published plan has to name the "
        "conversation it came out of, so nothing was pushed and the commit is "
        f"untouched. {_park_messages._reset_target(run)} The next reply then "
        "re-runs the discussion, which writes the plan again under a session "
        "that can be followed back; relabeling to "
        f"`{WorkflowLabel.IMPLEMENTING}` builds from the file as it stands "
        "instead.",
        reason=_state._DISCUSSION_PLAN_UNATTRIBUTED,
    )


def _park_stale_publication(
    run: _models._DiscussionRun,
    artifact: _models._PlanArtifact,
    in_flight: str,
    published: bool,
) -> None:
    """Report a publication the checkout cannot finish as it stands.

    Only where `published` is False is a local reset offered to drop the plan.
    What it says of the remote is `recovery._publication_on_the_branch`'s.
    """
    branch_tip = artifact.head_sha or _UNREADABLE_TIP
    _parks._park_discussion(
        run,
        f"{config.HITL_MENTIONS} a publication of `{artifact.plan_path}` was "
        f"in flight on `{in_flight}`, but the branch is at "
        f"`{branch_tip}` now. "
        f"{_park_messages._stale_publication_standing(published)} Restore "
        f"`{in_flight}` on `{artifact.branch}` and it is published on the "
        f"next tick; {_park_messages._stale_publication_remedy(run, published)}"
        f"\n\n{_park_messages._artifact_reading(artifact)}",
        reason=_state._DISCUSSION_STALE_PUBLISH,
    )


def _park_diverged_plan_branch(
    run: _models._DiscussionRun,
    artifact: _models._PlanArtifact,
    remote_tip: str | None,
) -> None:
    """Report a remote branch this publication is not allowed to overwrite.

    `remote_tip` is None for a remote that could not be read at all, which is not
    the same as a remote that moved and must not be reported as one.

    Written every time rather than once: each tick that reaches here has taken a
    fresh reading of the remote, and the answer an operator needs is the current
    one. That is why it takes the failed push's reason, which waits for a reply:
    under any other, `recovery._finish_interrupted_publication` would bring every
    tick back here to say it again.
    """
    if remote_tip is None:
        found = (
            "the remote could not be asked what "
            f"`{artifact.branch}` is at (see the orchestrator logs)"
        )
    else:
        found = (
            f"`{artifact.branch}` is at `{remote_tip}` on the remote, and the "
            "commit this plan is on does not descend from it -- somebody has "
            "written on that branch, or the branch was reset out from under "
            "what it carried"
        )
    _parks._park_discussion(
        run,
        f"{config.HITL_MENTIONS} the agreed plan is committed in "
        f"`{artifact.plan_path}`, but {found}. Nothing was pushed and nothing "
        f"was overwritten: `{artifact.head_sha}` does not contain what is "
        "there, so publishing it would have discarded it. Reconcile the "
        "branch with the remote and reply here to retry the publication, or, "
        "to drop the plan and keep discussing: "
        f"{_park_messages._reset_target(run)}",
        reason=_state._DISCUSSION_PUSH_FAILED,
    )


def _park_failed_plan_push(
    run: _models._DiscussionRun, artifact: _models._PlanArtifact,
) -> None:
    """Report a valid plan whose push failed, and what to do with it.

    The remedies are ordered so the destructive one is last.
    """
    _parks._park_discussion(
        run,
        f"{config.HITL_MENTIONS} the agreed plan is committed in "
        f"`{artifact.plan_path}`, but pushing `{artifact.branch}` failed; see "
        "the orchestrator logs. Nothing was published and the commit is still "
        "in the per-issue worktree. Fix the push and reply here to retry it, "
        "or, to drop the plan and keep discussing: "
        f"{_park_messages._reset_target(run)}",
        reason=_state._DISCUSSION_PUSH_FAILED,
    )
