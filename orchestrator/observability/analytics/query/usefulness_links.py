# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One selection of observation records linked into reviews, responses, scores by rubric, gaps, and runs."""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import replace

from orchestrator.observability.analytics.invocation_identity import RecordedInvocation
from orchestrator.observability.analytics.observations import records, reviews
from orchestrator.observability.analytics.query import observation_rows as _rows
from orchestrator.observability.analytics.query.observation_scans import ObservedRecord
from orchestrator.observability.analytics.query.review_models import ReviewResponse
from orchestrator.observability.analytics.query.review_occurrences import declared_counts, review_occurrences
from orchestrator.observability.analytics.query.review_responses import review_responses
from orchestrator.observability.analytics.query.usefulness_models import (
    AgentRun,
    CollectionGaps,
    ReviewUsefulness,
    RubricScores,
    RunTotals,
)

_REVIEW_EVENTS = (reviews.REVIEW_BATCH_EVENT, reviews.REVIEW_FINDING_EVENT)


def linked_usefulness(
    observed: Sequence[ObservedRecord], recorded: Mapping[RecordedInvocation, AgentRun],
) -> ReviewUsefulness:
    """Link `observed`, oldest first, and name each invocation's run as `recorded` holds it."""
    current = [record for record in observed if record.current]
    usefulness = _linked(current)
    named = dict.fromkeys(filter(None, (record.source for record in current)))
    runs = tuple(
        recorded.get(invocation) or AgentRun(invocation, recorded=False)
        for invocation in named
    )
    return replace(
        usefulness,
        rubrics=_rubric_scores(usefulness.responses),
        gaps=_gaps(len(observed), current, usefulness),
        runs=runs,
        run_totals=RunTotals.of(runs),
    )


def _linked(current: list[ObservedRecord]) -> ReviewUsefulness:
    linked = [record for record in current if _rows.linkable(record)]
    snapshots = tuple(map(_rows.task_snapshot, _of(linked, records.TASK_SNAPSHOT_EVENT)))
    responses = review_responses(
        filter(_rows.responding, linked),
        declared_counts(_of(linked, reviews.REVIEW_BATCH_EVENT)),
    )
    return ReviewUsefulness(
        reviews=review_occurrences(
            _of(linked, *_REVIEW_EVENTS), responses, snapshots, _of(linked, reviews.FINDING_ASSESSMENT_EVENT),
        ),
        responses=responses,
        snapshots=snapshots,
        diagnostics=tuple(diagnostic for record in current for diagnostic in _rows.diagnostics_of(record)),
    )


def _gaps(observed: int, current: list[ObservedRecord], usefulness: ReviewUsefulness) -> CollectionGaps:
    """What `current`, of `observed` records, could not link; a batch naming no review counted on its own."""
    unlinked = [record for record in current if not _rows.linkable(record)]
    unreferenced = sum(record.event == reviews.REVIEW_BATCH_EVENT for record in unlinked)
    return CollectionGaps(
        orphan_reviews=sum(not review.batches for review in usefulness.reviews),
        incomplete_reviews=sum(review.incomplete for review in usefulness.reviews),
        incomplete_responses=sum(response.incomplete for response in usefulness.responses),
        unlinked_responses=sum(response.review_ref is None for response in usefulness.responses),
        unreferenced_batches=unreferenced,
        unreadable=len(unlinked) - unreferenced,
        unsupported=observed - len(current),
    )


def _rubric_scores(responses: tuple[ReviewResponse, ...]) -> tuple[RubricScores, ...]:
    """One group per rubric version the responses state, in version order, the responses stating none last."""
    grouped: dict[int | None, list[ReviewResponse]] = {}
    for response in responses:
        grouped.setdefault(response.rubric_version, []).append(response)
    ordered = sorted(grouped, key=_version_order)
    return tuple(_rubric_group(version, grouped[version]) for version in ordered)


def _rubric_group(version: int | None, responses: list[ReviewResponse]) -> RubricScores:
    known = [response for response in responses if response.delivered is not None]
    scores = [score for response in responses for score in response.scores]
    return RubricScores(
        rubric_version=version,
        scores=dict(sorted(Counter(score.score for score in scores).items())),
        responses=len(responses),
        delivered=sum(response.delivered for response in known),
        unscored=sum(response.unscored for response in known),
        unknown_delivered=len(responses) - len(known),
        truncated=sum(score.explanation is not None and score.explanation.truncated for score in scores),
        incomplete=sum(response.incomplete for response in responses),
    )


def _of(held: list[ObservedRecord], *events: str) -> list[ObservedRecord]:
    """The records of `held` of any of `events`, in order."""
    return [record for record in held if record.event in events]


def _version_order(version: int | None) -> tuple[bool, int]:
    """Rubric versions in order, None after every stated one."""
    return version is None, version or 0
