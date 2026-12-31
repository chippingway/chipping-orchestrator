# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The verification evidence an approval was proved over, and the two proofs asked of it.

`refusal` takes the whole proof of a claim's evidence, which needs the pull request
still standing on the head the evidence answers for. Past a squash that head is gone, so
`stands` holds the claim recorded beside the approved subject (`records`) to what that
proof asks of the evidence itself, its records and its artifact; the review, the report,
and the requirements are `review_coverage`'s. What the roads that ask it do on each
answer is in `docs/state-machine.md#pinned-state` ("Pinned state", under its review
subject).
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.pull_request_reports import ReportPresence
from orchestrator.workflow.engine import (
    verification_current as _current,
    verification_proof as _proof,
    verification_record_state as _record_state,
    verification_records as _records,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.stages.validating import review_claims as _claims, review_verdicts as _verdicts

log = logging.getLogger("orchestrator.workflow")

# The evidence claim the recorded approval rests on, beside the approved subject.
APPROVED_EVIDENCE = "review_approved_evidence"

FAILED = "a command its verification lists did not exit 0"

MOVED = "the evidence it relies on is no longer this issue's current evidence"

_UNCOVERED = (
    "its verification does not include, exactly as configured and exiting 0, "
    "every command `VERIFY_COMMANDS` requires"
)

_UNPUBLISHED = "its verification evidence could not be published on the pull request"

_ARTIFACT_MOVED = "its artifact is gone or no longer the one that settled"


def records(state: PinnedState, claim: _verdicts.EvidenceClaim | None) -> None:
    """Stage `claim` as the evidence the approval being recorded rests on, or the record null where it rests on none.

    Written null only where one is set, so an issue that never carried the key is
    not given it. The caller writes.
    """
    if claim is not None:
        state.set(APPROVED_EVIDENCE, claim.recorded())
    elif state.get(APPROVED_EVIDENCE) is not None:
        state.set(APPROVED_EVIDENCE, None)


def stands(gh: GitHubClient, state: PinnedState) -> bool | None:
    """Whether the evidence the recorded approval rests on still stands past the squash; None where unread.

    The records first (`_on_the_records`). Then its artifact, re-read at the comment it
    settled as on the pull request it was published on, which no rewrite
    moves: still the one that settled, passing, and carrying every configured
    command. No claim recorded -- absent or written null -- is an approval
    resting on no evidence, and a record that will not read names nothing
    anyone could hold the approval to: neither stands. A pull request or
    thread nobody could read is None.
    """
    current = _settlement.read_current_evidence(state)
    claim = _verdicts.EvidenceClaim.read(state.get(APPROVED_EVIDENCE))
    if claim is None or not _on_the_records(state, current, claim):
        return False
    pr_number = current.binding.target.publication.pr_number
    try:
        refused = _artifact_refusal(gh, gh.get_pr(pr_number), current)
    except Exception:
        log.exception("could not read PR #%s again for the evidence an approval rests on", pr_number)
        return None
    return None if refused is None else not refused


def refusal(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    claim: _verdicts.EvidenceClaim,
) -> str | None:
    """Why the evidence `claim` names may not be acted on; "" where it may, None where it could not be read.

    The claim's own flags are not asked (`unverified_approvals`).
    """
    current = _settlement.read_current_evidence(state)
    if not _on_the_records(state, current, claim):
        return _unsettled_refusal(state, claim)
    proved = _proof.current_evidence_verdict(_proof.ProofReading(gh, spec, issue, state))
    if proved.holds:
        return None
    if not proved.proved:
        return f"{MOVED}: {proved.refusal}"
    return _artifact_refusal(gh, proved.pull_request, current)


def uncovered() -> str:
    """Why evidence missing a configured command refuses the approval, naming what is required."""
    listed = ", ".join(f"`{command}`" for command in config.VERIFY_COMMANDS)
    return f"{_UNCOVERED}: {listed}"


def _on_the_records(
    state: PinnedState, current: _records.CurrentEvidence | None, claim: _verdicts.EvidenceClaim,
) -> bool:
    """Whether the records still carry `current` as the evidence `claim` names, and as evidence that may stand.

    Named exactly -- receipt, revision, and digest -- with no revision past it
    spent, its handoff describing it, and minted under the verification
    context configured now.
    """
    if current is None:
        return False
    named = (claim.receipt, claim.revision, claim.digest)
    return (
        (current.receipt, current.revision, current.content_revision) == named
        and not _current.outranked(state, current.revision)
        and _current.handoff_describes(state, current)
        and current.binding.context_revision == _proof.configured_context_revision()
    )


def _artifact_refusal(
    gh: GitHubClient, pull_request, current: _records.CurrentEvidence,
) -> str | None:
    """Why the settled evidence itself refuses the approval; "" where it may stand, None to hold.

    Read off the artifact on `pull_request` and the record it has to match,
    rather than off the claim: the pass flag, and the commands for the
    configuration's coverage.
    """
    presence, found = gh.reread_verification_artifact(pull_request, current.comment_id)
    if presence is ReportPresence.UNCONFIRMED:
        return None
    if presence is not ReportPresence.PRESENT or not _current._is_the_settled_artifact(found, current):
        return f"{MOVED}: {_ARTIFACT_MOVED}"
    if not current.passed:
        return FAILED
    return "" if _claims.covers_the_configuration(found.commands) else uncovered()


def _unsettled_refusal(state: PinnedState, claim: _verdicts.EvidenceClaim) -> str:
    """Why a claim `_on_the_records` refuses may not be acted on.

    A published claim whose transaction is still the one owed is evidence
    that never settled; anything else is answered as `MOVED`.
    """
    pending = _record_state.read_pending_evidence(state)
    owed = pending is not None and pending.receipt == claim.receipt
    if claim.use is _verdicts.EvidenceUse.PUBLISHED and owed:
        return _UNPUBLISHED
    return MOVED
