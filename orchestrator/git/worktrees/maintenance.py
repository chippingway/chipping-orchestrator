# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A bounded maintenance pass over classified artifact candidates.

The first refusal ends that candidate, not the pass, and no retry queue is kept
between passes. Why a stop is read before a candidate and again before its
teardown, and never inside that teardown, is in
`docs/architecture.md#process-model` ("Artifact maintenance cadence")."""
from __future__ import annotations

import logging
from collections.abc import Iterable

from orchestrator.git.worktrees import (
    branch_removal as _branch_removal,
    candidates as _candidates,
    checkout_removal as _checkout_removal,
    eligibility,
    maintenance_guards as _maintenance_guards,
    maintenance_results as _maintenance_results,
    models as _models,
)
from orchestrator.github.client import GitHubClient

log = logging.getLogger("orchestrator.worktree_lifecycle")


def _kept_subject(verdict: _models.ArtifactVerdict) -> str:
    """What the first reason a classification kept this candidate for is about."""
    return verdict.retentions[0].subject if verdict.retentions else ""


def _cleared_tips(proven: tuple[_models.ProvenTip, ...]) -> dict[str, str]:
    """The commit each cleared artifact was standing on, by the proof's own subject."""
    return {tip.subject: tip.sha for tip in proven}


def _reclaimed(
    candidate: _candidates.MaintenanceCandidate, proven: tuple[_models.ProvenTip, ...],
) -> _maintenance_results.MaintenanceResult:
    """Run the whole teardown for one cleared candidate, and say where it got to."""
    cleared = _cleared_tips(proven)
    stopped = (
        _checkout_removal._take_checkouts(candidate, cleared)
        or _branch_removal._take_branches(candidate, cleared)
    )
    return stopped or _maintenance_results._answered(candidate, _maintenance_results.MaintenanceReason.RECLAIMED)


def _maintained_candidate(
    gh: GitHubClient,
    candidate: _candidates.MaintenanceCandidate,
    *,
    claimed: _maintenance_guards.ActivityGuard,
    going: _maintenance_guards.ContinuationGuard,
) -> _maintenance_results.MaintenanceResult | None:
    """Decide about one candidate, and act on it if everything clears it.

    The scheduler's own claim is asked first, since it costs nothing. A refused
    writer claim keeps the candidate with nothing about the issue read and none
    of its artifacts touched. `None` is the pass stopped before it acted
    (`_claimed_candidate`).
    """
    artifacts = candidate.artifacts
    subject = f"#{artifacts.issue_number}"
    active = _maintenance_guards._claim_reason(artifacts, claimed)
    if active is not None:
        return _maintenance_results._answered(candidate, active, subject)
    with _maintenance_guards._issue_claim(gh, artifacts) as held:
        if not held:
            return _maintenance_results._answered(
                candidate, _maintenance_results.MaintenanceReason.WRITER_CLAIM_REFUSED, subject,
            )
        return _claimed_candidate(gh, candidate, going)


def _claimed_candidate(
    gh: GitHubClient,
    candidate: _candidates.MaintenanceCandidate,
    going: _maintenance_guards.ContinuationGuard,
) -> _maintenance_results.MaintenanceResult | None:
    """Classify one candidate whose issue's writer claim this pass holds, and tear it down if it clears.

    The classification is taken here rather than handed in, because the teardown
    is held to the commits it clears: an earlier verdict could clear commits the
    artifacts have since left.

    `None` is the pass being stopped before the teardown starts: nothing was decided
    about this candidate.
    """
    artifacts = candidate.artifacts
    verdict = eligibility._classify_artifacts(gh, artifacts)
    if not verdict.eligible:
        return _maintenance_results._answered(
            candidate,
            _maintenance_results.MaintenanceReason.UNPROVEN,
            _kept_subject(verdict),
            verdict.retentions,
        )
    quiet, disturbed = _maintenance_guards._activity_reason(artifacts)
    if quiet is not None:
        return _maintenance_results._answered(candidate, quiet, disturbed)
    if _maintenance_guards._stopped(going):
        return None
    return _reclaimed(candidate, verdict.proven)


def _maintained_candidates(
    gh: GitHubClient,
    candidates: Iterable[_candidates.MaintenanceCandidate],
    *,
    claimed: _maintenance_guards.ActivityGuard,
    going: _maintenance_guards.ContinuationGuard,
) -> tuple[_maintenance_results.MaintenanceResult, ...]:
    """Run the pass over every candidate of ONE repository, in its order.

    One client for the lot, so the caller is what splits a discovery spanning
    several repositories: the client is authenticated against one repository,
    and asking it about another's issue number would answer about whatever
    issue happens to carry that number there -- and then delete branches on the
    strength of it.

    Every candidate this pass DECIDED about gets a result, the untouched ones
    included, so a caller can tell a candidate this pass kept from one it never
    reached. A stop ends the pass at the candidate it lands on, so the answer
    is the prefix decided before it, in the order handed in.

    Nothing here catches what a candidate raises, so an exception out of one
    would end the pass for every candidate behind it. A read or a step whose
    boundary is total answers its own failure for that reason.
    """
    answers: list[_maintenance_results.MaintenanceResult] = []
    for candidate in candidates:
        answered = None if _maintenance_guards._stopped(going) else _maintained_candidate(
            gh, candidate, claimed=claimed, going=going,
        )
        if answered is None:
            log.info(
                "issue=#%d artifacts left alone: this pass may no longer act",
                candidate.artifacts.issue_number,
            )
            break
        answers.append(answered)
    return tuple(answers)
