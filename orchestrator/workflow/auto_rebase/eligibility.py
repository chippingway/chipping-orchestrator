# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether one refresh-time PR rebase may run at all.

Each gate is a reason to leave the worktree as it stands. Two of them also hand
on a pinned anchor, since no recovery is reached past them: the label's to
`git/base_sync/replay_cleanup`, to clear or park, and the pull request's, where
that pull request is over, to `terminal_handoff`, to end. The order the gates are
asked in is the coordinator's (`engine/base_rewrite.py`), and what they protect is in
`docs/state-machine.md#base-refresh` ("Base refresh").
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace

from github.PullRequest import PullRequest

from orchestrator.git.base_sync import (
    recovery,
    replay_cleanup as _replay_cleanup,
)
from orchestrator.git.base_sync.models import (
    _AutoRebaseContext,
    _AutoRebaseDecision,
    _AutoRebaseRecoveryContext,
)
from orchestrator.git.base_sync.state import (
    _AUTO_REBASE_PARK_REASONS,
    _PR_REFRESH_DETOUR_LABELS,
)
from orchestrator.git.verification import status as _worktree_status
from orchestrator.github.comments import filter_trusted
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import terminal_handoff as _terminal_handoff

log = logging.getLogger("orchestrator.base_sync")


def _auto_rebase_label_is_eligible(
    context: _AutoRebaseContext,
    proves_before_a_park: Callable[[_AutoRebaseRecoveryContext], bool] | None = None,
) -> bool:
    """Clear stale recovery state and reject labels refresh does not drive.

    An anchor under such a label is answered here, with the clear or the park
    `replay_cleanup` chooses between, since no later tick under this label
    reaches the recovery. `proves_before_a_park` is handed on to the context
    that park is taken in.
    """
    if context.label in _PR_REFRESH_DETOUR_LABELS:
        return True
    if context.pending_pre_rebase_sha:
        _replay_cleanup._answers_an_ineligible_label(
            replace(recovery._recovery_context(context), proves_before_a_park=proves_before_a_park),
        )
    log.debug(
        "issue=#%d behind %s/%s by %d but label=%r; not auto-rebasing",
        context.issue.number,
        context.spec.remote_name,
        context.spec.base_branch,
        context.behind,
        context.label,
    )
    return False


def _auto_rebase_retry_decision(
    context: _AutoRebaseContext,
) -> _AutoRebaseDecision:
    """Keep stage-owned parks intact and recognize a trusted retry reply.

    The reply is only reported: the park is left for the rebase or the recovery
    that acts on it, so a later gate that early-returns cannot consume the reply.
    """
    if not context.state.get(_pinned_keys.AWAITING_HUMAN):
        return _AutoRebaseDecision(should_continue=True)

    park_reason = context.state.get(_pinned_keys.PARK_REASON)
    if park_reason not in _AUTO_REBASE_PARK_REASONS:
        log.debug(
            "issue=#%d behind %s/%s by %d but awaiting_human=True "
            "with park_reason=%r; leaving park intact rather than "
            "auto-rebasing",
            context.issue.number,
            context.spec.remote_name,
            context.spec.base_branch,
            context.behind,
            park_reason,
        )
        return _AutoRebaseDecision(should_continue=False)

    last_action_id = context.state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
    new_comments = filter_trusted(
        context.gh.comments_after(context.issue, last_action_id)
    )
    if not new_comments:
        log.debug(
            "issue=#%d behind %s/%s by %d, parked on %r with no new "
            "human comment; staying parked",
            context.issue.number,
            context.spec.remote_name,
            context.spec.base_branch,
            context.behind,
            park_reason,
        )
        return _AutoRebaseDecision(should_continue=False)

    consumed_comment_id = max(comment.id for comment in new_comments)
    log.info(
        "issue=#%d parked on %r had a new human comment; will clear "
        "the park if a retry is actually attempted this tick (gates "
        "that early-return preserve the park on disk so the "
        "operator's reply is not silently consumed)",
        context.issue.number,
        park_reason,
    )
    return _AutoRebaseDecision(
        should_continue=True,
        consumed_comment_id=consumed_comment_id,
    )


def _answers_only_the_anchor(context: _AutoRebaseContext) -> bool:
    """Whether a park the retry decision kept still owes its anchor a recovery.

    A park this refresh itself left owes none. Its reply IS the retry, and a
    recovery taken without one could re-run a reset git already refused,
    and say so again, on every tick.
    """
    return bool(context.pending_pre_rebase_sha) and (
        context.state.get(_pinned_keys.PARK_REASON) not in _AUTO_REBASE_PARK_REASONS
    )


def _open_auto_rebase_pr(
    context: _AutoRebaseContext,
) -> PullRequest | None:
    """Return the PR where it reads as open, else None.

    An attempt still in flight beside one that is over is handed to
    `terminal_handoff` to end.
    """
    try:
        pr = context.gh.get_pr(context.pr_number)
    except Exception:  # noqa: BLE001 - an unreadable PR is retried on the next tick
        log.debug(
            "issue=#%d could not fetch PR #%d for refresh rebase; "
            "leaving label alone, handler will retry next tick",
            context.issue.number,
            context.pr_number,
        )
        return None

    pr_status = context.gh.pr_state(pr)
    if pr_status == "open":
        return pr
    if context.pending_pre_rebase_sha and _terminal_handoff._retires_the_terminal_handoff(
        context, getattr(pr.head, "sha", None) or "",
    ):
        log.info(
            "issue=#%d PR #%d is %s and an attempt was still in flight for "
            "it; ending the anchor, the debt it owed that pull request, and "
            "the permission granted for the push it made or never made",
            context.issue.number,
            context.pr_number,
            pr_status,
        )
    log.debug(
        "issue=#%d PR #%d is %s; not auto-rebasing (handler will finalize)",
        context.issue.number,
        context.pr_number,
        pr_status,
    )
    return None


def _normal_auto_rebase_can_start(context: _AutoRebaseContext) -> bool:
    """Whether the checkout is behind the base, once `_worktree_dirty_files` has named no path in it."""
    if _worktree_status._worktree_dirty_files(context.worktree):
        log.debug(
            "issue=#%d skipping base sync: worktree has uncommitted changes",
            context.issue.number,
        )
        return False
    return context.behind != 0
