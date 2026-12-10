# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Each review occurrence, linked to its findings, the responses to it, and the task snapshots of its report.

A review is named by its `review_ref` within the repository and issue its
records were stored under: the receipt digest covers the round, subject,
evidence claim, verdict, and feedback, none of which names a repository, so
the same digest in a fork or another issue is another review. The same words
a later round repeats are another review's findings, and two items worded
alike in one review stay two findings. A reviewer retried over the same
feedback and evidence names the same reference: its batch and findings join
the first, the findings kept once each, every reviewer invocation listed once.

A review's verdict, head, pull request, and counts are read off its first
batch recorded with no failed step, or, where every batch failed one, its
first stating a count: a retry that read the feedback supplies the count a
batch whose reading failed could not. Every batch's diagnostics are listed on
the review, and a review whose every batch failed a step is incomplete, as is
one holding fewer findings than its counting batch declared and did not omit.

A review no batch arrived for -- one only its findings or the responses to it
name -- is still listed, with no batch, rather than dropped or completed from a
neighbour; one only responses name is listed after every review a batch or
finding names. Its head and pull request are read off the first score naming
it, which records the subject of the change request it answered under the same
reference; its verdict and counts stay unknown. Its task snapshots are the ones whose
`task_ref` its records name, the reference the reviewed report was stamped
with; none where they name none.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from operator import attrgetter
from types import MappingProxyType
from typing import NamedTuple

from orchestrator.observability.analytics.invocation_identity import RecordedInvocation
from orchestrator.observability.analytics.observations import reviews
from orchestrator.observability.analytics.query import observation_rows as _rows
from orchestrator.observability.analytics.query.observation_scans import ObservedRecord
from orchestrator.observability.analytics.query.review_models import (
    ReviewFinding,
    ReviewOccurrence,
    ReviewResponse,
    TaskSnapshot,
)

_COUNT = "count"

# The batch a review no batch arrived for reads its fields off: it holds none.
_NO_BATCH = ObservedRecord(reviews.REVIEW_BATCH_EVENT, MappingProxyType({}))


class _ReviewKey(NamedTuple):
    """What names one review: the repository and issue its records were stored under, and its receipt digest.

    It compares and hashes as the plain triple, which is how a response's
    records look their review's count up (`review_responses`).
    """

    repo: str | None
    issue: int | None
    review_ref: str | None

    @classmethod
    def of(cls, record: ObservedRecord) -> _ReviewKey:
        return cls(record.repo, record.issue, record.text(_rows.REVIEW_REF))

    @classmethod
    def answered(cls, response: ReviewResponse) -> _ReviewKey:
        return cls(response.repo, response.issue, response.review_ref)


def declared_counts(batches: Iterable[ObservedRecord]) -> dict[_ReviewKey, int | None]:
    """Each review's finding count as its counting batch records it, None where that batch states none."""
    grouped: dict[_ReviewKey, list[ObservedRecord]] = {}
    for batch in batches:
        held = grouped.setdefault(_ReviewKey.of(batch), [])
        held.append(batch)
    return {
        key: _counting(held).whole(_COUNT)
        for key, held in grouped.items()
    }


def review_occurrences(
    named: Iterable[ObservedRecord],
    responses: tuple[ReviewResponse, ...],
    snapshots: tuple[TaskSnapshot, ...],
    scored: Iterable[ObservedRecord] = (),
) -> tuple[ReviewOccurrence, ...]:
    """The reviews the linkable records `named` name, in the order first named, then those only `responses` name.

    A review no batch or finding record names is appended after every one
    that is, in the order of the responses naming it, however early they were
    recorded. `scored` are the linkable `finding_assessment` records, which
    name no review of their own beside the responses they make up.
    """
    grouped: dict[_ReviewKey, _ReviewRecords] = {}
    for record in named:
        held = grouped.setdefault(_ReviewKey.of(record), _ReviewRecords())
        held.add(record)
    for response in responses:
        if response.review_ref is not None:
            grouped.setdefault(_ReviewKey.answered(response), _ReviewRecords())
    for record in scored:
        held = grouped.get(_ReviewKey.of(record))
        if held is not None:
            held.scored.append(record)
    return tuple(
        held.occurrence(key, responses, snapshots)
        for key, held in grouped.items()
    )


@dataclass
class _ReviewRecords:
    """The batch, finding, and score records naming one review, in the order the scan read them."""

    batches: list[ObservedRecord] = field(default_factory=list)
    findings: list[ObservedRecord] = field(default_factory=list)
    scored: list[ObservedRecord] = field(default_factory=list)

    def add(self, record: ObservedRecord) -> None:
        held = self.batches if record.event == reviews.REVIEW_BATCH_EVENT else self.findings
        held.append(record)

    def occurrence(
        self,
        key: _ReviewKey,
        responses: tuple[ReviewResponse, ...],
        snapshots: tuple[TaskSnapshot, ...],
    ) -> ReviewOccurrence:
        batch = _counting(self.batches)
        task_ref = self._first_task_ref()
        findings = self._distinct_findings()
        subject = batch if self.batches else next(iter(self.scored), _NO_BATCH)
        return ReviewOccurrence(
            review_ref=key.review_ref,
            repo=key.repo,
            issue=key.issue,
            task_ref=task_ref,
            verdict=batch.text("verdict"),
            head=subject.text("head"),
            pr_number=subject.whole("report", "pr_number"),
            declared=batch.whole(_COUNT),
            omitted=batch.whole("omitted"),
            batches=len(self.batches),
            reviewers=tuple(dict.fromkeys(self._reviewers())),
            findings=findings,
            responses=tuple(response for response in responses if _ReviewKey.answered(response) == key),
            snapshots=tuple(snapshot for snapshot in snapshots if _names(snapshot, task_ref)),
            diagnostics=tuple(diagnostic for held in self.batches for diagnostic in _rows.diagnostics_of(held)),
            incomplete=self._incomplete(batch, findings),
        )

    def _incomplete(self, batch: ObservedRecord, findings: tuple[ReviewFinding, ...]) -> bool:
        """Whether every batch failed a step, or `findings` fall short of what `batch` declared and did not omit."""
        if self.batches and all(map(_failed, self.batches)):
            return True
        declared, omitted = batch.whole(_COUNT), batch.whole("omitted")
        if declared is None or omitted is None:
            return False
        return len(findings) < declared - omitted

    def _first_task_ref(self) -> str | None:
        named = (record.text(_rows.TASK_REF) for record in self._records())
        return next(filter(None, named), None)

    def _reviewers(self) -> Iterable[RecordedInvocation]:
        sources = (record.source for record in self._records())
        return filter(None, sources)

    def _records(self) -> tuple[ObservedRecord, ...]:
        return (*self.batches, *self.findings)

    def _distinct_findings(self) -> tuple[ReviewFinding, ...]:
        distinct: dict[str, ReviewFinding] = {}
        for record in self.findings:
            finding = _rows.review_finding(record)
            distinct.setdefault(finding.finding_ref, finding)
        return tuple(sorted(distinct.values(), key=attrgetter("position")))


def _counting(batches: Sequence[ObservedRecord]) -> ObservedRecord:
    """The batch a review's fields are read off: its first with no failed step, else its first stating a count."""
    usable = [batch for batch in batches if not _failed(batch)]
    counted = [batch for batch in batches if batch.whole(_COUNT) is not None]
    return next(iter((*usable, *counted, *batches)), _NO_BATCH)


def _failed(batch: ObservedRecord) -> bool:
    """Whether `batch` records a recording step that failed before its append."""
    categories = {diagnostic.category for diagnostic in _rows.diagnostics_of(batch)}
    return not categories.isdisjoint(_rows.FAILED_STEPS)


def _names(snapshot: TaskSnapshot, task_ref: str | None) -> bool:
    """Whether `snapshot` is of the task `task_ref` names; none is where it names none."""
    return task_ref is not None and snapshot.task_ref == task_ref
