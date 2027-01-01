# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether the verification evidence an approval rests on outlives a docs pass that changed nothing.

Which unchanged pass asks is `publication._route_documenting_no_change`'s to say.
Where one does, its approval's evidence may still answer. May, not does: the pass is
an agent run, long enough for a push, a configuration change, an issue edit, a
report edited at its location, or the artifact deleted or edited on the pull
request, and the opening's reading (`handoff._hands_back_what_validating_owes`)
saw none of it. So the current evidence is proved whole again before the
completion is handed the verdict.

What that proof reads, in which order, and what each answer leaves are in
`docs/state-machine.md#_handle_documenting-label-workflowdocumenting` ("`_handle_documenting`").
"""
from __future__ import annotations

import logging

from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    comments as _comments,
    report_commits as _commits,
    report_evidence_models as _evidence_models,
    review_verdict_records as _verdict_records,
    terminal_reading as _terminal_reading,
    verification_durable as _durable,
    verification_proof as _proof,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.stages.documenting import handoff as _handoff, models as _models
from orchestrator.workflow.stages.validating import (
    approved_evidence as _approved_evidence,
    review_coverage as _review_coverage,
    squash_evidence as _squash_evidence,
    state as _validating_state,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# Every record the proof reads off the pinned comment.
_READ = (
    *_durable._BOUND_RECORDS,
    _verdict_records.APPROVED_EVIDENCE,
    _pinned_keys.USER_CONTENT_HASH,
    _pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND,
    _validating_state._ROUND_BOUGHT_THROUGH,
    _comments._ORCH_COMMENT_IDS,
)

# The completion of a pass that changed nothing over evidence proved to still
# answer for its head: the final-docs completion, decided as well on every
# record that proof read.
UNCHANGED = _handoff._COMPLETION.deciding_on(*_READ)

# What a proof that refused lands beside what the tick staged: what
# `squash_evidence._invalidates` stages, decided on what the completion would
# have been.
_INVALIDATION = _commits.ReportWrite(
    owned=frozenset(_squash_evidence.INVALIDATES), decided_on=UNCHANGED.decided_on,
)

# What a proof nobody could take lands: nothing of its own, only what the tick staged.
_HELD = _commits.ReportWrite(owned=frozenset(), decided_on=UNCHANGED.decided_on)

# Why a pass is held over the completion's watermark walk that did not answer.
_UNWALKED = "the pull request's threads could not be read for the completion's watermark"

_UNREAD_PROOF = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.HOLD,
    "a reading the evidence proof rests on raised rather than answering",
)

_UNREAD_ISSUE = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.HOLD,
    "the issue could not be read again for its requirements",
)

_UNREAD_ARTIFACT = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.HOLD,
    "the current evidence's artifact could not be re-read for what it passed",
)

_UNREAD_LAST = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.HOLD,
    "the evidence, report, issue, or pull request read last before the completion could not be read",
)

_MOVED_LAST = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.DEFER,
    "the approval no longer holds over the evidence, report, requirements, or head read last before the completion",
)

_OPEN = "open"

_ENDED_LAST = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.ENDED,
    "the pull request read last before the completion has merged or closed",
)


def _retains(ctx: _models._DocumentingContext, checked: str) -> bool:
    """Whether the unchanged pass over `checked` may complete; False where this tick is already handled.

    The completion's watermark walk (`handoff._in_review_watermark`) is taken
    ahead of the proof, so none of the walk's requests comes behind the proof's
    own, and what it reached is staged only once the proof holds.

    True only over evidence proved to still answer for `checked`. A refusal, a
    record missing or that will not read included, stages the invalidation
    (`squash_evidence._invalidates`) and hands the issue back to `validating`,
    relabelling only behind a write that landed. A request nobody could answer,
    or a pull request merged or closed, holds instead.
    """
    try:
        walked = _handoff._in_review_watermark(ctx.gh, ctx.issue, ctx.state)
    except Exception:
        log.exception(
            "issue=#%d could not walk the pull request's threads behind its unchanged docs pass", ctx.issue.number,
        )
        _holds(ctx, checked, _UNWALKED)
        return False
    proof = _proved(ctx, checked)
    if proof.proved:
        if walked is not None:
            ctx.state.set(_pinned_keys.PR_LAST_COMMENT_ID, walked)
        return True
    if proof.holds or proof.ended:
        _holds(ctx, checked, proof.refusal)
        return False
    commit = _commits.ReportCommit(ctx.gh, ctx.issue, ctx.state)
    retired = _squash_evidence._invalidates(ctx.state)
    log.warning(
        "issue=#%d its verification evidence no longer answers for %s: %s; %s, retiring the approval it answers "
        "for, and handing the issue back to `%s` in place of the unchanged-doc handoff",
        ctx.issue.number, checked, proof.refusal,
        "invalidating it" if retired else "no record to invalidate or no room to", WorkflowLabel.VALIDATING,
    )
    if not _handoff._stops(ctx, commit.lands(ctx.state, _INVALIDATION), "relabelling"):
        ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.VALIDATING)
    return False


def _holds(ctx: _models._DocumentingContext, checked: str, refusal: str) -> None:
    """Hold the unchanged pass over `checked`: only what the tick staged is checkpointed."""
    log.info(
        "issue=#%d holds its unchanged docs pass over %s: %s; announcing, retiring, and relabelling nothing",
        ctx.issue.number, checked, refusal,
    )
    commit = _commits.ReportCommit(ctx.gh, ctx.issue, ctx.state)
    _handoff._stops(ctx, commit.lands(ctx.state, _HELD), "relabelling")


def _proved(ctx: _models._DocumentingContext, checked: str) -> _evidence_models.ReportEvidence:
    """The whole proof (`_whole_proof`), or a hold where one of its readings raised rather than answered.

    Raised past here instead, the run the pass finished would leave the tick
    unrecorded, any launch record of it standing.
    """
    try:
        return _whole_proof(ctx, checked)
    except Exception:
        log.exception("issue=#%d a reading behind its unchanged docs pass raised", ctx.issue.number)
        return _UNREAD_PROOF


def _whole_proof(ctx: _models._DocumentingContext, checked: str) -> _evidence_models.ReportEvidence:
    """The whole proof of the current evidence: PROVED, or the first answer short of it.

    The issue is read afresh, since the one in hand was fetched before the pass
    ran. Evidence proved current may be of a run that failed, so it is then held
    to what an approval may rest on (`approved_evidence._artifact_refusal`), and
    `_holds_last` has the last word.
    """
    try:
        issue = ctx.gh.get_issue(ctx.issue.number)
    except Exception:
        log.exception("issue=#%d could not be read again behind its unchanged docs pass", ctx.issue.number)
        return _UNREAD_ISSUE
    reading = _proof.ProofReading(ctx.gh, ctx.spec, issue, ctx.state)
    proof = _proof.current_evidence_verdict(reading)
    if not proof.proved:
        return proof
    refused = _approved_evidence._artifact_refusal(
        ctx.gh, proof.pull_request, _settlement.read_current_evidence(ctx.state),
    )
    if refused is None:
        return _UNREAD_ARTIFACT
    if refused:
        return _evidence_models.ReportEvidence(_evidence_models.ReportEvidenceVerdict.DEFER, refused)
    return _holds_last(ctx, checked) or proof


def _holds_last(ctx: _models._DocumentingContext, checked: str) -> _evidence_models.ReportEvidence | None:
    """Refuse or hold the completion on the final reading behind the proof's requests, or None.

    The approval first (`review_coverage._approval_holds`), then the pull request
    once more, for its state as well as its head.
    """
    holds = _review_coverage._approval_holds(ctx.gh, ctx.issue, ctx.state, checked)
    if holds is None:
        return _UNREAD_LAST
    if not holds:
        return _MOVED_LAST
    linked = _terminal_reading._linked_pull_request(
        ctx.gh, ctx.issue, ctx.state, "reading the pull request last behind an unchanged docs pass",
    )
    if not linked.was_read:
        return _UNREAD_LAST
    if linked.state != _OPEN:
        return _ENDED_LAST
    return None if linked.head == checked else _MOVED_LAST
