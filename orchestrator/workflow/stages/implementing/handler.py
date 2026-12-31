# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One implementing tick, in the order its questions have to be asked.

That order is described in `docs/state-machine.md#_handle_implementing-label-workflowimplementing`.

After the run the interruption and live-pause refusals come before the disposition (`engine/guards`).
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    completion_recovery as _completion_recovery,
    drift as _engine_drift,
    guards as _guards,
    record_admission as _record_admission,
    retry_budget as _retry_budget,
    terminal_reading as _terminal_reading,
    terminals as _terminals,
    usage as _usage,
)
from orchestrator.workflow.stages.discussion.state import (
    _PLAN_PATH as _DISCUSSION_PLAN_PATH,
    _PLAN_SHA as _DISCUSSION_PLAN_SHA,
)
from orchestrator.workflow.stages.implementing import (
    candidate_recovery as _candidate_recovery,
    continue_command as _continue_command,
    disposition as _disposition,
    drift as _drift,
    late_recovery as _late_recovery,
    plan_handoff as _plan_handoff,
    read_only_relabel as _read_only_relabel,
    spawn as _spawn,
)
from orchestrator.workflow.stages.implementing.resume_batch import _ReplyBatch
from orchestrator.workflow.stages.implementing.state import (
    _EDIT_OWED_BY_THE_SPAWN,
    _EDIT_OWNS_THE_TICK,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


def _recorded_pr_is_the_plan(
    state: PinnedState, head_sha: str | None,
) -> bool:
    """True while the PR this issue records still carries only the plan.

    While `discussion_plan_path` stands the PR is the plan whatever its head says
    now; past the handoff that retires it the head settles it, against
    `discussion_plan_sha` (`docs/state-machine.md#_handle_implementing-label-workflowimplementing`).

    `head_sha` is the caller's, always: this owner takes no reading of its own.
    """
    if state.get(_pinned_keys.PR_NUMBER) is None:
        return False
    if state.get(_DISCUSSION_PLAN_PATH):
        return True
    plan_sha = state.get(_DISCUSSION_PLAN_SHA)
    return bool(plan_sha) and head_sha == plan_sha


def _recorded_pr_holds_the_tick(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> bool:
    """True when the PR this issue records is why nothing else may run.

    The HEAD that tells a plan from a delivery and the STATE the terminals
    decide on come off ONE reading. A reading that failed holds the tick only
    where `discussion_plan_sha` stands; elsewhere it falls through. Neither
    writes anything.
    """
    if _recorded_pr_is_the_plan(state, None):
        return False
    linked = _terminal_reading._linked_pull_request(
        gh, issue, state, "telling a plan from work that has ended",
    )
    if linked.unreadable:
        return bool(state.get(_DISCUSSION_PLAN_SHA))
    if _recorded_pr_is_the_plan(state, linked.head):
        return False
    return _terminals._pr_terminal_stops_the_tick(
        gh, spec, issue, state, linked,
    )


def _unfinished_discussion_holds_the_tick(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> bool:
    """Screen a crashed `discussion` before any terminal can answer for it.

    What the merged-PR terminal would do to one is in
    `docs/state-machine.md#_handle_discussion-label-discussion`.
    """
    if not _read_only_relabel._discussion_in_flight(state):
        return False
    return _read_only_relabel._handle_stale_read_only_park(gh, spec, issue, state)


def _implementing_preflight(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> bool:
    """What is asked ahead of the parked reply, drift check, and spawn; whether one took the tick.

    The read-only park is asked twice, and at most one of the two does any
    work: the screen above returns immediately on an issue carrying no
    in-flight discussion record, and the call in `_terminal_or_relabel_holds`
    returns immediately on one that screen has just handed over.

    An accepted handoff whose branch still stands on its baseline is caught up to its
    plan PR between them, ahead of the question that reads that PR: what
    the humans did to it since the handoff decides both what the PR IS and
    where the developer starts.

    A captured developer completion is decided before all of it, as the
    dispatcher decides one ahead of every handler it reaches
    (`completion_recovery`): what is below may read the captured commit as
    unreported work, or read a reply again. The dispatcher has asked by the
    time it calls in here, but a pickup handing an unlabeled issue to this
    stage in-tick has not.
    """
    if _completion_recovery.capture_holds_the_tick(gh, spec, issue, WorkflowLabel.IMPLEMENTING, state):
        return True
    if _unfinished_discussion_holds_the_tick(gh, spec, issue, state):
        return True
    if _plan_handoff._reconcile_open_plan_handoff(gh, spec, issue, state):
        return True
    if _recorded_pr_holds_the_tick(gh, spec, issue, state):
        return True
    return _terminal_or_relabel_holds(gh, spec, issue, state)


def _terminal_or_relabel_holds(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
) -> bool:
    """The rest of the preflight: a closed issue, the relabel, the size gate's parks, and a frozen candidate.

    A closed issue comes first, since there is nothing to hand over on one.

    The size gate's parks are answered ahead of the generic continue, and a
    frozen candidate with NO park beside it is reconciled next, before the
    spawn could buy a second developer over it.
    """
    if _terminals._finalize_if_issue_closed(gh, spec, issue, state):
        return True
    if _read_only_relabel._handle_stale_read_only_park(gh, spec, issue, state):
        return True
    if _late_recovery._recovers_a_late_park(gh, spec, issue, state):
        return True
    return _candidate_recovery._holds_unreconciled_candidate(gh, spec, issue, state)


def _handle_detected_implementing_drift(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    batch: _ReplyBatch | None,
) -> str | None:
    """What a requirements edit leaves this tick.

    On a parked tick a change is measured by what the park had already read
    (`_ReplyBatch.answered`). An edit found here moves no baseline: what
    records the new one is the settlement of whatever prompt answers it.

    `_EDIT_OWNS_THE_TICK`, `_EDIT_OWED_BY_THE_SPAWN` where the pre-session road
    fell through owing that settlement, or None for no edit.
    """
    new_hash = _engine_drift._detect_user_content_change(
        gh, issue, state, answered=None if batch is None else batch.answered,
    )
    if new_hash is None:
        return None
    return _drift._handle_user_content_drift(gh, spec, issue, state)


def _handle_implementing(gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue) -> None:
    state = _record_admission.admitted_state(gh, issue)
    # A retry-cap park whose sentence was never said, first of all: no road
    # out of that park passes the gate that took it while the notice is owed,
    # so one left owed here would stay owed.
    _retry_budget._replay_owed_notice(gh, issue, state)
    if _implementing_preflight(gh, spec, issue, state):
        return
    # The one batch the continue classifier and the resume answer off on a parked tick, and the drift check measures
    # a change by. That check hashes the live thread itself, and a retry-cap park takes a read of its own.
    batch = _continue_command._parked_batch(gh, issue, state)
    if _continue_command._handle_parked_continue_command(gh, spec, issue, state, batch):
        return

    edit = _handle_detected_implementing_drift(gh, spec, issue, state, batch)
    if edit == _EDIT_OWNS_THE_TICK:
        return

    prepared = _spawn._prepare_dev_run(gh, spec, issue, state, batch)
    if prepared is None:
        return

    state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())

    # Must precede the disposition below, and return WITHOUT writing pinned state.
    if (
        _guards._ignore_if_interrupted(issue, prepared.agent_result)
        or prepared.paused
    ):
        return

    if edit == _EDIT_OWED_BY_THE_SPAWN:
        _drift._settle_edit_on_the_spawn(state, prepared)
    _disposition._dispose_agent_result(gh, spec, issue, state, prepared)
