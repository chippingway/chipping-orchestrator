# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The dev run, and everything a finished run leaves behind.

Everything here that comes off the issue thread comes off the SCAN's one read of it, save the bound a second
read may set on the shared cursor (`thread_delivery.known_through_both`). What a delivered round hands the
settlement is the batch it was handed JOINED with the whole fresh rescan, the bare commands a parked continue
filters out of that fresh feedback (`continue_command._carried_fresh_feedback`) included; a run that finished on
a report freezes those pairs onto its record instead. The order a finished run is answered in is in
`docs/state-machine.md#_handle_fixing-label-workflowfixing`.
"""
from __future__ import annotations

from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import naming as _naming
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import (
    completion_roads as _completion_roads,
    resume as _dev_resume,
    resume_request as _dev_resume_request,
    worktree as _dev_worktree,
)
from orchestrator.workflow.engine import (
    comments as _comments,
    conversation_prompts as _conversation_prompts,
    delivery_settlement as _delivery_settlement,
    guards as _guards,
    messages as _messages,
    report_delivery as _report_delivery,
    report_outcomes as _report_outcomes,
    usage as _usage,
)
from orchestrator.workflow.stages.fixing import (
    bookmarks as _bookmarks,
    continue_command as _continue_command,
    feedback as _feedback,
    models as _models,
    report_recovery as _report_recovery,
    reporting as _reporting,
    requirements as _requirements,
    roads as _roads,
)
from orchestrator.workflow.stages.implementing import late_gate_models as _late_gate_models
from orchestrator.workflow.stages.validating import (
    fix_disposition as _fix_disposition,
    models as _validating_models,
    stranded as _stranded,
)
from orchestrator.workflow.state import WorkflowLabel


def _spends_fix_round(state, pending_fix_at_was_set: bool):
    """What a round closes for its route, frozen for the gate's write or the report's record.

    What `review_round` becomes is the route's own answer, read ONCE here and
    carried as a frozen pair from there. The in_review route (`pending_fix_at`
    set) RESETS it, so that `MAX_REVIEW_ROUNDS` does not trip early on an issue
    passing back through review after a human PR comment. The validating route
    BUMPS it, since a requested change continues the same review cycle. Why
    it is read once is in `validating/rounds`.
    """
    return _late_gate_models._Spends(fields=(
        *_bookmarks._cleared_pending_fix_bookmarks(),
        (
            _pinned_keys.REVIEW_ROUND,
            0 if pending_fix_at_was_set
            else int(state.get(_pinned_keys.REVIEW_ROUND) or 0) + 1,
        ),
    ))


def _run_fixing_resume(
    ctx: _models._FixingContext,
    followup: str,
    delivered: _models._FixingFeedback,
    owed: _late_gate_models._Spends,
    findings=None,
) -> _models._FixingResumeRun:
    """Ensure the worktree, resume the locked dev session over `followup`,
    fingerprint the requirements it is handed, and read HEAD before/after.

    `findings` is what the followup delivers of a reviewer's
    change request -- a replay's anchored post -- which the road asks the
    developer to score, and None for any other followup.
    """
    wt = _dev_worktree._ensure_resume_worktree(ctx.spec, ctx.issue, ctx.state)
    checkout = _completion_roads.RoadCheckout(
        wt,
        _naming._resolve_branch_name(ctx.state, ctx.spec, ctx.issue.number),
        _verification_probes._head_sha(wt),
    )
    read = delivered.requirements
    wt, dev_result, paused = _dev_resume._resume_dev_with_text(_dev_resume_request._DevResumeRequest(
        ctx.gh, ctx.spec, ctx.issue, ctx.state, followup,
        resume_context=_requirements.resume_context(read, delivered.issue_thread_ids, ctx.state),
        delivery=read.conversation(excluding=delivered.issue_thread_ids),
        completion=_roads.road(ctx, delivered, checkout, read.requirements_revision, owed),
        findings=findings,
    ))
    ctx.state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())
    ctx.state.set(_pinned_keys.USER_CONTENT_HASH, read.requirements_revision)
    return _models._FixingResumeRun(
        worktree=wt,
        dev_result=dev_result,
        paused=paused,
        before_sha=checkout.before_sha,
        after_sha=_verification_probes._head_sha(wt),
        reported=_report_outcomes._finished_on_a_report(dev_result),
        requirements_revision=read.requirements_revision,
    )


def _fixing_ack_fast_path(
    ctx: _models._FixingContext,
    run: _models._FixingResumeRun,
    *,
    routed: bool,
) -> bool:
    """In_review-route ACK fast path. Returns True (and relabels to
    `in_review`) when the dev's no-commit reply carried an explicit
    `ACK: <reason>` marker vouching that the PR feedback needs no actionable
    change; False to fall through to the report-aware disposition.

    Declined for a run that timed out, an issue that OWES a report, and a branch
    not PROVED to be carrying nothing unpublished. An unread HEAD declines like
    a moved one: the ack vouches for the feedback alone, and a probe that failed
    answers the same for a checkout that committed and one that did not.
    """
    if not routed or run.dev_result.timed_out:
        return False
    if _report_delivery.owes_a_report(ctx.state):
        return False
    if not run.after_sha or run.after_sha != run.before_sha:
        return False
    ack_reason = _messages._drift_ack_reason(run.dev_result.last_message or "")
    if not ack_reason or not _stranded._stranded_evidence(
        ctx.spec, run.worktree, ctx.state, ctx.issue,
    ).settled:
        return False
    _bookmarks._clear_pending_fix_bookmarks(ctx.state)
    quoted = _messages._as_blockquote(ack_reason)
    _comments._post_issue_comment(
        ctx.gh, ctx.issue, ctx.state,
        ":speech_balloon: dev session reports the PR feedback needs "
        f"no change:\n\n{quoted}\n\nReturning to `in_review`.",
    )
    # The session is alive and producing a coherent ack, so reset the
    # silent-park streak (mirrors the drift-ack handling).
    ctx.state.set("silent_park_count", 0)
    ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.IN_REVIEW)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)
    return True


def _records_the_report_it_owes(
    ctx: _models._FixingContext,
    run: _models._FixingResumeRun,
    consumed: tuple,
    owed,
) -> bool:
    """Hold this round to the report contract, and record the report it wrote.

    True is a tick this call ended. A run whose head reads as unmoved, or did
    not read after it, owes a report only where it wrote one, whatever was
    stranded on the branch before it. A run that timed out or left steps
    unfinished is not held here, since its own park is one a later tick or a
    continue retries.
    """
    if run.dev_result.timed_out or run.dev_result.unfinished_steps:
        return False
    if not run.reported and (
        not run.after_sha or run.after_sha == run.before_sha
    ):
        return False
    return _reporting._recording_stops_the_tick(ctx, run, consumed, owed)


def _finishes_the_run(
    ctx: _models._FixingContext,
    run: _models._FixingResumeRun,
    consumed: tuple,
    owed: _late_gate_models._Spends,
    *,
    routed: bool,
) -> None:
    """Hold, record, and dispose of a finished run whose prompt reached an agent.

    `consumed` is the pairs a reporting run's record freezes, and `routed` the
    in_review route, the only one the ACK fast path answers. A reply this round
    may act on no half of is held ahead of every other road, in a write that
    also carries the input a non-reporting run settled: its park would otherwise
    stand over that input still reading as unread.
    """
    if _reporting._holds_for_a_human(ctx, run):
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return
    if _records_the_report_it_owes(ctx, run, consumed, owed):
        return
    if _fixing_ack_fast_path(ctx, run, routed=routed):
        return
    _disposes(ctx, run, owed)


def _resume_fixing_and_dispatch_result(
    ctx: _models._FixingContext,
    feedback: _models._FixingFeedback,
    replay_batch: _models._FixingFeedback | None,
) -> None:
    """Resume the locked dev session over the unread feedback, or over the batch a
    `/orchestrator continue` hands it, and finish what came back
    (`_finishes_the_run`).
    """
    pending_fix_at_was_set = ctx.state.get(_pinned_keys.PENDING_FIX_AT) is not None

    delivered = (
        feedback if replay_batch is None else replay_batch.merged_with(feedback)
    )

    owed = _spends_fix_round(ctx.state, pending_fix_at_was_set)
    run = _run_fixing_resume(
        ctx,
        _conversation_prompts._build_pr_comment_followup(
            (feedback if replay_batch is None else replay_batch).all_items,
        ),
        # The batch a `/orchestrator continue` hands over carries no thread of
        # its own.
        delivered,
        owed,
        # A replay's anchored post delivers the reviewer's findings again.
        None if replay_batch is None else _continue_command._replayed_findings(ctx.state, replay_batch),
    )

    # Nothing settles, so the feedback still reads as unread, and that has to
    # hold for a kill that left a commit too, which a later push or bounce may fail to publish.
    if (
        _guards._ignore_if_interrupted(ctx.issue, run.dev_result)
        or _guards._ignore_if_never_invoked(ctx.issue, run.dev_result)
        or run.paused
    ):
        return

    # Ahead of the disposition, whose own writes a crash can follow. A run with
    # steps unfinished settles nothing, so its review context stays unread.
    consumed = ()
    if run.reported:
        consumed = _delivery_settlement.consumed_pairs(_feedback._consumed_delivery(ctx.state, delivered), ctx.state)
    elif not run.dev_result.unfinished_steps:
        _feedback._settle_consumed_feedback(ctx.state, delivered)
    _finishes_the_run(ctx, run, consumed, owed, routed=pending_fix_at_was_set)


def _disposes(
    ctx: _models._FixingContext, run: _models._FixingResumeRun, owed,
) -> None:
    """Publish what this run left, and close the round on what was published.

    A reporting round is not closed ahead of its publication (`reporting`).
    """
    # Off the pinned comment rather than this run, so a debt an earlier tick
    # left is this round's too.
    owes = _report_delivery.owes_a_report(ctx.state)

    placed = _reporting._is_report_only(ctx, run) if run.reported else False
    if placed is None:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return
    if placed:
        _reporting._finishes_a_reported_round(ctx, owed, run.after_sha or "")
        return

    if run.reported and _report_recovery._releases_a_round_nothing_can_publish(
        ctx, run.worktree,
    ):
        return

    pushed = _fix_disposition._handle_dev_fix_result(
        ctx.gh, ctx.spec, ctx.issue, ctx.state,
        _validating_models._DevFixRun(
            run.worktree, run.dev_result, run.before_sha or "", after_sha=run.after_sha,
            spends=_late_gate_models._SPENDS_NOTHING if owes else owed,
        ),
    )

    if not pushed:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return

    if owes:
        _reporting._finishes_a_reported_round(ctx, owed, run.after_sha or "")
        return

    # The gate closes these beside its receipt, a write it makes only where the
    # comment does not settle this commit yet. The frozen values apply twice safely.
    _late_gate_models._spend(ctx.state, owed)
    ctx.state.set("pre_implement_sha", None)
    ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.VALIDATING)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)
