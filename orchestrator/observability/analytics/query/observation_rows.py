# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What each current observation record is read back as, and whether it holds what its link needs.

A record is linked only by the references it names, within the repository
and issue it was stored under. A review batch is linked by its `review_ref`, a
finding by its `review_ref`, `finding_ref`, and position, and a score by those
and its score. A record of a developer's
response -- a score, or a diagnostic of its scores line -- is also grouped by
the invocation it came from, so one naming no invocation in the writer's shape
cannot be told apart from another response's and is left unlinked. A
`finding-assessments` diagnostic that a line nobody asked for earned is
nobody's response: its prompt delivered nothing. A review batch carries its
own diagnostics, which are read beside the `observation_diagnostic` records.
Every other field is read where present and left None where not.
"""
from __future__ import annotations

from types import MappingProxyType

from orchestrator.observability.analytics.observations import attachments, recorder, records, reviews
from orchestrator.observability.analytics.query.observation_scans import ObservedRecord
from orchestrator.observability.analytics.query.review_models import (
    FindingScore,
    ObservationDiagnostic,
    ReviewFinding,
    TaskSnapshot,
)

REVIEW_REF = "review_ref"

FINDING_REF = "finding_ref"

TASK_REF = "task_ref"

_POSITION = "position"

_SCORE = "score"

_CATEGORY = "category"

# A recording step that failed before the append: what it would have written
# was lost. Spelled as the categories are written.
FAILED_STEPS = frozenset((
    recorder.Step.PARSE.value,
    recorder.Step.REDACTION.value,
    recorder.Step.SERIALIZATION.value,
))

# What each linked kind must name: the texts, then the whole numbers.
_LINK_NEEDS = MappingProxyType({
    reviews.REVIEW_BATCH_EVENT: ((REVIEW_REF,), ()),
    reviews.REVIEW_FINDING_EVENT: ((REVIEW_REF, FINDING_REF), (_POSITION,)),
    reviews.FINDING_ASSESSMENT_EVENT: ((REVIEW_REF, FINDING_REF), (_POSITION, _SCORE)),
})

_NOTHING_NEEDED = ((), ())


def responding(record: ObservedRecord) -> bool:
    """Whether `record` belongs to a developer's response to a delivered change request."""
    if record.event == reviews.FINDING_ASSESSMENT_EVENT:
        return True
    return (
        record.event == records.DIAGNOSTIC_EVENT
        and record.text("item") == attachments.FINDING_ASSESSMENTS
        and record.text(_CATEGORY) != attachments.Problem.UNREQUESTED.value
    )


def linkable(record: ObservedRecord) -> bool:
    """Whether `record` names every field its link needs."""
    if responding(record) and record.source is None:
        return False
    texts, wholes = _LINK_NEEDS.get(record.event, _NOTHING_NEEDED)
    named = all(record.text(name) for name in texts)
    return named and all(record.whole(name) is not None for name in wholes)


def task_snapshot(record: ObservedRecord) -> TaskSnapshot:
    return TaskSnapshot(
        task_ref=record.text(TASK_REF),
        source=record.source,
        requirements_revision=record.text("requirements_revision"),
        description=record.stored_text("description"),
    )


def observation_diagnostic(record: ObservedRecord) -> ObservationDiagnostic:
    return ObservationDiagnostic(
        source=record.source,
        kind=record.text("item"),
        category=record.text(_CATEGORY),
        finding_ref=record.text(FINDING_REF),
        task_ref=record.text(TASK_REF),
    )


def diagnostics_of(record: ObservedRecord) -> tuple[ObservationDiagnostic, ...]:
    """The diagnostics `record` states: itself, for an `observation_diagnostic`, or each one a review batch carries.

    A batch's are its reading's problems and any failed step, each linked to
    the reviewer that recorded it, the review the batch names, if any, and the
    task reference it was stamped with.
    """
    if record.event == records.DIAGNOSTIC_EVENT:
        return (observation_diagnostic(record),)
    carried = record.fields.get("diagnostics") if record.event == reviews.REVIEW_BATCH_EVENT else None
    if not isinstance(carried, list):
        return ()
    entries = (ObservedRecord(record.event, entry) for entry in carried if isinstance(entry, dict))
    named = (record.text(REVIEW_REF), record.text(TASK_REF))
    return tuple(
        ObservationDiagnostic(record.source, reviews.REVIEW_BATCH_EVENT, entry.text(_CATEGORY), None, *named)
        for entry in entries
    )


def review_finding(record: ObservedRecord) -> ReviewFinding:
    """A linkable `review_finding` record's finding."""
    return ReviewFinding(
        finding_ref=record.text(FINDING_REF),
        position=record.whole(_POSITION),
        text=record.stored_text("finding"),
    )


def finding_score(record: ObservedRecord) -> FindingScore:
    """A linkable `finding_assessment` record's score."""
    return FindingScore(
        finding_ref=record.text(FINDING_REF),
        position=record.whole(_POSITION),
        score=record.whole(_SCORE),
        rubric_version=record.whole("rubric_version"),
        explanation=record.stored_text("explanation"),
    )
