# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The last answer a tick can reach: whether to tell a human the PR is ready.

Nothing here rebases or resolves an unmergeable PR: a park for a human is asked
for over it, on the conditions `_handle_mergeable_gate` states. A mergeable one may
earn a ping over its head, which takes the readiness proof at the ping itself.

What qualifies a head, what the proof reads, and how a refusal differs from a
reading nobody could take are in
`docs/state-machine.md#_handle_in_review-label-in_review` ("The readiness proof
at the ping").
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from functools import partial

from orchestrator import config
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    guards as _guards,
    report_commits as _commits,
    report_evidence_models as _evidence_models,
    terminal_reading as _terminal_reading,
    verification_proof as _proof,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.stages.in_review import (
    completion as _completion,
    models as _models,
    ready_ping as _ready_ping,
    watermarks as _watermarks,
)
from orchestrator.workflow.stages.validating import (
    approved_evidence as _approved_evidence,
    review_comment as _review_comment,
    review_coverage as _review_coverage,
)

log = logging.getLogger("orchestrator.workflow")

_UNREAD_PROOF = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.HOLD,
    "a reading the readiness proof rests on raised rather than answering",
)

_ANOTHER_HEAD = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.DEFER,
    "the current evidence answers for another head than the one the ping would name",
)

_UNREAD_ARTIFACT = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.HOLD,
    "the current evidence's artifact could not be re-read for what it passed",
)

_UNREAD_LAST = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.HOLD,
    "the evidence, report, issue, or pull request read last before the ping could not be read",
)

_MOVED_LAST = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.DEFER,
    "the approval no longer holds over the evidence, report, requirements, or head read last before the ping",
)

_OPEN = "open"

_ENDED_LAST = _evidence_models.ReportEvidence(
    _evidence_models.ReportEvidenceVerdict.ENDED,
    "the pull request read last before the ping has merged or closed",
)

# The docs verdicts a final-docs pass stamps on the head it checked.
_DOCS_VERDICTS = frozenset(("updated", "no_change"))

# What the unmergeable park is decided on beside
# `review_comment._IN_HAND_RECORDS`: a final docs pass's completion.
_PARKED_OVER = (_pinned_keys.DOCS_FINAL_PROVENANCE,)

# The park's write, decided on every record the park was held to ahead of its
# notice, so one moved while the notice and the carry were asked refuses it with
# nothing put back.
_PARKING = _commits.ReportWrite(
    owned=frozenset(),
    decided_on=frozenset((*_review_comment._IN_HAND_RECORDS, *_PARKED_OVER)),
)


def _head_is_approved(ctx: _models._InReviewContext, head_sha: str) -> bool:
    """True when `head_sha` is the head a final docs pass's completion names,
    earned the reviewer-approved final-docs handoff, or carries a real GitHub
    APPROVED review.

    GitHub is asked only when neither record already qualified the head, to avoid
    a redundant API call. None of the three says the head is ready, which is
    `_still_ready`'s to prove.
    """
    if _completion.qualifies(ctx.state, head_sha):
        return True
    documented = bool(head_sha) and ctx.state.get("docs_checked_sha") == head_sha
    if documented and ctx.state.get(_pinned_keys.DOCS_VERDICT) in _DOCS_VERDICTS:
        return True
    return ctx.gh.pr_is_approved(ctx.pr, head_sha=head_sha)


def _handle_mergeable_gate(ctx: _models._InReviewContext) -> None:
    """Ask for a park over an unmergeable PR, approved or not, or for a ping over a mergeable one.

    The ping is asked for over a head `_head_is_approved` qualifies, other than
    the one last recorded as pinged, with no standing CHANGES_REQUESTED on it. A
    mergeability GitHub does not answer ends the tick with neither. An unmergeable
    PR whose pinned records moved or will not read is not recorded as parked: the
    read ahead of the notice stops it with nothing said, the guarded write behind it
    with the notice already posted.
    """
    pr = ctx.pr
    pr_number = ctx.pr_number
    mergeable = ctx.gh.pr_is_mergeable(pr)
    if mergeable is None:
        return  # GitHub still computing, or unread; try next tick
    if not mergeable:
        # The mergeability request is time for the comment to move in, so no
        # notice is posted for a park its records would already refuse.
        if not _review_comment._records_in_hand(
            ctx.gh, ctx.issue, ctx.state, "park its pull request as unmergeable", _PARKED_OVER,
        ):
            return
        # Bounded, so a reply written since the feedback scan is not recorded as
        # read under the notice this park posts.
        _guards._park_awaiting_human(
            ctx.gh, ctx.issue, ctx.state,
            f"{config.HITL_MENTIONS} PR #{pr_number} is not mergeable "
            "(branch protection, conflicts, or out-of-date base); "
            "manual merge needed.",
            reason="unmergeable",
            keep_reason=True,
            bounded=True,
        )
        _watermarks._bump_in_review_watermarks(ctx)
        parking = _commits.ReportCommit(ctx.gh, ctx.issue, ctx.state)
        parking.lands(ctx.state, _PARKING)
        return
    head_sha = pr.head.sha
    if ctx.gh.pr_has_changes_requested(pr, head_sha=head_sha):
        return
    if not _head_is_approved(ctx, head_sha):
        return
    # Deliberately no `awaiting_human` and no `_bump_in_review_watermarks`: the
    # ping is not a park, and its hidden marker keeps the next scan from reading
    # it as feedback.
    if ctx.state.get("ready_ping_sha") != head_sha:
        _pings_ready(ctx, head_sha)


def _pings_ready(ctx: _models._InReviewContext, head_sha: str) -> None:
    """Ping a human that `head_sha` is ready, where the readiness proof still covers it.

    `ready_ping.recovers` is asked first, and a tick it answers takes no proof. On
    any other the proof comes before `ready_ping.publishes`: short of PROVED, nobody
    is pinged and nothing is written.
    """
    if _ready_ping.recovers(ctx, head_sha) or not _still_ready(ctx, head_sha):
        return
    _ready_ping.publishes(ctx, head_sha, partial(_still_ready, ctx, head_sha))


def _still_ready(ctx: _models._InReviewContext, head_sha: str) -> bool:
    """Whether everything the ping claims still stands, proved at the ping itself.

    Only PROVED answers True, and nothing is written either way. A refusal the
    proof demonstrates is logged apart from a pull request that ended and a
    reading nobody could take, one that raised among them.
    """
    try:
        readiness = _proves_ready(ctx, head_sha)
    except Exception:
        log.exception("issue=#%d a reading behind its ready ping raised", ctx.issue.number)
        readiness = _UNREAD_PROOF
    if readiness.proved:
        return True
    unread = readiness.holds or readiness.ended
    log.info(
        "issue=#%d %s its ready ping over %.8s: %s",
        ctx.issue.number, "holds" if unread else "withholds", head_sha, readiness.refusal,
    )
    return False


def _proves_ready(ctx: _models._InReviewContext, head_sha: str) -> _evidence_models.ReportEvidence:
    """Prove `head_sha` ready, and the approval holding last; PROVED or why not.

    The issue is read afresh for its requirements, since the one in hand was
    fetched before the feedback scan. A comment recording a final docs pass's
    completion is held to that completion's own proof, whichever route
    qualified the head (`completion.readiness_verdict`); every other is held to
    its current evidence (`_passes`).
    """
    issue = ctx.gh.get_issue(ctx.issue.number)
    reading = _proof.ProofReading(ctx.gh, ctx.spec, issue, ctx.state)
    evidence = None
    if _completion.recorded(ctx.state):
        proof = _completion.readiness_verdict(reading, head_sha)
        evidence = partial(_completion.evidence_stands, reading, proof.pull_request)
    else:
        proof = _passes(ctx, reading, head_sha)
    if not proof.proved:
        return proof
    return _holds_last(ctx, head_sha, evidence) or proof


def _passes(
    ctx: _models._InReviewContext, reading: _proof.ProofReading, head_sha: str,
) -> _evidence_models.ReportEvidence:
    """Prove the current evidence current and passing for `head_sha`; PROVED carries the pull request, or why not.

    Current is not passing: the artifact, re-read on the pull request the proof
    read, is held to `approved_evidence._artifact_refusal` behind it.
    """
    proof = _proof.current_evidence_verdict(reading)
    if not proof.proved:
        return proof
    current = _settlement.read_current_evidence(ctx.state)
    if current.binding.target.target_head != head_sha:
        return _ANOTHER_HEAD
    refused = _approved_evidence._artifact_refusal(ctx.gh, proof.pull_request, current)
    if refused is None:
        return _UNREAD_ARTIFACT
    if refused:
        return _evidence_models.ReportEvidence(_evidence_models.ReportEvidenceVerdict.DEFER, refused)
    return proof


def _holds_last(
    ctx: _models._InReviewContext,
    head_sha: str,
    evidence: Callable[[], bool | None] | None = None,
) -> _evidence_models.ReportEvidence | None:
    """Refuse or hold the ping on the final reading behind the proof's requests, or None.

    The approval first (`review_coverage._approval_holds`), over `evidence` in place
    of its own claim where one is handed. Then the pull request once more, for its
    state as well as its head.
    """
    holds = _review_coverage._approval_holds(ctx.gh, ctx.issue, ctx.state, head_sha, evidence)
    if holds is None:
        return _UNREAD_LAST
    if not holds:
        return _MOVED_LAST
    linked = _terminal_reading._linked_pull_request(
        ctx.gh, ctx.issue, ctx.state, "reading the pull request last before a ready ping",
    )
    if not linked.was_read:
        return _UNREAD_LAST
    if linked.state != _OPEN:
        return _ENDED_LAST
    return None if linked.head == head_sha else _MOVED_LAST
