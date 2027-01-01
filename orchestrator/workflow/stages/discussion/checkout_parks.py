# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The endings that report on the per-issue checkout rather than on a plan.

`_park_dirty_discussion` and `_park_stranded_worktree` are distinct on purpose:
one is this tick's agent leaving work loose, the other a checkout no agent of
this tick touched, which the operator is asked to inspect first. When each is
taken is in `docs/state-machine.md#_handle_discussion-label-discussion`
("`_handle_discussion`").
"""
from __future__ import annotations

from orchestrator import config
from orchestrator.git.verification import status as _worktree_status
from orchestrator.workflow.stages.discussion import (
    models as _models,
    park_messages as _park_messages,
    parks as _parks,
    state as _state,
)


def _park_dirty_discussion(
    run: _models._DiscussionRun, dirty_files: tuple[str, ...],
) -> None:
    _parks._park_discussion(
        run,
        f"{config.HITL_MENTIONS} discussion agent left "
        f"{len(dirty_files)} uncommitted change(s), but the only thing this "
        "stage publishes is the agreed plan, committed on its own. Reset the "
        "worktree before resuming."
        f"\n\n{_park_messages._paths_markdown(dirty_files)}",
        reason=_state._DISCUSSION_DIRTY,
    )


def _park_stranded_worktree(
    run: _models._DiscussionRun, stranded: _worktree_status._WorktreeStatus,
) -> None:
    """Park on a checkout no round may open over, instead of recreating it."""
    if not stranded.readable:
        _parks._park_discussion(
            run,
            f"{config.HITL_MENTIONS} the per-issue worktree could not be read "
            "(`git status` or `HEAD` failed), so nothing here can show it is "
            "empty or say where it is -- and opening a discussion round would "
            "recreate the checkout over whatever is in it. No agent was "
            "spawned and the tree was left exactly as it is. Inspect it (a "
            "corrupt index or a half-removed directory reads this way) and "
            "repair or remove it before this issue is picked up again.",
            reason=_state._DISCUSSION_UNREADABLE,
        )
        return
    _parks._park_discussion(
        run,
        f"{config.HITL_MENTIONS} the per-issue worktree already holds "
        f"{len(stranded.paths)} uncommitted change(s) from an earlier run that "
        "did not finish. Opening a discussion round would recreate the "
        "checkout and destroy them, so no agent was spawned. Inspect the "
        "worktree and reset it before this issue is picked up again."
        f"\n\n{_park_messages._paths_markdown(stranded.paths)}",
        reason=_state._DISCUSSION_STRANDED,
    )


def _park_unreadable_round(run: _models._DiscussionRun) -> None:
    """Report a finished round whose checkout will not say what it did."""
    _parks._park_discussion(
        run,
        f"{config.HITL_MENTIONS} the discussion round finished, but `HEAD` "
        "could not be read in the per-issue worktree afterwards -- so nothing "
        "here can say whether it committed, and nothing was published or "
        "recorded on the strength of a reading that did not happen. The "
        "worktree was left exactly as the round left it. Inspect it (a corrupt "
        "index or a half-removed directory reads this way) and repair or "
        "remove it before this issue is picked up again.",
        reason=_state._DISCUSSION_UNREADABLE,
    )


def _park_foreign_commit(run: _models._DiscussionRun) -> None:
    """Report a checkout that moved off the round's anchor with no round in flight.

    The artifact is not read for it: there is no publication to refuse, only a
    checkout nobody may open a round on.
    """
    _parks._park_discussion(
        run,
        f"{config.HITL_MENTIONS} the per-issue worktree carries commits made "
        "since the last discussion round opened, and no round of this stage "
        "was running when they appeared -- so they are not a design agreed on "
        "this thread, and nothing was published. No agent was spawned and "
        f"nothing was overwritten. {_park_messages._reset_target(run)}",
        reason=_state._DISCUSSION_COMMITS,
    )


def _park_blocked_resume(
    run: _models._DiscussionRun, stranded: _worktree_status._WorktreeStatus,
) -> None:
    """Report a reply that cannot be answered until the checkout is restored.

    A clean `stranded` says what blocks the round is a moved tip rather than
    anything in the tree. The reply is left unconsumed either way.
    """
    if not stranded.readable:
        _parks._park_discussion(
            run,
            f"{config.HITL_MENTIONS} your reply is noted, but the per-issue "
            "worktree could not be read (`git status` or `HEAD` failed), so "
            "nothing here can show it is still the checkout this discussion "
            "was left on. No round was opened on it and nothing was "
            "overwritten. Inspect it (a corrupt index or a half-removed "
            "directory reads this way) and repair or remove it; your reply "
            "stays unread until then, and the discussion continues from it on "
            "its own once the tree reads again.",
            reason=_state._DISCUSSION_UNREADABLE,
        )
        return
    if stranded.paths:
        found = f"it is holding {len(stranded.paths)} uncommitted change(s)"
        reason = _state._DISCUSSION_DIRTY
        listing = f"\n\n{_park_messages._paths_markdown(stranded.paths)}"
    else:
        found = "it carries commits made since that round opened"
        reason = _state._DISCUSSION_COMMITS
        listing = ""
    _parks._park_discussion(
        run,
        f"{config.HITL_MENTIONS} your reply is noted, but the per-issue "
        "worktree is no longer the checkout this discussion was left on "
        f"({found}), so no round was opened on it and nothing was overwritten."
        f" {_park_messages._reset_target(run)} Your reply stays unread until "
        f"then, and the discussion continues from it on its own once the tree "
        f"is back.{listing}",
        reason=reason,
    )
