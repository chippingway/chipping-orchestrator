# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Finish the captured fix a reviewer's change request handed its developer, as the round's own tick would have.

The capture is the direct round's: the run the handoff launched
(`review_handoffs`), whose request still stands handed beside it.

What is finished is the request the capture froze, read off the very reading
that admitted it: its frozen records -- the request as handed, the pull
request, and the feedback anchor -- read as they did at the launch, so the
request, its round, and its subject are the run's own. That record is no proof
its subject still stands, so the report and the evidence it names are read
again first (`_request_stands`).

The run is then disposed through the round's own finish
(`requested_changes._finish_requested_fix`), on a result rebuilt from the
capture. No developer or reviewer is launched and no run charged. What each reading
retires or holds, and what the finish writes, is in
`docs/state-machine.md#pinned-state` ("The captured-completion recovery").
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.github import pull_request_reports as _pr_reports
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    completion_checkpoint as _checkpoint,
    completion_effect as _effect,
    completion_records as _records,
    completion_recovery_models as _recovery_models,
    report_settled_reading as _settled_reading,
    report_settlement_state as _settlement,
    review_subjects as _review_subjects,
    review_verdict_records as _verdict_records,
)
from orchestrator.workflow.engine.completion_frozen_reads import evidence_unread, settled_report_reads
from orchestrator.workflow.stages.implementing import captured_completion as _captured_completion
from orchestrator.workflow.stages.validating import (
    models as _models,
    requested_changes as _requested_changes,
    review_claims as _claims,
    review_verdicts as _verdicts,
)

log = logging.getLogger("orchestrator.workflow")


def recovers(admitted: _recovery_models.AdmittedCompletion) -> bool:
    """Settle and dispose the admitted capture as the round's own tick would have; True, since this tick is its.

    Only a request that still reads as one handed, over a subject that still
    stands (`subject_stands`), is finished; every other answer ends the tick
    here as well, holding or retiring the capture.
    """
    handed = _verdicts.read_returned_verdict(admitted.state)
    if handed is None or handed.handed is None:
        log.warning(
            "issue=#%d carries a captured fix with no change request handed beside it; holding the "
            "tick with nothing written", admitted.issue.number,
        )
        return True
    if not subject_stands(admitted, handed):
        return True
    capture, state = admitted.capture, admitted.state
    rebuilt = _captured_completion.settled_run(admitted, "fix", " its reviewer's change request handed over")
    worktree = Path(capture.run.worktree)
    _requested_changes._finish_requested_fix(
        _models._RequestedChanges(
            admitted.gh, admitted.spec, admitted.issue, state,
            wt=worktree, round_n=handed.round_n, pr_number=state.get(_pinned_keys.PR_NUMBER), feedback=handed.feedback,
        ),
        _models._AwaitingDevAttempt(_models._DevFixRun(worktree, rebuilt, capture.run.before_sha), paused=False),
        handed,
    )
    return True


def subject_stands(
    admitted: _recovery_models.AdmittedCompletion, handed: _verdict_records.ReturnedVerdict | None = None,
) -> bool:
    """Whether the capture's reviewed subject still stands and the issue still reads as admitted; else the tick ends.

    `handed` is the request a direct round answers, whose subject the settled
    report has to be and whose evidence still settled (`_request_stands`);
    None is a parked round's resume, which froze the settled report and the
    evidence it was launched over, so its evidence has to read at all and its
    report be carried still where it settled. The issue is read again behind
    those reads (`_still_admitted`): a subject nobody could read, and an issue
    that moved, hold with nothing written. A subject proved moved has the
    capture's guarded invalidation asked for.
    """
    if handed is None:
        stands = None if evidence_unread(admitted.state) else _report_carried(admitted.gh, admitted.state)
    else:
        stands = _request_stands(admitted, handed)
    if stands is not None and not _still_admitted(admitted):
        stands = None
    if stands is None:
        log.warning(
            "issue=#%d could not establish that the subject its captured fix answers still stands, or the "
            "issue moved while it was read; holding the tick with nothing written", admitted.issue.number,
        )
        return False
    if stands:
        return True
    capture = admitted.capture
    retired = _checkpoint.retire(
        admitted.gh, admitted.issue, admitted.state, capture.invocation, _records.RetirementReason.INVALIDATED,
    )
    log.info(
        "issue=#%d the subject its captured fix answers has moved since the review; retiring the capture of "
        "agent invocation %d/%s came to %s",
        admitted.issue.number, capture.invocation.ordinal, capture.invocation.nonce, retired.status.value,
    )
    return False


def _request_stands(
    admitted: _recovery_models.AdmittedCompletion, handed: _verdict_records.ReturnedVerdict,
) -> bool | None:
    """Whether the report and the evidence `handed` was reviewed over still stand; None where nobody could read them.

    None too where that evidence is still owed. The reviewed head and
    requirements are not compared here: the run was asked to move the head, and
    the capture's own admission holds the pull request's head and the
    requirements. Damaged evidence is asked about ahead of its standing, since
    a standing read over damage is no proof either way.
    """
    reviewed = _review_subjects.ReviewSubject.identity_recorded_in(handed.subject)
    stands = _report_carried(admitted.gh, admitted.state, reviewed)
    if not stands or handed.evidence is None:
        return stands
    if evidence_unread(admitted.state):
        return None
    standing = _claims.claim_standing(admitted.state, handed.evidence)
    if standing is _claims.ClaimStanding.SETTLED:
        return True
    return None if standing is _claims.ClaimStanding.OWED else False


def _still_admitted(admitted: _recovery_models.AdmittedCompletion) -> bool:
    """Whether the issue, its checkout, and its pull request, read again, still admit the capture as they did."""
    return _effect.admitted_again(admitted).standing is _recovery_models.Standing.APPLICABLE


def _report_carried(gh: GitHubClient, state: PinnedState, reviewed: tuple | None = None) -> bool | None:
    """Whether the settled report is still carried where it settled -- and is the one `reviewed` names, if any.

    The settled pair is judged first, ahead of any comparison with the report
    reviewed: damage there (`completion_frozen_reads.settled_report_reads`)
    proves nothing -- None. So does a re-read that did not return. False is no
    report settled, another than `reviewed` names, or one that no longer reads
    there as it settled.
    """
    if not settled_report_reads(state):
        return None
    current = _settlement.read_current_report(state)
    if current is None:
        return False
    named = (current.subject.pr_number, current.report_revision, current.content_revision)
    if reviewed is not None and named != reviewed:
        return False
    presence = _settled_reading.carried_text(gh, state, current)[0]
    if presence is _pr_reports.ReportPresence.UNCONFIRMED:
        return None
    return presence is _pr_reports.ReportPresence.PRESENT
