# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The order a park's claimants are asked, and the resume none of them wanted.

The auto-rebase reasons are checked first and answered with silence: a reply
there is the base refresh's to answer (`docs/state-machine.md#base-refresh`).

After that the three park-reason decisions are asked in order and the first
one that claims the tick wins. Only when none does is this a plain
awaiting-human resume, and a bare `/orchestrator continue` against a park that
needs real words is refused there rather than spent on the dev.

What a reply to each park leads to, and what the resume it gets publishes and
spends, is in `docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import state as _base_sync_state
from orchestrator.workflow.engine import (
    guards as _guards,
    messages as _messages,
    park_watermarks as _park_watermarks,
    report_delivery as _report_delivery,
    report_records as _records,
    usage as _usage,
)
from orchestrator.workflow.stages.validating import (
    awaiting as _awaiting,
    drift_outcomes as _outcomes,
    fix_disposition as _fix_disposition,
    models as _models,
    report_settlement as _report_settlement,
    rounds as _rounds,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel


def _resume_validating_awaiting_dev(context: _models._AwaitingValidation) -> str:
    continue_action = (
        _messages._continue_command_action(context.comments, context.park_reason)
        if context.comments else "passthrough"
    )
    if continue_action == "refuse":
        _park_watermarks._refuse_parked_continue(
            context.gh, context.issue, context.state, context.comments,
        )
        context.gh.write_pinned_state(context.issue, context.state)
        return _state._OUTCOME_RETURN
    drifting = bool(context.state.get(_state._OPEN_DRIFT)) or (
        _report_delivery.owes_a_report(context.state)
    )
    attempt = _awaiting._run_awaiting_dev(context, continue_action, drifting=drifting)
    if _stops_after_the_run(context, attempt):
        return _state._OUTCOME_RETURN
    if drifting:
        return _answers_the_drift_park(
            context, attempt,
            _rounds._spends_for_an_owed_publication(context.state),
        )
    owed = _rounds._spends_next_round(context.state)
    pushed = _fix_disposition._handle_dev_fix_result(
        context.gh,
        context.spec,
        context.issue,
        context.state,
        attempt.run.entering(spends=owed),
    )
    if not pushed:
        if not _guards._ignore_if_interrupted(
            context.issue, attempt.run.agent_result,
        ):
            context.gh.write_pinned_state(context.issue, context.state)
        return _state._OUTCOME_RETURN
    _rounds._bump_review_round(context.state, owed)
    context.gh.write_pinned_state(context.issue, context.state)
    return _state._OUTCOME_RETURN


def _stops_after_the_run(
    context: _models._AwaitingValidation,
    attempt: _models._AwaitingDevAttempt | None,
) -> bool:
    """Whether the tick is over before the run's result may be read at all.

    True where there was nothing to resume on, and where the resume came back
    held (`resume._resume_dev_with_text`).
    """
    if attempt is None:
        return True
    context.state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())
    return attempt.paused


def _answers_the_drift_park(
    context: _models._AwaitingValidation,
    attempt: _models._AwaitingDevAttempt,
    owed,
) -> str:
    """Read a resume answering a park over an unanswered edit or an owed report, as the drift resume's own is read.

    The run is handed the revision this batch delivers, so its report is
    stamped with the content that produced it. `owed` is what a pushed
    publication spends, frozen by the caller.
    """
    outcome = _outcomes._post_user_content_change_result(
        context.gh,
        context.spec,
        context.issue,
        context.state,
        attempt.run.entering(
            spends=owed,
            handed=_records.HandedRun(
                WorkflowLabel.VALIDATING,
                context.batch.delivery.requirements_revision,
            ),
        ),
    )
    if _guards._ignore_if_interrupted(context.issue, attempt.run.agent_result):
        return _state._OUTCOME_RETURN
    if outcome == _state._OUTCOME_PUSHED:
        _rounds._bump_review_round(context.state, owed)
    context.gh.write_pinned_state(context.issue, context.state)
    if outcome in _state._REPORTING_OUTCOMES:
        _report_settlement._settles_the_report(
            context.gh, context.spec, context.issue, context.state,
            WorkflowLabel.VALIDATING,
        )
    return _state._OUTCOME_RETURN


def _handle_validating_awaiting_human(context: _models._AwaitingValidation) -> str:
    """Route an awaiting-human `validating` tick after a park.

    ``"return"`` is a tick that is fully handled, and ``"spawn_reviewer"`` a
    park cleared into a reviewer re-run, staged and not yet written.
    """
    if context.park_reason in _base_sync_state._AUTO_REBASE_PARK_REASONS:
        return _state._OUTCOME_RETURN
    for decision_helper in (
        _awaiting._review_cap_awaiting_action,
        _awaiting._transient_awaiting_action,
        _awaiting._reviewer_retry_awaiting_action,
    ):
        action = decision_helper(context)
        if action is not None:
            return action
    return _resume_validating_awaiting_dev(context)
