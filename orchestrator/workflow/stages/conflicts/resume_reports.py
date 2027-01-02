# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The developer report a resume under this stage hands back, carried into the report transaction.

A body edit's resume, and the reply that answers a park over a report still owed,
share one disposition (`_disposes`), named with this stage's route on the review
stages' own (`validating/drift_outcomes.py`). The report is recorded before the
size gate reads the candidate, and is bound only behind the write of what the run
came to, a counted round included. The contract and its crash windows are in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`
("Content updates onto the pull request this stage already has").
"""
from __future__ import annotations

from orchestrator.git.verification import probes as _verification_probes
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import captured_report as _captured_report, parks as _dev_parks
from orchestrator.workflow.engine import (
    guards as _guards,
    report_delivery as _report_delivery,
    report_delivery_state as _delivery_state,
    report_record_state as _record_state,
    report_records as _records,
)
from orchestrator.workflow.stages.conflicts import (
    models as _models,
    outcomes as _outcomes,
    resume_records as _resume_records,
    transitions as _transitions,
)
from orchestrator.workflow.stages.implementing import late_publication_state as _late_publication_state
from orchestrator.workflow.stages.validating import (
    drift_outcomes as _drift_outcomes,
    drift_reports as _drift_reports,
    models as _validating_models,
    report_hold as _report_hold,
    report_settlement as _report_settlement,
    state as _validating_state,
)
from orchestrator.workflow.state import WorkflowLabel

_DRIFT_RESOLVED = "drift_resolved"


def _answers_the_reply(
    ctx: _models._ConflictContext,
    run: _models._ConflictResumeRun,
    before_sha: str,
    lease: str,
) -> None:
    """Finish a report-owed park with the reply's run, as the body edit's resume would have.

    A launch that never started parks nothing over the park this issue is
    already waiting under.
    """
    if _guards._ignore_if_never_invoked(ctx.issue, run.dev_result):
        return
    _disposes(ctx, run, before_sha, run.delivered.requirements_revision, lease)


def _disposes(
    ctx: _models._ConflictContext,
    run: _models._ConflictResumeRun,
    before_sha: str,
    revision: str,
    lease: str,
) -> None:
    """Publish what a resume left under the report it wrote, and hand it on.

    `revision` is the requirements revision the run was handed, and `lease` the head the publication
    replaces: the head a body edit's resume began at, on a checkout not ahead
    of its remote, or the head the pull request stood on before a
    reply's run, behind the divergence guard. The size gate is handed it whatever
    the remote reads as afterwards (`dev_fix._replaced_head`).

    The head the run left is the one its own pending capture names, where one
    stands (`captured_report.pending_source`), and with no capture it is read
    once. Either way it travels to all three things that have to agree about
    it: the candidate the gate measures and pushes, the receipt a hold leaves
    for the tick that resumes behind it, and the SHA the round is counted
    under.

    Nothing is written here for a shutdown-killed run. A rebase the run left
    mid-flight stops the report and the push alike, and what the tick parks, if
    anything, is `outcomes._parks_an_unfinished_rebase`'s. A timed-out run is
    not asked about it: that parks as the session failure `/orchestrator continue`
    retries, which the unfinished rebase would refuse the command for.
    """
    if _guards._ignore_if_interrupted(ctx.issue, run.dev_result):
        return
    if not run.dev_result.timed_out and _outcomes._parks_an_unfinished_rebase(
        ctx, run, _guards._ParkedRun(run.dev_result, _guards._ROUTE_DEV_DRIFT_RESUME, before_sha=before_sha),
    ):
        return
    after_sha = _captured_report.pending_source(ctx.state, run.dev_result) or _verification_probes._head_sha(
        run.worktree,
    )
    if _drift_reports._reports(run.dev_result) and _refuses_the_report(ctx, run, before_sha, after_sha):
        return
    pr_number = ctx.state.get(_pinned_keys.PR_NUMBER)
    _resume_records._stages_the_candidate(ctx.state, lease, after_sha, pr_number)
    alone = _resume_records._saved_by_a_report_alone(ctx.state, lease, after_sha, pr_number)
    outcome = _drift_outcomes._post_user_content_change_result(
        ctx.gh, ctx.spec, ctx.issue, ctx.state,
        _validating_models._DevFixRun(
            run.worktree, run.dev_result, before_sha,
            after_sha=after_sha,
            published_head=lease,
            spends=_transitions._settles_the_held_round(_DRIFT_RESOLVED, after_sha),
            handed=_records.HandedRun(
                WorkflowLabel.RESOLVING_CONFLICT, revision,
                retires=alone,
            ),
        ),
    )
    if outcome == _validating_state._OUTCOME_PUSHED:
        _transitions._hand_resolved_round_to_validating(
            ctx, int(ctx.state.get(_pinned_keys.CONFLICT_ROUND) or 0), pr_number,
            outcome=_DRIFT_RESOLVED,
            sha=after_sha,
        )
        label = WorkflowLabel.VALIDATING
    else:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        label = WorkflowLabel.RESOLVING_CONFLICT
    # Bound only once the round and its write are behind it, so no tick finds
    # a settled report beside a round nothing has counted.
    if outcome in _validating_state._REPORTING_OUTCOMES:
        _report_settlement._settles_the_report(
            ctx.gh, ctx.spec, ctx.issue, ctx.state, label,
        )


def _refuses_the_report(
    ctx: _models._ConflictContext,
    run: _models._ConflictResumeRun,
    before_sha: str,
    after_sha: str,
) -> bool:
    """Park a report no record may hold; True where it parked or held.

    A run that left a tool step running did not finish, whatever its last
    message says, so its report describes work still in flight.
    A run with no pending capture whose head nobody could read is refused by the
    record's own owner (`resume_records._refuses_an_unread_head`).
    """
    if run.dev_result.unfinished_steps:
        _dev_parks._on_question(ctx.gh, ctx.issue, ctx.state, _guards._ParkedRun(
            run.dev_result, _guards._ROUTE_DEV_DRIFT_RESUME, before_sha=before_sha,
        ))
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return True
    return _resume_records._refuses_an_unread_head(ctx, after_sha, run.dev_result)


def _holds_the_saved_report(ctx: _models._ConflictContext) -> bool:
    """Settle a saved report of the head the pull request carries; True where it holds the tick.

    Asked behind the body edit, whose resume may replace that report.

    Two reports are left to the roads that already own them. One this issue
    is parked for (`report_undeliverable`) is the reply's to replace. One
    whose record names another commit than the code-publication receipt would
    only be refused here, which would turn whatever park stands -- a timeout a
    `/orchestrator continue` retries -- into the report's; the hold ahead of
    the rebase refuses it already, and a reply's run may replace it.
    """
    if ctx.state.get(_pinned_keys.PARK_REASON) == _report_delivery.UNDELIVERABLE_REPORT:
        return False
    recorded = _resume_records._read_candidate(ctx.state)
    published = _late_publication_state._published_commit(ctx.state)
    if recorded is not None and recorded[1] != published:
        return False
    return _holds_the_rewrite(ctx)


def _holds_the_rewrite(ctx: _models._ConflictContext) -> bool:
    """Settle a report this issue recorded before anything rewrites the head it is about; True where it is still owed.

    One a later tick may settle is held silently; one no tick can is parked for
    a human. Committed work whose report nobody recorded is the recovered
    push's to refuse (`recovery_guards._parked_undescribed_push`).
    """
    recorded = _delivery_state.carries_delivered_report(
        ctx.state,
    ) or _record_state.carries_pending_report(ctx.state)
    if not recorded:
        return False
    return _resume_records._refuses_another_head(
        ctx, _late_publication_state._published_commit(ctx.state),
    ) or _report_hold._owed_report_holds(
        ctx.gh, ctx.spec, ctx.issue, ctx.state, WorkflowLabel.RESOLVING_CONFLICT,
    )
