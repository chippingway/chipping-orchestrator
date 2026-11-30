# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Hand an issue out of decomposition when the switch is off or its candidate is within the ceiling.

Implementation can start on the same tick. A fix returns to its existing PR
through the publication checks ahead of the next fixing handler.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import comments as _comments, completion_recovery as _completion_recovery
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.decomposition import (
    late_park_state as _late_park_state,
    late_reconcile as _late_reconcile,
    late_relabel as _late_relabel,
    state as _state,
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
    because a live late generation may not be routed. False means the caller
    should proceed to spawn the decomposer.

    Every path after this point spawns the decomposer (fresh or via the
    awaiting_human resume), so an operator who restarts with DECOMPOSE=off
    after `_handle_pickup` already labeled the issue `decomposing` -- or
    while it is parked there awaiting a human -- would still see the
    disabled rollout create manifests and child issues. Drop into the
    legacy implementing flow exactly as `_handle_pickup` does on a freshly
    unlabeled issue. The half-finished recovery above must keep running
    regardless of the flag: abandoning orphan children (already on GitHub)
    because new decompositions are now disabled would strand work, which
    is not what a kill switch should do.

    A live late generation stops the route for that same reason, one step
    further on. Such an issue is not waiting to be decomposed -- its
    implementation is already committed and measured past the ceiling -- so
    the legacy route would publish an oversized candidate as though a `single`
    verdict had been recorded for it, which is the one outcome the size gate
    exists to prevent. The switch still keeps new candidates out of the gate;
    it does not decide the ones already in it.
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
    # Clear decomposer-side park state. Without this,
    # `_handle_implementing` reads `awaiting_human=True` and
    # tries to resume a dev session that was never spawned --
    # at best it stalls on `comments_after`, at worst the
    # follow-up text becomes the sole prompt instead of the
    # real implement prompt.
    state.set(_state._AWAITING_HUMAN, False)
    state.set(_state._PARK_REASON, None)
    # Stand the reply boundary past every comment visible at this
    # transition, mirroring `_handle_ready`'s ratchet: none of them is a reply
    # the dev owes an answer to, and left above a decomposer-era park's mark
    # the first park after the spawn would read them as one. Standing it there
    # records no delivery: only what the implement prompt -- bounded, dropping
    # the oldest first -- records as quoted of the decomposing-era thread
    # counts as answered feedback (`thread_delivery`). One-way, so a higher
    # prior value is never lowered.
    latest = gh.latest_comment_id(issue)
    if isinstance(latest, int):
        prior = state.get(_state._LAST_ACTION_COMMENT_ID)
        if not isinstance(prior, int) or latest > prior:
            state.set(_state._LAST_ACTION_COMMENT_ID, latest)
    gh.set_workflow_label(issue, WorkflowLabel.IMPLEMENTING)
    gh.write_pinned_state(issue, state)
    _hand_on_to_implementing(gh, spec, issue, state)
    return True


def _hand_on_to_implementing(
    gh: GitHubClient, spec: config.RepoSpec, issue: Issue, state: PinnedState,
) -> None:
    """Run the implementing tick this relabel hands the issue to.

    The issue is FETCHED again first, and that is the whole of what this owner
    adds. The relabel keeps the labels of the object in hand in step with its
    own write, but that object is otherwise the one this tick was dispatched
    with, and anything a human changed on the issue since is on GitHub rather
    than on it. The handler below publishes on the issue it is handed, so it
    is handed GitHub's.

    A read that fails ends the tick instead of running on the object in hand.
    The label is already durable, so the next tick dispatches this issue to
    the implementing handler on a freshly read one and nothing is lost but a
    poll.

    A captured developer completion `state` carries is asked about first, as
    the dispatcher asks ahead of every handler it reaches
    (`completion_recovery`): the handler would read its commit as unreported
    work or run the developer again, so one that holds ends the tick here.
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
    """Return a measured revision to the stage that will publish it.

    Release the PR hold and reconcile the recorded PR before changing the label.
    Keep the measurement across the label write so either stage can resume after
    a crash. The next fixing poll checks the existing PR and its frozen lease.
    Initial implementation uses its usual inline handoff.
    """
    generation = _late_state.read_late_generation(state)
    target = _late_relabel._settled_stage(generation)
    if target is None:
        return False
    log.info(
        "issue=#%d returning candidate %s to %s for publication",
        issue.number, generation.candidate_sha, target,
    )
    context = _LateContext(
        gh=gh, spec=spec, issue=issue, state=state,
        generation=generation,
    )
    if not _late_reconcile._released_hold(context):
        return True
    if not _late_reconcile._reconciled_pr(context):
        return True
    _comments._post_issue_comment(
        gh, issue, state, _SETTLED_NOTICE.format(label=target),
    )
    _late_park_state._persist(context)
    gh.set_workflow_label(issue, target)
    if target == WorkflowLabel.IMPLEMENTING:
        _hand_on_to_implementing(gh, spec, issue, state)
    return True
