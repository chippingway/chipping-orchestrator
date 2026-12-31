# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""How a relabel this stage will not honour is refused, and what it tells an operator.

The refusal re-parks the issue as `<stage>_unsafe_relabel` and is idempotent:
once that reason is standing, repeated ticks say nothing further. Pinned state
is written on every one of those ticks even so.

The remediation offered is in `docs/state-machine.md#_handle_discussion-label-discussion`.
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import guards as _guards
from orchestrator.workflow.stages.discussion.state import (
    _PUBLISHING_SHA,
    _ROUND_BRANCH,
    _ROUND_SHA,
)
from orchestrator.workflow.stages.implementing.relabel_hazard import (
    _ReadOnlyRelabelHazard,
)
from orchestrator.workflow.state import WorkflowLabel

_UNSAFE_RELABEL_SUFFIX = "_unsafe_relabel"


def _refuse_read_only_relabel(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    stage: str,
    hazard: _ReadOnlyRelabelHazard,
) -> bool:
    """Park the relabel this stage refuses to ship, and hold the tick: always True."""
    unsafe_reason = f"{stage}{_UNSAFE_RELABEL_SUFFIX}"
    if state.get(_pinned_keys.PARK_REASON) != unsafe_reason:
        _park_unsafe_read_only_relabel(gh, issue, state, stage, hazard)
    gh.write_pinned_state(issue, state)
    return True


def _park_unsafe_read_only_relabel(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    stage: str,
    hazard: _ReadOnlyRelabelHazard,
) -> None:
    unsafe_reason = f"{stage}{_UNSAFE_RELABEL_SUFFIX}"
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} relabeled to `{WorkflowLabel.IMPLEMENTING}`, "
        f"but {_unsafe_relabel_finding(state, stage)} left "
        f"{hazard.trigger}. Nothing the {stage} stage leaves in the worktree "
        "is shipped as a dev implementation -- a discussion publishes the one "
        "plan it confirmed, itself and through its own check, and this is not "
        f"that -- so the orchestrator refuses to push it. "
        f"{_relabel_remediation(state, hazard)}",
        reason=unsafe_reason,
        keep_reason=True,
        bounded=True,
    )


def _unsafe_relabel_finding(state: PinnedState, stage: str) -> str:
    """What this issue was carrying when the relabel arrived.

    The unfinished publication is named first, because the reason standing
    beside one can be `discussion_publishing` -- a state, not a park anybody was
    ever shown a comment for. An issue with neither is one whose round never
    reached a disposition at all.
    """
    if state.get(_PUBLISHING_SHA):
        return f"a {stage}-stage publication that never finished"
    park_reason = state.get(_pinned_keys.PARK_REASON)
    if isinstance(park_reason, str) and park_reason:
        return f"the prior {stage}-stage park (`{park_reason}`)"
    return f"a {stage}-stage round that never reported"


def _relabel_remediation(
    state: PinnedState, hazard: _ReadOnlyRelabelHazard,
) -> str:
    """Say how to clear the hazard without destroying work worth keeping.

    A publication in flight is told the label that finishes it ahead of the reset.
    """
    if state.get(_PUBLISHING_SHA):
        return (
            f"Relabel back to `{WorkflowLabel.DISCUSSION}` and that stage "
            "finishes the publication it began -- the commit may already be "
            "pushed with a pull request open against it. To drop the plan "
            f"instead: {_reset_instruction(state, hazard)}"
        )
    return _reset_instruction(state, hazard)


def _reset_instruction(
    state: PinnedState, hazard: _ReadOnlyRelabelHazard,
) -> str:
    """The reset that clears the branch, aimed at the tip worth keeping.

    A round anchor recorded for this same branch is that tip: resetting to base or
    deleting the branch would discard any PR commits the discussion was held on.
    """
    round_sha = state.get(_ROUND_SHA)
    if round_sha and str(state.get(_ROUND_BRANCH)) == hazard.branch:
        return (
            f"Reset the worktree to `{round_sha}` -- the tip the last "
            "conversation round opened on, so any commits the branch already "
            "carried survive -- before re-relabeling: `git -C <worktree> "
            f"reset --hard {round_sha} && git -C <worktree> clean -fd`."
        )
    return (
        "Reset the worktree (e.g. `git -C <worktree> reset --hard "
        "origin/<base> && git -C <worktree> clean -fd`), or delete the "
        f"local branch (`git branch -D {hazard.branch}` in `target_root`), "
        "before re-relabeling so the dev agent starts from a clean base."
    )
