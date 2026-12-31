# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One reviewer round: the cap that guards it, and the verdict it produces.

The round-cap check comes before the worktree and the spawn, because the cap
is what stops a review loop that cannot converge from spending agent runs
forever; parking on it leaves the PR and worktree intact so an operator can
grant more rounds instead of restarting the issue.

What a run left is read in a fixed order -- its accounting, a live pause, a
shutdown kill, a timeout, a provider stop -- before any of it is a verdict.
What the launch and the return each record, what a move under the round does,
and where each verdict goes are in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

from dataclasses import replace

from github.Issue import Issue

from orchestrator import config
from orchestrator.agents import models as _agent_models
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    completion_verdicts as _completion_verdicts,
    delivery_records as _delivery_records,
    delivery_settlement as _delivery_settlement,
    guards as _guards,
    prompt_context as _prompt_context,
    review_prompts as _review_prompts,
    run_charge_state as _run_charge_state,
    usage as _usage,
)
from orchestrator.workflow.stages.implementing import session_read as _dev_session_read
from orchestrator.workflow.stages.validating import (
    provider_stops as _provider_stops,
    requested_changes as _requested_changes,
    review_comment as _review_comment,
    review_disposition as _review_disposition,
    review_evidence as _review_evidence,
    review_report as _review_report,
    review_writes as _review_writes,
    state as _state,
)
from orchestrator.workflow.stages.validating.models import _AwaitingValidation, _ReviewerDecision, _ReviewerRun


def _run_reviewer_round(
    gh: GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: PinnedState,
    read: dict,
) -> _ReviewerRun | None:
    """One round over the pull request the issue pointed at as the tick read it; None where the tick ends here.

    `read` is the pinned comment as the tick read it. The reading the round's
    subject is bound to is laid over `state` measured from it before anything
    of the round is written (`review_comment._ResolvedSubject.lays_over`).
    """
    round_n = int(state.get(_pinned_keys.REVIEW_ROUND) or 0)
    if round_n >= config.MAX_REVIEW_ROUNDS:
        _requested_changes._park_review_cap(gh, issue, state, round_n)
        return None

    wt = _worktree_creation._ensure_worktree(
        spec, issue.number,
        branch=_naming._resolve_branch_name(state, spec, issue.number),
    )
    delivered = _prompt_context._delivered_thread(gh, issue, state)
    handover = _review_report._resolves_the_subject(
        gh, issue, state, read.get(_pinned_keys.PR_NUMBER), delivered,
    )
    if handover is None:
        return None
    handover.lays_over(state, read)
    handover = _writes_the_launch(gh, spec, issue, state, handover)
    if handover is None:
        return None
    agent_result, handover = _launches(
        gh, issue, state, handover,
        agent_role="reviewer",
        stage="validating",
        backend=config.REVIEW_AGENT,
        prompt=_review_prompt(
            spec, state, delivered, handover,
        ),
        cwd=wt,
        agent_spec=config.REVIEW_AGENT_SPEC,
        timeout=config.REVIEW_TIMEOUT,
        extra_args=config.REVIEW_AGENT_ARGS,
        review_round=round_n,
        retry_count=state.get(_pinned_keys.RETRY_COUNT),
    )
    return _read_again_on_return(gh, issue, state, _ReviewerRun(
        wt=wt,
        round_n=round_n,
        pr_number=read.get(_pinned_keys.PR_NUMBER),
        agent_result=agent_result,
        delivery=delivered,
        subject=handover.subject,
        resolved_over=handover.resolved_over,
        evidence=handover.evidence,
    ))


def _writes_the_launch(
    gh: GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: PinnedState,
    handover: _review_comment._ResolvedSubject,
) -> _review_comment._ResolvedSubject | None:
    """Commit the reviewer spec and its subject BEFORE the spawn; the subject over that commit, its evidence beside it.

    Committed over the comment as `review_report` bound it rather than as the
    state in hand (`review_writes.lands_the_launch`). None where no commit was
    confirmed to land. The evidence is asked only behind it.
    """
    landed = _review_writes.lands_the_launch(gh, issue, state, handover)
    if landed is None:
        return None
    launched = replace(handover, resolved_over=landed)
    launched.lays_over(state, handover.resolved_over)
    return replace(
        launched,
        evidence=_review_evidence.handed_evidence(gh, spec, issue, state, handover.subject),
    )


def _launches(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    handover: _review_comment._ResolvedSubject,
    **request,
) -> tuple[_agent_models.AgentResult, _review_comment._ResolvedSubject]:
    """Launch the reviewer `request` describes; its result, and the reading its return is measured against.

    A launch the run circuit refuses runs nobody, and over a spent allowance it
    is not charged either. The fields the tracked launch moved are the round's
    own write as well, so they are taken into that reading
    (`review_comment._ResolvedSubject.carrying`). A cyber-policy continue this
    tick honored is spent by the start the reviewer's process follows
    (`provider_stops.spends_the_continue`), so a launch refused ahead of it keeps it.
    """
    before = dict(state.state_data)
    ran = _usage._run_agent_tracked(
        gh,
        _run_charge_state.AgentRunBudget(
            issue=issue, state=state, spends=_provider_stops.spends_the_continue(state, handover.resolved_over),
        ),
        **request,
    )
    return ran, handover.carrying(before, state)


def _read_again_on_return(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    reviewer_run: _ReviewerRun,
) -> _ReviewerRun | None:
    """The run, the pinned comment read again behind it; None to end the tick with its return unrecorded.

    A run whose accounting is unresolved, one an operator paused under, or one
    the shutdown sweep killed, ends the tick before that, in that order, with
    nothing of its return staged.

    The comment is read before anything the run leaves is written -- a park
    for a timeout or a missing verdict as much as the record of a verdict --
    for the reason `review_comment` gives. What the comment changed is carried
    onto that state first, and a record the verdict stands on moved there
    (`review_comment._records_stand`) marks the verdict as one of a subject that
    no longer stands. A comment that will not read or parse ends the tick the
    same way.
    """
    if reviewer_run.agent_result.unaccounted:
        return None

    if _guards._paused_during_agent_run(gh, issue):
        return None

    # Ahead of the timeout and the verdict: a killed reviewer's empty output would read as a crash.
    if _guards._ignore_if_interrupted(issue, reviewer_run.agent_result):
        return None
    reread = _review_comment._records_stand(
        gh, issue, state, reviewer_run.resolved_over, persisted=True,
    )
    if reread is None:
        return None
    return replace(reviewer_run, subject_moved=not reread.stood, resolved_over=reread.read)


def _review_prompt(
    spec: config.RepoSpec,
    state: PinnedState,
    delivered: _delivery_records.IssuePromptDelivery,
    handover: _review_comment._ResolvedSubject,
) -> str:
    """The prompt one round's reviewer is handed, over the subject and evidence the round resolved."""
    dev_backend = _dev_session_read._read_dev_session(state).backend
    return _review_prompts._build_review_prompt(
        spec, delivered.issue_text, delivered.rendered_text, config.default_repo_specs(),
        _review_prompts.ReviewHandover(
            dev_backend=dev_backend, subject=handover.subject, evidence=handover.evidence,
        ),
    )


def _settles_what_bought_the_round(
    state: PinnedState,
    parked: _AwaitingValidation | None,
    reviewer_run: _ReviewerRun,
) -> None:
    """Record the reply that bought this round, now that the round has run.

    A launch the run circuit turned away records nothing. What is recorded is
    THIS round's own snapshot rather than the batch the park froze. A round a
    deferral stood down for is discharged and records no reply.
    """
    owed = state.get(_pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND)
    if not reviewer_run.agent_result.invoked:
        return
    _state._discharges_the_owed_round(state)
    if parked is not None or owed == _state._ROUND_BOUGHT_BY_A_REPLY:
        _delivery_settlement.settle(reviewer_run.delivery, state)


def _dispatch_reviewer_result(
    gh: GitHubClient,
    spec: config.RepoSpec,
    issue: Issue,
    state: PinnedState,
    reviewer_run: _ReviewerRun,
) -> None:
    """Route a finished reviewer run and enrich failed-run parks with context.

    A timeout and a provider stop return before any VERDICT is read or
    `review_verdict` emitted, whether or not the park each attempts lands
    (`review_writes.parks_the_return`).
    """
    review = reviewer_run.agent_result
    pr_num = _guards._safe_int(reviewer_run.pr_number)
    if review.timed_out:
        _review_writes.parks_the_return(gh, issue, state, reviewer_run, (
            _state._REASON_REVIEWER_TIMEOUT,
            lambda: _guards._park_awaiting_human(
                gh, issue, state,
                f"{config.HITL_MENTIONS} reviewer timed out after "
                f"{config.REVIEW_TIMEOUT}s; manual intervention needed.",
                reason=_state._REASON_REVIEWER_TIMEOUT,
                agent_role="reviewer",
                session_id=review.session_id,
                review_round=reviewer_run.round_n,
                retry_count=_guards._safe_int(state.get(_pinned_keys.RETRY_COUNT)),
                pr_number=pr_num,
                bounded=True,
            ),
        ))
        return

    if _provider_stops.parks_a_provider_stop(gh, issue, state, reviewer_run):
        return

    verdict, body = _completion_verdicts._parse_review_verdict(
        review.last_message,
    )
    gh.emit_event(
        "review_verdict",
        issue_number=issue.number,
        stage="validating",
        verdict=verdict,
        review_round=reviewer_run.round_n,
        pr_number=pr_num,
        session_id=review.session_id,
    )

    if verdict == "unknown":
        _requested_changes._park_reviewer_no_verdict(gh, issue, state, reviewer_run)
        return

    _review_disposition.disposes_of_the_verdict(
        gh, spec, issue, state, _ReviewerDecision(reviewer_run, verdict, body),
    )
