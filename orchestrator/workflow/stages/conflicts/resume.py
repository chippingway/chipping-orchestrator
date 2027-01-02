# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The dev resumes this stage takes: on a requirements edit, on a reply to a park, and over conflicted files.

An edit resumes on the drift prompt, quoted from one frozen read. A human reply
to a park resumes on what `_awaiting_human_followup` makes of it -- or, where
this issue owes a report, on that same drift prompt (`resume_reports`). The
conflict resolution's own prompt and outcome live beside the rebase that
produced the conflicted files.

Untrusted authors are dropped before any reply is acted on. The contract is in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`
("Content updates onto the pull request this stage already has").
"""
from __future__ import annotations

from orchestrator.git.verification import probes as _verification_probes
from orchestrator.git.worktrees import naming as _naming, paths as _worktree_paths
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.auto_rebase import state as _base_sync_state
from orchestrator.workflow.engine import (
    comments as _comments,
    delivery_settlement as _delivery_settlement,
    drift_delivery as _drift_delivery,
    guards as _guards,
    messages as _messages,
    park_watermarks as _park_watermarks,
    report_delivery as _report_delivery,
    usage as _usage,
)
from orchestrator.workflow.engine.delivery_records import IssuePromptDelivery
from orchestrator.workflow.engine.prompt_context import IssueRequirements
from orchestrator.workflow.engine.prompt_notes import _CONTINUE_RETRY_PROMPT, _FOREGROUND_ONLY_NOTE
from orchestrator.workflow.stages.conflicts import (
    guards as _conflict_guards,
    models as _models,
    outcomes as _outcomes,
    parks as _conflict_parks,
    resume_reports as _resume_reports,
)
from orchestrator.workflow.stages.implementing import (
    completion_roads as _completion_roads,
    drift_road as _drift_road,
    resume as _dev_resume,
    resume_batch as _resume_batch,
    resume_request as _dev_resume_request,
)
from orchestrator.workflow.state import WorkflowLabel


def _resume_on_user_content_change(
    ctx: _models._ConflictContext,
    pr_number,
) -> None:
    """Resume the dev session on the requirements a human edited under this stage.

    A refused launch, a shutdown interruption, and a run that held the tick return
    without writing pinned state behind the run, so a later tick re-detects the
    same edit, or decides the report that run's capture holds (`captured_drift`).

    The drift prompt quotes the issue thread and nothing else, so no
    PR-conversation, inline-review, or review-summary cursor moves here.
    """
    # Refused before a prompt is frozen, so a later tick re-detects the same edit.
    wt = _conflict_guards._ensure_conflict_worktree(ctx)
    before_sha = _verification_probes._head_sha(wt)
    if not before_sha:
        _conflict_parks._park_unreadable_head(ctx)
        return
    _comments._post_pr_comment(
        ctx.gh, int(pr_number), ctx.state,
        ":pencil2: issue body changed; resuming dev session.",
    )
    run = _run_drift_resume(ctx, before_sha)
    if _guards._ignore_if_never_invoked(ctx.issue, run.dev_result):
        return
    if _guards._ignore_if_interrupted(ctx.issue, run.dev_result):
        return
    if run.paused:
        return
    _settles_what_it_delivered(ctx, run)
    # The lease is the local head read before the run, which nothing here compares with the pull request's.
    _resume_reports._disposes(
        ctx, run, before_sha, run.delivered.requirements_revision, before_sha,
    )


def _run_drift_resume(
    ctx: _models._ConflictContext,
    lease: str,
    reply: _models._ParkedReply | None = None,
) -> _models._ConflictResumeRun:
    """Freeze what this edit's resume quotes, and run it on that text.

    The same frozen conversation re-grounds a fresh respawn, where a rotated,
    retired or poisoned session turns this resume into one.

    `reply` is the batch a reply to a report-owed park is resumed on. It was
    classified on an earlier read of the thread: what the prompt quotes, and
    which replies it quotes whole, is decided on the read frozen here
    (`prompt_context._delivered_thread`). The bare `/orchestrator continue`
    commands a retry consumed are left out of that read, and the neutral retry
    prompt leads the edit's own.

    `lease` is the head the publication behind the run hands the size gate,
    as the caller read it, and the head the drift road is frozen as starting on.
    """
    retried = None if reply is None else reply.retried
    answered = _drift_delivery._drift_resume_prompt(ctx.gh, ctx.issue, ctx.state, answering=retried)
    prompt = f"{_CONTINUE_RETRY_PROMPT}\n\n{answered.text}" if retried else answered.text
    consumed = ((_pinned_keys.LAST_ACTION_COMMENT_ID, reply.through),) if retried else ()
    return _run_conflict_resume(
        ctx, prompt,
        delivered=answered.delivery,
        completion=_drift_road.road(
            WorkflowLabel.RESOLVING_CONFLICT,
            ctx.state,
            _drift_road.DriftReading.settled_by(answered.delivery, ctx.state, consumed),
            _completion_roads.RoadCheckout(
                _worktree_paths._worktree_path(ctx.spec, ctx.issue.number),
                _naming._resolve_branch_name(ctx.state, ctx.spec, ctx.issue.number),
                lease,
            ),
            _drift_road.LEASED,
        ),
    )


def _settles_what_it_delivered(
    ctx: _models._ConflictContext, run: _models._ConflictResumeRun,
) -> None:
    """Stage the frozen prompt an edit's resume was given as read.

    Only where `resume_batch._counts_as_delivered` says so, which is asked of the
    RUN and not of what its disposition came to.
    Delivery says a developer was started on those words, never that anything
    about them is resolved.
    """
    if run.delivered is None:
        return
    if _resume_batch._counts_as_delivered(run.dev_result, run.paused):
        _delivery_settlement.settle(run.delivered, ctx.state)


def _resume_awaiting_human(
    ctx: _models._ConflictContext, conflict_round: int, pr,
) -> None:
    """Resume a parked rebase on a fresh human reply.

    Returns without writing pinned state when no reply has arrived yet, and
    behind a run that held the tick or that a shutdown cut short.

    The lease is the head the pull request stood on when this tick fetched it,
    never `before_sha`, which is the local checkout's.

    The resolution road moves the reply boundary over the batch before its
    run, since it quotes each nonempty reply in full, and stages them delivered once a launched run is
    back and did not hold the tick (`_ParkedReply.delivered_by`). The drift road marks the replies read by
    what its frozen read delivered, behind the same run. A retry's commands are spent ahead of either, as the
    controls they are.
    """
    reply = _awaiting_human_followup(ctx)
    if reply is None:
        return
    # Read before the run, since the resume clears the park the debt may be
    # standing as.
    owes = _report_delivery.owes_a_report(ctx.state)
    if reply.retried or not owes:
        ctx.state.set(_pinned_keys.LAST_ACTION_COMMENT_ID, reply.through)
    before_sha = _verification_probes._head_sha(
        _conflict_guards._ensure_conflict_worktree(ctx),
    )
    entered_head = pr.head.sha
    run = (
        _run_drift_resume(ctx, entered_head or "", reply) if owes
        else _run_conflict_resume(ctx, reply.followup, reply=reply)
    )
    if run.paused:
        return
    if run.delivered is not None:
        _settles_what_it_delivered(ctx, run)
        _resume_reports._answers_the_reply(ctx, run, before_sha, entered_head or "")
        return
    reply.delivered_by(run.dev_result, ctx.gh, ctx.issue, ctx.state)
    _outcomes._post_conflict_resolution_result(
        ctx, run, before_sha, conflict_round,
        force_with_lease=entered_head or None,
    )


def _awaiting_human_followup(
    ctx: _models._ConflictContext,
) -> _models._ParkedReply | None:
    """Build the dev-resume prompt for a parked rebase from the trusted human
    reply, or return ``None`` when the tick is handled without a resume.

    Returns ``None`` when no trusted reply has arrived yet (no state write) or
    the `/orchestrator continue` command is refused (refusal posted, state written). Otherwise
    returns the retry prompt, with the commands it consumed, or the joined
    reply text, each with the last comment of the batch and what a fresh spawn
    is re-grounded with.
    """
    # Only trusted comments are consumed, so an outsider reply trailing a trusted
    # one is left unconsumed. This orchestrator's own notices come out by the
    # ledger of ids it recorded posting.
    thread = IssueRequirements.read(ctx.issue, ctx.state)
    new_comments = thread.trusted_after(
        ctx.gh, ctx.issue, ctx.state.get(_pinned_keys.LAST_ACTION_COMMENT_ID),
    )
    if not new_comments:
        return None
    # Auto-rebase parks belong to the refresh retry-unpark, so the command is no
    # retry there and the batch goes to the resume below.
    continue_action = (
        "passthrough"
        if ctx.state.get(_pinned_keys.PARK_REASON) in _base_sync_state._AUTO_REBASE_PARK_REASONS
        else _messages._continue_command_action(new_comments, ctx.state.get(_pinned_keys.PARK_REASON))
    )
    if continue_action == "refuse":
        _park_watermarks._refuse_parked_continue(
            ctx.gh, ctx.issue, ctx.state, new_comments,
        )
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return None
    through = max(comment.id for comment in new_comments)
    if continue_action == "retry":
        retried = frozenset(comment.id for comment in new_comments)
        return _models._ParkedReply(
            f"{_CONTINUE_RETRY_PROMPT}\n\n{_FOREGROUND_ONLY_NOTE}",
            through,
            retried,
            thread.conversation(excluding=retried),
        )
    return _models._ParkedReply.quoting(new_comments, through, thread.conversation())


def _run_conflict_resume(
    ctx: _models._ConflictContext,
    followup: str,
    *,
    reply: _models._ParkedReply | None = None,
    delivered: IssuePromptDelivery | None = None,
    completion: _completion_roads.CompletionRoad | None = None,
) -> _models._ConflictResumeRun:
    """Resume the locked dev session over `followup` and stamp the agent action time.

    A parked reply carries the frozen conversation for a replacement session.
    An existing session answering the reply keeps its requirements revision
    because a locally ahead checkout can defer an edit to the issue.
    `delivered` is the record of the frozen drift prompt, carried back on the run for the
    road that settles it, and `completion` the drift road a caller froze over it
    -- none for the conflict resolution, whose outcome is no report and is
    never replayed.
    """
    wt, conflict_result, paused = _dev_resume._resume_dev_with_text(_dev_resume_request._DevResumeRequest(
        ctx.gh, ctx.spec, ctx.issue, ctx.state, followup,
        delivery=delivered,
        regrounding=reply.grounding if reply else None,
        completion=completion,
    ))
    ctx.state.set(_pinned_keys.LAST_AGENT_ACTION_AT, _usage._now_iso())
    return _models._ConflictResumeRun(
        worktree=wt, dev_result=conflict_result, paused=paused,
        delivered=delivered,
    )
