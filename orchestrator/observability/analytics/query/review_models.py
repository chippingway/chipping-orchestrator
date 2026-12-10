# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The rows a review usefulness read links its observation records into.

One row per thing the records name, joined by the references the records
carry and by nothing else: a review occurrence by its `review_ref`, the digest
its feedback post closes on, within the repository and issue its records were
stored under, so the same words in a later round are another review and the
same digest in another repository another review again; a finding by its
`finding_ref`, never by its text; a developer
response by the invocation it came back from; and a task snapshot by the
`task_ref` a review of its report names. A field the records leave unstated
stays None rather than being guessed from a session, a round, or a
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
    """Why an attachment, an entry of one, or a review's findings yielded no observation, and what it names.

    `kind` is the attachment kind an `observation_diagnostic` record names as
    its `item`, or `review_batch` for one of the diagnostics a review batch
    carries. `review_ref` is the review such a batch names, None where it
    names none; an `observation_diagnostic` names a review only through its
    `finding_ref`. `task_ref` is the task reference the record carrying it was
    stamped with, which is all a refused task snapshot leaves of its task.
    """

    source: RecordedInvocation | None
    kind: str | None
    category: str | None
    finding_ref: str | None
    review_ref: str | None = None
    task_ref: str | None = None


@dataclass(frozen=True)
class ReviewResponse:
    """One developer invocation's answer to the change request its prompt delivered.

    `review_ref` is None where none of its records names the review -- a
    reply with no readable scores line names none -- and names a review only
    within the `repo` and `issue` its records were stored under. `task_ref`
    is the task reference the answering run's records were stamped with,
    which names that run's task snapshot; the reviewed report's stamp is the
    review's own `task_ref`, unknown where no batch or finding of it arrived.
    `delivered` is how many findings the prompt delivered, None where no
    record of the response or of the review states it. `incomplete` is true
    where the records that arrived do not account for every delivered
    finding -- or, with that count unknown, for every item up to the highest
    one a score names -- or where recording them failed.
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
        """The one rubric version its scores were given on; None where it scored nothing or they disagree."""
        versions = {score.rubric_version for score in self.scores}
        return versions.pop() if len(versions) == 1 else None

    @property
    def unscored(self) -> int | None:
        """The delivered findings no synced valid score names; None where the delivered count is unknown.

        A collection count: a finding the reply left unscored, scored invalidly,
        or scored in a record lost before the sync each counts.
        """
        if self.delivered is None:
            return None
        return max(self.delivered - len(self.scores), 0)


@dataclass(frozen=True)
class ReviewOccurrence:
    """One review, named by its reference within its repository and issue, with what is linked to it.

    `batches` counts the `review_batch` records that arrived for it: none for
    a review only its findings or responses name, whose verdict and counts
    stay unknown and whose head and pull request are read off the first score
    naming it, if any. With a batch they are read off its first batch
    recorded with no failed step, or else off its first stating a count:
    `declared` is the items its feedback numbers and `omitted` those that
    batch recorded no finding for. `diagnostics` are every batch's, in order.
    `incomplete` is true where it holds fewer findings than that batch
    declared and did not omit, or where every batch of it records a failed
    step.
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
