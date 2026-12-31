# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The workflow verification evidence a reviewer is handed beside its subject.

Only evidence recorded as current, answering for exactly that subject, and proved
current again is handed over: a reviewer could otherwise reuse it for a subject it
never covered. Anything short of that hands no evidence. A reading nobody could take
is no reason to hold the round: a reviewer handed nothing to reuse can still run the
verification itself. What the prompt quotes and teaches is in
`docs/workflow.md#reviewer-verification-contract-in-reviewer-prompts`.
"""
from __future__ import annotations

import logging
from typing import Any

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pull_request_reports import ReportPresence
from orchestrator.workflow.engine import (
    review_evidence_prompts as _evidence_prompts,
    review_subjects as _review_subjects,
    verification_current as _current,
    verification_proof as _proof,
    verification_records as _records,
    verification_settlement_state as _settlement,
)

log = logging.getLogger("orchestrator.workflow")


def handed_evidence(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    subject: _review_subjects.ReviewSubject,
) -> _evidence_prompts.HandedEvidence | None:
    """The current evidence a reviewer of `subject` is handed, or None for none.

    Every None is logged with why, so an operator can tell a reviewer that
    ran the verification itself for want of evidence from one handed nothing
    because the evidence moved -- and either from a reading nobody could take.
    """
    current = _settlement.read_current_evidence(state)
    if current is None:
        return _hands_none(issue, _no_current_record(state))
    if current.binding.target.subject != subject.recorded():
        return _hands_none(issue, "the current evidence answers for another subject than the one handed")
    proved = _proof.current_evidence_verdict(_proof.ProofReading(gh, spec, issue, state))
    if not proved.proved:
        return _hands_none(issue, proved.refusal)
    presence, found = gh.reread_verification_artifact(proved.pull_request, current.comment_id)
    refusal = _prompt_read_refusal(presence, found, current)
    if refusal:
        return _hands_none(issue, refusal)
    return _evidence_prompts.HandedEvidence(current, found)


def _no_current_record(state: PinnedState) -> str:
    """Why no current record was read: none recorded, or one that will not read."""
    if state.get(_records.CURRENT_EVIDENCE) is None:
        return "this issue records no current verification evidence"
    return "the current verification evidence recorded on the pinned comment will not read"


def _prompt_read_refusal(
    presence: ReportPresence, found: Any, current: _records.CurrentEvidence,
) -> str:
    """Why the artifact read for the prompt cannot be quoted, or "".

    An edit landing since the proof read it could otherwise put words the
    evidence never carried under the revision the reviewer is told to reuse. A
    thread nobody could read is told apart from an artifact deleted or
    edited since the proof read it, as the proof's own reading tells them.
    """
    if presence is ReportPresence.UNCONFIRMED:
        return "the artifact could not be re-read for the prompt"
    if presence is not ReportPresence.PRESENT or not _current._is_the_settled_artifact(found, current):
        return "the artifact re-read for the prompt is gone or no longer the one that settled"
    return ""


def _hands_none(issue: Issue, why: str) -> None:
    """Log why a reviewer of `issue` is handed no verification evidence."""
    log.info("issue=#%d hands its reviewer no verification evidence: %s", issue.number, why)
