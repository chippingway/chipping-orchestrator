# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Each developer response to a delivered change request, and how much of it the records account for.

A response is every score and scores-line diagnostic one invocation's reply
was recorded as; a later reply to the same review is another response,
standing beside the first rather than replacing it. Its review is the one its
scores name, or the one a diagnosed finding's reference `<review_ref>#<n>`
names, within the repository and issue its records were stored under; a reply
whose line could not be read names none, and stays unlinked.

How many findings it was delivered is what its diagnostics' `counts` state,
or else the count the review's batches recorded (`review_occurrences`), which
is what the prompt delivered; with neither it stays unknown. A recording
appends a reply's records in one write, so a crash can leave only some of
them. The response is incomplete where a step of that recording failed, or
where, with nothing refusing the line as a whole, its scores and the delivered
findings its diagnostics name fall short of what was delivered. With that
count unknown, a score still proves its item and every one before it was
delivered, since the recording writes a score or a diagnostic for each: the
records falling short of the highest item a score names is incomplete too.

Its `task_ref` is the one the answering run's records were stamped with, all
of them alike, which names that run's task snapshot even where nothing of the
review it answers arrived.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping

from orchestrator.observability.analytics.invocation_identity import RecordedInvocation
from orchestrator.observability.analytics.observations import attachments, reviews
from orchestrator.observability.analytics.query import observation_rows as _rows
from orchestrator.observability.analytics.query.observation_scans import ObservedRecord
from orchestrator.observability.analytics.query.review_models import (
    FindingScore,
    ObservationDiagnostic,
    ReviewResponse,
)

# A line refused whole: nothing was scored by the developer's reply, and the
# collection of that answer is complete. Spelled as the categories are written.
_REFUSED = frozenset(
    problem.value for problem in attachments.Problem if problem is not attachments.Problem.UNREQUESTED
)


def review_responses(
    responding: Iterable[ObservedRecord], declared: Mapping[tuple, int | None],
) -> tuple[ReviewResponse, ...]:
    """The responses linkable `responding` records make up, in the order each first appears.

    `declared` is each review's recorded finding count, keyed by the
    repository, issue, and receipt digest that name it, which is what a
    response to it was delivered where its own records state nothing.
    """
    grouped: dict[RecordedInvocation, list[ObservedRecord]] = {}
    for record in responding:
        held = grouped.setdefault(record.source, [])
        held.append(record)
    return tuple(
        _response(responder, held, declared)
        for responder, held in grouped.items()
    )


def _response(
    responder: RecordedInvocation, held: list[ObservedRecord], declared: Mapping[tuple, int | None],
) -> ReviewResponse:
    scored = [record for record in held if record.event == reviews.FINDING_ASSESSMENT_EVENT]
    diagnostics = tuple(
        _rows.observation_diagnostic(record) for record in held if record.event != reviews.FINDING_ASSESSMENT_EVENT
    )
    review_ref = _named_review(scored, diagnostics)
    delivered = _delivered(held, declared, review_ref)
    scores = tuple(map(_rows.finding_score, scored))
    return ReviewResponse(
        responder=responder,
        repo=held[0].repo,
        issue=held[0].issue,
        task_ref=held[0].text(_rows.TASK_REF),
        review_ref=review_ref,
        delivered=delivered,
        scores=scores,
        diagnostics=diagnostics,
        incomplete=_incomplete(scores, diagnostics, delivered),
    )


def _named_review(scored: list[ObservedRecord], diagnostics: tuple[ObservationDiagnostic, ...]) -> str | None:
    """The review the scores name, or that a diagnosed finding's reference names; None where nothing names one."""
    if scored:
        return scored[0].text(_rows.REVIEW_REF)
    for diagnostic in diagnostics:
        if diagnostic.finding_ref is not None:
            return diagnostic.finding_ref.rpartition("#")[0] or None
    return None


def _delivered(
    held: list[ObservedRecord],
    declared: Mapping[tuple, int | None],
    review_ref: str | None,
) -> int | None:
    """What the response's diagnostics count as delivered, or else what its review's batch declared.

    The review is the one `review_ref` names in the repository and issue the
    response's records were stored under.
    """
    for record in held:
        counted = record.whole("counts", "delivered")
        if counted is not None:
            return counted
    first = held[0]
    return declared.get((first.repo, first.issue, review_ref))


def _incomplete(
    scores: tuple[FindingScore, ...],
    diagnostics: tuple[ObservationDiagnostic, ...],
    delivered: int | None,
) -> bool:
    """Whether a recording step failed, or the records fall short of the delivered findings they should cover.

    Where `delivered` is unknown, what they should cover is every item up to
    the highest one a score names.
    """
    categories = {diagnostic.category for diagnostic in diagnostics}
    if categories & _rows.FAILED_STEPS:
        return True
    if categories & _REFUSED:
        return False
    accounted = {score.finding_ref for score in scores}
    accounted.update(diagnostic.finding_ref for diagnostic in diagnostics)
    accounted.discard(None)
    covered = delivered
    if covered is None:
        covered = max((score.position for score in scores), default=0)
    return len(accounted) < covered
