# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The rows a review usefulness read links its observation records into.

A reference no record states stays None rather than being guessed from a session, a round, or a
neighbouring record.

Nothing here carries a cost, a counter, a duration, or an exit status: those
stay on the run record the invocation names (`usefulness_models.AgentRun`), so
a review with many findings or many responses never multiplies its run.
"""
from __future__ import annotations

from dataclasses import dataclass

from orchestrator.observability.analytics.invocation_identity import RecordedInvocation


@dataclass(frozen=True)
class StoredText:
    """A bounded text as its record kept it: the head kept, how long the whole was, and whether it was cut.

    `text` is None where the record dropped the text whole, and `chars` None
    where it states no readable length; `truncated` is true only where the
    record says so.
    """

    text: str | None
    chars: int | None
    truncated: bool


@dataclass(frozen=True)
class TaskSnapshot:
    """A developer's own description of its task, named by the task reference its report was stamped with."""

    task_ref: str | None
    source: RecordedInvocation | None
    requirements_revision: str | None
    description: StoredText | None


@dataclass(frozen=True)
class ReviewFinding:
    """One numbered item of a review's feedback, as its `review_finding` record kept it."""

    finding_ref: str
    position: int
    text: StoredText | None


@dataclass(frozen=True)
class FindingScore:
    """One score a developer gave one delivered finding, on the rubric version its record names."""

    finding_ref: str
    position: int
    score: int
    rubric_version: int | None
    explanation: StoredText | None


@dataclass(frozen=True)
class ObservationDiagnostic:
    """Why an attachment, an entry of one, or any of a review's findings yielded no observation, and what it names.

    `kind` is the attachment kind an `observation_diagnostic` record names as
    its `item`, or `review_batch` for one of the diagnostics a review batch
    carries. `review_ref` is the review such a batch names, None where it
    names none; an `observation_diagnostic` names a review only through its
    `finding_ref`.
    """

    source: RecordedInvocation | None
    kind: str | None
    category: str | None
    finding_ref: str | None
    review_ref: str | None = None
    task_ref: str | None = None


@dataclass(frozen=True)
class ReviewResponse:
    """One developer invocation's response, as its scores and scores-line diagnostics record it.

    It does not show that a request was delivered (`observations.assessments.read_assessments`).

    `review_ref` is None where none of its records names the review -- a
    reply with no readable scores line names none -- and names a review only
    within the `repo` and `issue` its records were stored under. `task_ref`
    is the task reference the answering run's records were stamped with,
    which can differ from its review's own `task_ref`.
    `delivered` is how many findings the prompt delivered, None where neither
    a record of the response nor its review's counting batch states it. `incomplete` is whether
    its collection fell short, as `review_responses` judges it.
    """

    responder: RecordedInvocation
    repo: str | None
    issue: int | None
    task_ref: str | None
    review_ref: str | None
    delivered: int | None
    scores: tuple[FindingScore, ...]
    diagnostics: tuple[ObservationDiagnostic, ...]
    incomplete: bool

    @property
    def rubric_version(self) -> int | None:
        """The one rubric version its scores name; None where it scored nothing, or they name none or disagree."""
        versions = {score.rubric_version for score in self.scores}
        return versions.pop() if len(versions) == 1 else None

    @property
    def unscored(self) -> int | None:
        """The delivered findings no synced valid score names, for whatever reason; None where that count is unknown."""
        if self.delivered is None:
            return None
        return max(self.delivered - len(self.scores), 0)


@dataclass(frozen=True)
class ReviewOccurrence:
    """One review, named by its reference within its repository and issue, with what is linked to it.

    `batches` counts the `review_batch` records that arrived for it: none for
    a review only its findings or responses name, whose verdict and counts
    stay unknown. `declared` is the items its feedback numbers and `omitted`
    those its counting batch recorded no finding for.
    `incomplete` is whether the collection of its findings fell short, as `review_occurrences` judges it.
    """

    review_ref: str
    repo: str | None
    issue: int | None
    task_ref: str | None
    verdict: str | None
    head: str | None
    pr_number: int | None
    declared: int | None
    omitted: int | None
    batches: int
    reviewers: tuple[RecordedInvocation, ...]
    findings: tuple[ReviewFinding, ...]
    responses: tuple[ReviewResponse, ...]
    snapshots: tuple[TaskSnapshot, ...]
    diagnostics: tuple[ObservationDiagnostic, ...]
    incomplete: bool
