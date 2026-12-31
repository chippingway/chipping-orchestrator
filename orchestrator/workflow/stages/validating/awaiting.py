# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a park is waiting for, and who the reply belongs to.

An awaiting-human `validating` issue is not one state but several, and the
`park_reason` is what says which. Each decision here answers only under its own
reasons and returns None where it has no answer, so the caller can ask them in
order and fall through to the plain dev resume only when none claims the tick.
What each reason waits for, and what its reply buys, is in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.

`_run_awaiting_dev` is the fall-through when none of those match, and it
splits `retry` from a plain reply -- a retry re-issues the orchestrator's own
continue prompt and stages the batch as consumed ahead of the run, since what
the operator bought is the prompt rather than a delivery of their words, while
a reply hands the human's words to the dev and is consumed only behind a run
that counts as started on them (`resume_batch._counts_as_delivered`).
"""
from __future__ import annotations

from pathlib import Path

from orchestrator import config
from orchestrator.agents.models import AgentResult
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    messages as _messages,
    prompt_notes as _prompt_notes,
    report_delivery as _report_delivery,
)
from orchestrator.workflow.stages.implementing import (
    drift_road as _drift_road,
    resume as _dev_resume,
    resume_request as _dev_resume_request,
    worktree as _dev_worktree,
)
from orchestrator.workflow.stages.implementing.completion_roads import CompletionRoad
from orchestrator.workflow.stages.validating import (
    models as _models,
    provider_stops as _provider_stops,
    recovery as _recovery,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel


def _cap_command_to_answer(
    context: _models._AwaitingValidation,
) -> _state._ReviewRoundsCommand | None:
    """The `/orchestrator add-review-rounds N` command this tick has to answer.

    Returns ``(comment, n, None)`` for a positive `N`; ``(comment, n, reason)``
    when the newest comment carrying a command asks for zero rounds; ``None``
    when there is nothing here to act on. Walks newest-first so a corrected
    command supersedes a stale one posted earlier in the same batch.

    The last grant WRITTEN DOWN comes back None too, since the batch a LATER
    cap freezes can offer its command again.
    """
    granted_on = context.state.get(_state._CAP_GRANTED_ON)
    for comment in reversed(context.comments):
        body = comment.body or ""
        command_match = _state._ADD_REVIEW_ROUNDS_RE.search(body)
        if not command_match:
            continue
        if comment.id == granted_on:
            return None
        additional_rounds = int(command_match.group(1))
        if additional_rounds <= 0:
            return (
                comment,
                additional_rounds,
                f"expected a positive integer (got `{additional_rounds}`)",
            )
        return (comment, additional_rounds, None)
    return None


def _is_bare_command(issue_comment) -> bool:
    """Whether this comment is the cap command and nothing else.

    Only a bare one may be recorded as read when this road answers it
    (`_AwaitingValidation.consume_command`).
    """
    written = (getattr(issue_comment, "body", "") or "").strip()
    return _state._ADD_REVIEW_ROUNDS_RE.fullmatch(written) is not None


def _review_cap_awaiting_action(
    context: _models._AwaitingValidation,
) -> str | None:
    if context.park_reason != _state._REASON_REVIEW_CAP:
        return None
    command = _cap_command_to_answer(context)
    if command is None:
        return _state._OUTCOME_RETURN
    answered, additional_rounds, error = command
    if _is_bare_command(answered):
        context.consume_command(answered)
    if error is not None:
        if not context.already_answered(answered):
            _comments._post_issue_comment(
                context.gh,
                context.issue,
                context.state,
                f":warning: `/orchestrator add-review-rounds` ignored: {error}.",
            )
        context.gh.write_pinned_state(context.issue, context.state)
        return _state._OUTCOME_RETURN
    new_round = max(0, config.MAX_REVIEW_ROUNDS - additional_rounds)
    context.state.set(_pinned_keys.REVIEW_ROUND, new_round)
    context.state.set(_state._CAP_GRANTED_ON, answered.id)
    # The grant is a control, and a batch carrying nothing else asks the
    # developer for nothing; any other comment or words beside it count as
    # requirements.
    context.bought_a_round(carries_requirements=not (
        _is_bare_command(answered)
        and all(seen.id == answered.id for seen in context.comments)
    ))
    context.clear_park()
    _comments._post_issue_comment(
        context.gh,
        context.issue,
        context.state,
        f":arrows_counterclockwise: review-cap reset: granting "
        f"{additional_rounds} more round(s) "
        f"(`review_round`={new_round}/{config.MAX_REVIEW_ROUNDS}); "
        "rerunning reviewer.",
    )
    return "spawn_reviewer"


def _transient_awaiting_action(
    context: _models._AwaitingValidation,
) -> str | None:
    if (
        context.comments
        or context.park_reason not in _state._VALIDATING_TRANSIENT_PARK_REASONS
    ):
        return None
    recovery = _recovery._try_recover_validating_transient_park(
        context.gh, context.spec, context.issue, context.state,
    )
    if recovery not in _state._RECOVERY_HOLDS_THE_PARK:
        followup = _recovery._recovery_followup_comment(
            context.gh,
            context.issue,
            context.state,
            context.park_reason,
            recovery,
        )
        if followup is not None:
            _comments._post_issue_comment(
                context.gh, context.issue, context.state, followup,
            )
        context.clear_park()
        if context.state.get(_report_delivery.OWED_ROUND_RESET):
            context.state.set(_report_delivery.OWED_ROUND_RESET, None)
        context.gh.write_pinned_state(context.issue, context.state)
    return _state._OUTCOME_RETURN


def _reviewer_retry_awaiting_action(
    context: _models._AwaitingValidation,
) -> str | None:
    if context.park_reason not in _state._REVIEWER_SIDE_PARK_REASONS:
        return None
    if context.park_reason in _state._CONTINUE_ONLY_PARK_REASONS and not _provider_stops.answers_the_park(context):
        return _state._OUTCOME_RETURN
    if not context.comments:
        return None
    flagged = context.park_reason == _state._REASON_REVIEWER_CYBER_POLICY
    context.bought_a_round(carries_requirements=not flagged and not all(
        _messages._is_bare_orchestrator_continue(seen) for seen in context.comments
    ))
    context.clear_park()
    return "spawn_reviewer"


def _resume_awaiting_dev_agent(
    context: _models._AwaitingValidation,
    continue_action: str,
    completion: CompletionRoad | None = None,
) -> tuple[Path, AgentResult, bool] | None:
    if continue_action != "retry":
        return _dev_resume._resume_developer_on_human_reply(
            context.gh,
            context.spec,
            context.issue,
            context.batch,
            completion=completion,
        )
    context.consume_comments()
    return _dev_resume._resume_dev_with_text(_dev_resume_request._DevResumeRequest(
        context.gh,
        context.spec,
        context.issue,
        context.state,
        _prompt_notes._DEVELOPER_CONTINUE_RETRY_PROMPT,
        regrounding=context.batch.retrying,
        completion=completion,
    ))


def _run_awaiting_dev(
    context: _models._AwaitingValidation, continue_action: str, *, drifting: bool = False,
) -> _models._AwaitingDevAttempt | None:
    """Resume the developer over the context's frozen batch; None where it holds nothing to resume on.

    `drifting` is a reply the caller reads as the rest of a drift resume --
    over a drift park or a report this issue owes -- which is launched on the
    drift road, frozen over that batch (`implementing/drift_road`).
    """
    worktree = _dev_worktree._ensure_resume_worktree(context.spec, context.issue, context.state)
    before_sha = _verification_probes._head_sha(worktree)
    road = _drift_road.road(
        WorkflowLabel.VALIDATING,
        context.state,
        _drift_road.DriftReading.settled_by(context.batch.delivery, context.batch.state),
        _drift_road.launched_in(context.spec, context.issue.number, context.state, worktree),
    ) if drifting else None
    resumed = _resume_awaiting_dev_agent(context, continue_action, road)
    if resumed is None:
        return None
    return _models._AwaitingDevAttempt(
        _models._DevFixRun(resumed[0], resumed[1], before_sha), resumed[2],
    )
