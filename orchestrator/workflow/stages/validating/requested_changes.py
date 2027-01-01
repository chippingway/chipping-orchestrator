# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The two verdicts that are not an approval.

CHANGES_REQUESTED runs its dev fix -- handed over by `review_handoffs`, through
the feedback post, the run, and its finish here -- under the `fixing` label
rather than `validating`, so the active job reads as what it is instead of as
reviewer work. The handoff, the round, and what each park records are in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.

A reviewer that emitted no VERDICT line is the other verdict, and it splits by
whose failure it was (`_reviewer_no_verdict_park`).
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.agents import provider_failures as _provider_failures
from orchestrator.git.verification import probes as _verification_probes
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    agent_diagnostics as _agent_diagnostics,
    comments as _comments,
    guards as _guards,
    messages as _messages,
    prompts as _prompts,
    report_records as _records,
    review_verdict_records as _verdict_records,
    usage as _usage,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    resume as _dev_resume,
    resume_request as _dev_resume_request,
)
from orchestrator.workflow.stages.validating import (
    feedback_posts as _feedback_posts,
    fix_reports as _fix_reports,
    models as _models,
    report_settlement as _report_settlement,
    review_verdicts as _verdicts,
    review_writes as _review_writes,
    rounds as _rounds,
    state as _state,
)
from orchestrator.workflow.stages.validating.fix_road import road as _requested_road
from orchestrator.workflow.state import WorkflowLabel, stage_name

log = logging.getLogger("orchestrator.workflow")

# The mark the fixing stage hands the round back on, where the relabel to `validating` never landed.
_SETTLES_THE_ROUND = ((_records.SETTLED_ROUND, True),)

# What the commit recording the round's report retires: the persisted change request it answers.
_RETIRES = ((_pinned_keys.REVIEW_RETURNED_VERDICT, None),)


def _reviewer_no_verdict_park(review) -> tuple[str, str]:
    """Name the park a verdict-less reviewer run earns, and what it is told.

    Two shapes are the provider's failure rather than the reviewer's. A silent
    crash (empty last message + non-zero exit -- codex-side error, network
    blip) leaves no review output the dev could act on. A transient provider
    refusal (`API Error: 529 Overloaded` and its 5xx siblings) leaves a
    NON-EMPTY message that is the server's words, not the reviewer's, and
    reading it as a missing verdict would send an outage to manual
    adjudication. Both are `reviewer_failed`, which a later tick retries.

    Everything else -- real text that merely omitted the VERDICT line, or a clean exit
    with no text -- is for a human to read, and stays `reviewer_no_verdict`.
    """
    if _provider_failures.is_transient_provider_failure(review):
        outage = (
            "the model provider is temporarily unavailable and the review "
            "will be retried on a later tick."
        )
        return _state._REASON_REVIEWER_FAILED, outage
    if not (review.last_message or "").strip() and review.exit_code != 0:
        return _state._REASON_REVIEWER_FAILED, "manual adjudication needed."
    return "reviewer_no_verdict", "manual adjudication needed."


def _park_reviewer_no_verdict(
    gh: _client.GitHubClient,
    issue,
    state: _pinned_state.PinnedState,
    reviewer_run: _models._ReviewerRun,
) -> None:
    """Park `validating` when the reviewer produced no VERDICT line, with what its run returned.

    `_reviewer_no_verdict_park` splits the transient failures from the one
    that needs a human, and only a transient reason is kept on the pinned
    state; the park's event carries either. stderr diagnostics ride along only
    when there was no model output at all -- a human reading real reviewer
    text does not need the subprocess tail too.
    """
    review = reviewer_run.agent_result
    outcome = _reviewer_no_verdict_park(review)
    raw = (review.last_message or "").strip() or "(reviewer produced no final message)"
    diag = (
        ""
        if (review.last_message or "").strip()
        else _agent_diagnostics._format_stderr_diagnostics(review, "Reviewer")
    )
    log.warning(
        "issue=#%s reviewer emitted no VERDICT; exit_code=%d "
        "timed_out=%s stderr_tail=%r",
        issue.number, review.exit_code, review.timed_out,
        _agent_diagnostics._stderr_log_tail(review),
    )
    kept = outcome[0] if outcome[0] == _state._REASON_REVIEWER_FAILED else None
    _review_writes.parks_the_return(gh, issue, state, reviewer_run, (
        kept,
        lambda: _guards._park_awaiting_human(
            gh,
            issue,
            state,
            f"{config.HITL_MENTIONS} reviewer did not emit a VERDICT line; "
            f"{outcome[1]}\n\n_Last reviewer message:_\n\n"
            f"{_messages._as_blockquote(raw)}{diag}",
            reason=outcome[0],
            agent_role="reviewer",
            session_id=review.session_id,
            review_round=_guards._safe_int(reviewer_run.round_n),
            retry_count=_guards._safe_int(state.get(_pinned_keys.RETRY_COUNT)),
            pr_number=_guards._safe_int(reviewer_run.pr_number),
            bounded=True,
        ),
    ))


def _post_reviewer_feedback(
    context: _models._RequestedChanges, held: _verdict_records.ReturnedVerdict, *, finds: bool = False,
) -> int | None:
    """Post the reviewer's feedback on the PR for the persisted request `held`; the id it landed as, or None.

    None where there is no pull request to post on, the post failed, or its
    response named no positive whole id. The id is the caller's to stage: only
    the post's entry in the orchestrator's comment ledger is staged here.

    `finds` looks first for the post an earlier tick made for `held` itself,
    and takes it with nothing posted. A thread that will not read posts nothing
    and answers None.
    """
    if context.pr_number is None:
        return None
    words = _feedback_posts.posted(context.round_n, context.feedback)
    pr_number = int(context.pr_number)
    try:
        found = _feedback_posts.finds(context.gh, pr_number, held) if finds else None
    except Exception:
        log.exception(
            "issue=#%s could not read PR #%s for the review an earlier tick may have posted",
            context.issue.number,
            context.pr_number,
        )
        return None
    if found is not None:
        _comments._track_orchestrator_comment(context.state, found)
        return found
    try:
        reviewer_comment = _comments._post_pr_comment(
            context.gh, pr_number, context.state, _feedback_posts.receipted(words, held),
        )
    except Exception:
        log.exception(
            "issue=#%s could not post review to PR #%s",
            context.issue.number,
            context.pr_number,
        )
        return None
    # A whole, positive comment id and nothing else: a flag or a fraction
    # coerced to one would anchor a replay to some other comment.
    return _pinned_values.as_recorded_number(getattr(reviewer_comment, "id", None))


def _run_requested_fix(
    context: _models._RequestedChanges, **resume: object,
) -> _models._AwaitingDevAttempt:
    """Resume the developer on the reviewer's feedback under `workflow:fixing`.

    `resume` is what the request's handoff adds: `owed`, the launch it owes
    once, and `findings`, what the fix prompt delivers of the request. A resume
    that came back held answers paused
    (`implementing/resume._resume_dev_with_text`).
    """
    before_sha = _verification_probes._head_sha(context.wt)
    spends = _rounds._spends_a_requested_round(context.round_n).fields + _SETTLES_THE_ROUND
    worktree, agent_result, paused = _dev_resume._resume_dev_with_text(_dev_resume_request._DevResumeRequest(
        context.gh,
        context.spec,
        context.issue,
        context.state,
        _prompts._build_fix_prompt(context.feedback),
        stage=stage_name(WorkflowLabel.FIXING),
        completion=_requested_road(context, before_sha, spends),
        **resume,
    ))
    context.state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())
    return _models._AwaitingDevAttempt(
        _models._DevFixRun(worktree, agent_result, before_sha), paused,
    )


def _finish_requested_fix(
    context: _models._RequestedChanges,
    attempt: _models._AwaitingDevAttempt,
    handed: _verdict_records.ReturnedVerdict,
) -> None:
    """Read what the fix round left, and hand the pull request back with it, the request `handed` retired.

    The round is spent by a report reaching the pull request exactly as it is
    by a commit, because both are a handover the next reviewer has to read
    afresh: a report round that spent nothing would let a developer answer the
    same reviewer forever without `MAX_REVIEW_ROUNDS` ever counting it.

    The label moves BEFORE the binding: moved after it, a settled report would
    stand beside a label still claiming the round it closed.

    The request `handed` is retired in a guarded commit recording what the
    round left -- its report's, its park's, or the hand-back's (`_answers`) --
    and stays on the comment until one lands. A paused run, and one the
    shutdown sweep killed, write nothing here.
    """
    if attempt.paused:
        return
    owed = _rounds._spends_a_requested_round(context.round_n)
    outcome = _fix_reports._post_requested_fix_result(
        context.gh,
        context.spec,
        context.issue,
        context.state,
        attempt.run.entering(
            # Named for the reason `_DevFixRun.stage` gives.
            stage=WorkflowLabel.FIXING,
            spends=owed,
            # No drift check snapshotted a revision for this route, so the
            # pinned baseline is what its report is stamped with.
            handed=_records.HandedRun(
                WorkflowLabel.FIXING,
                spends=owed.fields + _SETTLES_THE_ROUND,
                retires=_RETIRES,
                decided_on=_review_writes.ANSWERED.decided_on | _review_writes.VERDICT_STANDS_ON,
            ),
        ),
    )
    if outcome not in _state._REPORTING_OUTCOMES:
        if not _guards._ignore_if_interrupted(context.issue, attempt.run.agent_result):
            _answers(context, handed)
        return
    if outcome == _state._OUTCOME_PUSHED:
        _late_gate_models._spend(context.state, owed)
    context.gh.set_workflow_label(context.issue, WorkflowLabel.VALIDATING)
    if _answers(context, handed):
        _report_settlement._settles_the_report(
            context.gh, context.spec, context.issue, context.state,
            WorkflowLabel.VALIDATING,
        )


def _answers(context: _models._RequestedChanges, handed: _verdict_records.ReturnedVerdict) -> bool:
    """Land what the round left with the request `handed` retired, in one guarded commit; whether that was confirmed.

    A state withheld behind an earlier write -- the report's own record,
    refused or never confirmed, say -- writes nothing here.
    """
    if context.state.withheld:
        return False
    _verdicts.drops_the_verdict(context.state, only=handed)
    return _review_writes.lands(context.gh, context.issue, context.state, _review_writes.ANSWERED)


def _park_review_cap(
    gh: _client.GitHubClient,
    issue,
    state: _pinned_state.PinnedState,
    round_n: int,
) -> None:
    _guards._park_awaiting_human(
        gh, issue, state,
        f"{config.HITL_MENTIONS} review still has comments after "
        f"{round_n} round(s); manual intervention needed. To grant "
        "more rounds without losing the PR/worktree, reply with "
        "`/orchestrator add-review-rounds N` "
        "(N = additional rounds, e.g. `1`).",
        reason=_state._REASON_REVIEW_CAP,
        # The awaiting-human branch needs this reason on the comment to route the
        # operator's `/orchestrator add-review-rounds` command.
        keep_reason=True,
        bounded=True,
    )
    gh.write_pinned_state(issue, state)
