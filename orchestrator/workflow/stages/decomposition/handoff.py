# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Two ways a `decomposing` issue is handed to implementation with no verdict on it.

Both are steps of `docs/state-machine.md#_handle_decomposing-label-workflowdecomposing`
("`_handle_decomposing`").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import comments as _comments, completion_recovery as _completion_recovery
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import (
    late_park_state as _late_park_state,
    late_reconcile as _late_reconcile,
    late_relabel as _late_relabel,
)
from orchestrator.workflow.stages.decomposition.late_models import _LateContext
from orchestrator.workflow.stages.implementing import handler as _implementing
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_SETTLED_NOTICE = (
    ":straight_ruler: the committed implementation for this issue now measures "
    "under the size ceiling, so there is nothing left to adjudicate; routing "
    "it to `{label}` for publication."
)


def _route_disabled_to_implementing(
    gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state: PinnedState
) -> bool:
    """DECOMPOSE kill-switch bailout.

    Returns True when the caller must return: decomposition is disabled, and
    the issue was either routed to implementation or left exactly where it is
    because a live late generation may not be routed. False means it is enabled.
    """
    if config.DECOMPOSE:
        return False
    if _late_relabel._refuses_disabled_route(state):
        log.info(
            "issue=#%d carries a live oversized candidate; DECOMPOSE=off "
            "leaves it under adjudication rather than routing it to "
            "implementation", issue.number,
        )
        return True
    _comments._post_issue_comment(
        gh, issue, state,
        ":robot: decomposition is disabled; routing this issue "
        "to implementation.",
    )
    # Take the decomposer's park down. Left standing, `_handle_implementing`
    # would wait for a reply to it, and resume on one, rather than spawn the
    # developer on the implement prompt.
    state.clear_park()
    # Stand the reply boundary past every comment visible at this
    # transition, mirroring `_handle_ready`'s ratchet: none of them is a reply
    # the dev owes an answer to, and left above a decomposer-era park's mark
    # the first park after the spawn would read them as one. It records none of
    # them as delivered.
    latest = gh.latest_comment_id(issue)
    if isinstance(latest, int):
        prior = state.get(_pinned_keys.LAST_ACTION_COMMENT_ID)
        if not isinstance(prior, int) or latest > prior:
            state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, latest)
    gh.set_workflow_label(issue, WorkflowLabel.IMPLEMENTING)
    gh.write_pinned_state(issue, state)
    _hand_on_to_implementing(gh, spec, issue, state)
    return True


def _hand_on_to_implementing(
    gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state: PinnedState,
) -> None:
    """Run the implementing tick this relabel hands the issue to.

    The issue is fetched again first: the relabel keeps only the labels of the object in hand in
    step with its own write, and the handler publishes on the issue it is handed. A read that fails
    ends the tick, the label already moved.

    A captured developer completion `state` carries is asked about ahead of the handler
    (`completion_recovery`), and one that holds ends the tick here.
    """
    try:
        handed = gh.get_issue(issue.number)
    except Exception:
        log.exception(
            "issue=#%s could not be re-read after its relabel to %s; leaving "
            "the tick for the next poll rather than publishing against a "
            "stale label", issue.number, WorkflowLabel.IMPLEMENTING,
        )
        return
    if _completion_recovery.capture_holds_the_tick(gh, spec, handed, WorkflowLabel.IMPLEMENTING, state):
        return
    _implementing._handle_implementing(gh, spec, handed)


def _settled_candidate_owns_the_tick(
    gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state: PinnedState,
) -> bool:
    """Hand a candidate the gate has finished with back to publication; whether this took the tick.

    The hold comes off its pull request ahead of the label, because the retirement the implementing
    gate takes next drops this generation, the only copy of the description the hold displaced with
    it. `pr_number` is reconciled there too, since a settled pull request it still named would end
    the issue. A release or a pointer that could not be settled ends the tick with the label where
    it was. The generation itself is kept for that gate to settle, so whichever side of the label a
    tick is lost on, the handback or the gate reads it again.
    """
    if not _late_relabel._settles_to_implementing(state):
        return False
    log.info(
        "issue=#%d carries a committed candidate the size gate settled under "
        "the ceiling; handing it back to implementation rather than "
        "decomposing it again", issue.number,
    )
    context = _LateContext(
        gh=gh, spec=spec, issue=issue, state=state,
        generation=_late_state.read_late_generation(state),
    )
    if not _late_reconcile._released_hold(context):
        return True
    if not _late_reconcile._reconciled_pr(context):
        return True
    _comments._post_issue_comment(
        gh, issue, state, _SETTLED_NOTICE.format(label=WorkflowLabel.IMPLEMENTING),
    )
    _late_park_state._persist(context)
    gh.set_workflow_label(issue, WorkflowLabel.IMPLEMENTING)
    _hand_on_to_implementing(gh, spec, issue, state)
    return True
