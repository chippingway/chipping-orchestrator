# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The records one live reviewer's verdict is observed as, and the scores its developer gives each finding.

A `review_batch` names the review reference, the head and report the reviewer
was handed, the verdict, how many findings its feedback numbers (`count`),
how many of those no record was written for (`omitted`), and the problems
reading them met (`diagnostics`), beside what every observation names
(`records`). An approval hands no feedback: its batch counts 0. Each
`review_finding` names its reference, its position -- the number its item
opens on -- and its text, bounded. The review reference is the caller's: the
digest the verdict's feedback post closes on as its receipt, so the post, its
handoff, and its replay name the same findings without reading analytics, and
the same words in a later review name another review.

A `finding_assessment` is one score a developer handed those findings gave one
of them (`assessments`), beside its bounded explanation; none replaces another.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from orchestrator.observability.analytics.observations import assessments, attachments, bounds, records

REVIEW_BATCH_EVENT = "review_batch"

REVIEW_FINDING_EVENT = "review_finding"

FINDING_ASSESSMENT_EVENT = "finding_assessment"

# The report a review was handed, named as the subject's identity names it.
_REPORT_FIELDS = ("pr_number", "report_revision", "content_revision")


@dataclass(frozen=True)
class ObservedReview:
    """One live reviewer's verdict: the run, the receipt digest, the verdict, and the head and report reviewed.

    `review_ref` is None until the recorder computes it inside its guard
    (`recorder.record_review`), and stays None where that failed. `report` is
    the pull request, report revision, and content revision of the report
    reviewed, None for what the subject names none of.
    """

    run: records.ObservedRun
    review_ref: str | None
    verdict: str
    head: str
    report: tuple


def finding_reference(review_ref: str, position: int) -> str:
    """The reference a finding is named by: `<review reference>#<item number>`."""
    return f"{review_ref}#{position}"


def batch_record(
    review: ObservedReview, count: int | None, omitted: int | None, diagnostics: Sequence[dict],
) -> dict:
    """The `review_batch` of `review`: `count` findings read, `omitted` unrecorded; a None field is dropped."""
    return records._observation(
        review.run,
        REVIEW_BATCH_EVENT,
        review_ref=review.review_ref,
        verdict=review.verdict,
        head=review.head,
        report=dict(zip(_REPORT_FIELDS, review.report, strict=True)),
        count=count,
        omitted=omitted,
        diagnostics=list(diagnostics) or None,
    )


def finding_record(review: ObservedReview, position: int, text: bounds.BoundedText) -> dict:
    """The `review_finding` record of the item numbered `position` in `review`'s feedback, its text bounded."""
    return records._observation(
        review.run,
        REVIEW_FINDING_EVENT,
        review_ref=review.review_ref,
        finding_ref=finding_reference(review.review_ref, position),
        position=position,
        finding=text.fields(),
    )


def assessment_record(
    run: records.ObservedRun,
    delivered: assessments.DeliveredFindings,
    assessed: assessments.Assessment,
    explanation: bounds.BoundedText,
) -> dict:
    """The `finding_assessment` record of `assessed`, one score `run` gave a finding `delivered` named."""
    report = delivered.report
    return records._observation(
        run,
        FINDING_ASSESSMENT_EVENT,
        attachment_version=attachments.FINDING_ASSESSMENTS_VERSION,
        rubric_version=assessments.RUBRIC_VERSION,
        review_ref=delivered.review_ref,
        finding_ref=finding_reference(delivered.review_ref, assessed.position),
        position=assessed.position,
        score=assessed.score,
        explanation=explanation.fields(),
        head=delivered.head,
        report=None if report is None else dict(zip(_REPORT_FIELDS, report, strict=True)),
    )
