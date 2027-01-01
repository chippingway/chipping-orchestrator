# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether an approval relies on verification evidence that passed and is current.

What an approval relies on is what its own record says. The approval proved
is the one the pinned comment has waiting, and only where that is the one the
run returned -- of its round and subject, the same verdict the arc retires
(`handoff._Held`) -- and the claim proved is the one that record names, never
one handed in beside it: any other would carry the approval on evidence it
was never persisted relying on, or on evidence where it recorded none.

The claim's own `passed` and `covers` are the verdict's copy of what the
evidence said when the reviewer returned, and a copy is never what an approval
rests on: they refuse the approval early where they already say no, and
otherwise the evidence answers for itself (`approved_evidence.refusal`). What
that proof takes, and what a refusal or an unread proof leaves of the record, is
in `docs/state-machine.md#pinned-state` ("Pinned state", under its returned
reviewer verdict).
"""
from __future__ import annotations

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import (
    review_verdict_records as _verdict_records,
    verification_records as _evidence_records,
)
from orchestrator.workflow.stages.validating import (
    approval as _approval,
    approved_evidence as _approved_evidence,
    handoff as _handoff,
    models as _models,
    review_comment as _review_comment,
)

# True of every approval recorded with no claim: the waiting record keeps no copy of why it earned none.
_NO_EVIDENCE = "nothing it declared earned verification evidence"

_RECORDS_MOVED = "the records on the pinned comment moved while it was proved"

_NOT_WAITING = "the pinned comment has no approval of its round and subject waiting"


def approves(gate, run: _models._ReviewerRun) -> str | None:
    """Hand the approval `run` returned to the arc where the evidence it records proves valid; why not where not.

    As `approval_refusal` answers: "" where the approval arc took it, over
    the gate built on `run`'s checkout, None where the proof could not be
    read, and otherwise the refusal. The
    proof's last reading carried whatever the comment changed onto the state
    in hand, which stages nothing of its own here, so the arc is measured from
    that state: measured from an older reading, a move that reading carried
    would read as this tick's own.
    """
    refusal = approval_refusal(gate.gh, gate.spec, gate.issue, gate.state, run)
    if refusal == "":
        branch = _naming._resolve_branch_name(gate.state, gate.spec, gate.issue.number)
        _approval._finalize_validating_approval(gate, run.measured_over(gate.state.state_data), branch)
    return refusal


def approval_refusal(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _models._ReviewerRun,
) -> str | None:
    """Why the approval `run` returned may not be acted on; "" where it may, None to hold.

    Where no approval of `run`'s round and subject waits, there is nothing to prove, and the
    refusal says so. `state` is the pinned comment as the caller last read or wrote it, with
    nothing staged beside it.
    """
    waiting = _handoff._Held.of_the_approval(state, run).verdict
    refusal = _recorded_refusal(waiting)
    if refusal:
        return refusal
    refusal = _approved_evidence.refusal(gh, spec, issue, state, waiting.evidence)
    return _held_to_the_comment(gh, issue, state) if refusal == "" else refusal


def _held_to_the_comment(gh: GitHubClient, issue: Issue, state: PinnedState) -> str | None:
    """"" where the comment still carries the records named below as they were proved over, else why not; None unread.

    Whatever the comment changed while the proof and the artifact's reread ran is
    carried onto the state in hand (`review_comment._records_stand`); report,
    pull-request, verdict, or evidence records among it refuse the approval.
    """
    read = dict(state.state_data)
    reread = _review_comment._records_stand(gh, issue, state, read, persisted=True)
    if reread is None:
        return None
    if reread.stood and not _review_comment._moved(reread.read, read, _evidence_records.EVIDENCE_RECORDS):
        return ""
    return f"{_approved_evidence.MOVED}: {_RECORDS_MOVED}"


def _recorded_refusal(waiting: _verdict_records.ReturnedVerdict | None) -> str:
    """Why the waiting record alone -- before anything is read -- refuses the approval, or ""."""
    if waiting is None:
        return _NOT_WAITING
    claim = waiting.evidence
    if claim is None:
        return _NO_EVIDENCE
    if not claim.passed:
        return _approved_evidence.FAILED
    if not claim.covers:
        return _approved_evidence.uncovered()
    return ""
