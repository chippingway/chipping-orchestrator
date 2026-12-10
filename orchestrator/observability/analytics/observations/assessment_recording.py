# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Record the scores one developer reply gives the change request its prompt delivered, behind one failure boundary.

As a task snapshot's recording does (`recorder`), reading, redaction,
serialization, and the append run inside one guard, a failed step diagnosed
by name. One append writes a `finding_assessment` per valid entry
(`reviews.assessment_record`) and an `observation_diagnostic` of item
`finding-assessments` per unscored entry, naming its finding where it names a
delivered one, per delivered item the line leaves out, and for the line's own
problem. A diagnostic's `counts` --
`delivered`, `found`, `entries`, `scored` -- say how far the reading got,
never a write. Nothing is read back; a later reply's records stand beside.
"""
from __future__ import annotations

from pathlib import Path

from orchestrator.observability.analytics import sink
from orchestrator.observability.analytics.observations import (
    assessments,
    attachments,
    bounds,
    recorder,
    records,
    redaction,
    reviews,
)


def record_assessments(
    run: records.ObservedRun,
    delivered: assessments.DeliveredFindings | None,
    attachment: attachments.AttachmentLines,
    path: Path | None,
) -> None:
    """Record what `attachment` scores of the findings `delivered` named on the sink at `path`, or its diagnostics.

    `delivered` is None for a prompt that delivered none; a None `path` records nothing. Raises nothing.
    """
    if path is None:
        return
    _AssessmentRecording(run, path, delivered).record(attachment)


class _AssessmentRecording(recorder._Recording):
    """One reply's finding assessments recording, and the counts its reading has reached."""

    _lost = "the finding assessments"

    def __init__(
        self, run: records.ObservedRun, path: Path, delivered: assessments.DeliveredFindings | None,
    ) -> None:
        super().__init__(run, path)
        self._delivered = delivered
        self._counts: dict = {"delivered": 0 if delivered is None else delivered.count}

    def record(self, attachment: attachments.AttachmentLines) -> None:
        """Record `attachment`'s scores, diagnosing whatever step fails."""
        try:
            self._recorded(attachment)
        except Exception as error:  # noqa: BLE001 - an observation is lost, never the run that returned it
            self._diagnose(error)

    def _recorded(self, attachment: attachments.AttachmentLines) -> None:
        reading = assessments.read_assessments(attachment, self._delivered)
        scored = len(reading.assessments)
        self._counts.update(found=reading.found, entries=reading.entries, scored=scored)
        self._step = recorder.Step.REDACTION
        self._credentials = redaction.Credentials.held()
        texts = self._texts(attachment.message, reading)
        self._step = recorder.Step.SERIALIZATION
        lines = self._lines(reading, *texts)
        self._step = recorder.Step.APPEND
        sink.write_jsonl_lines(self._path, sink.ANALYTICS_FILE_LOCK, lines)

    def _texts(self, message: str, reading: assessments.AssessmentsReading) -> tuple:
        """Each kept explanation, and the excerpt of any refused line, as the records keep them."""
        written = tuple((assessed.explanation, assessed.written_at) for assessed in reading.assessments)
        shown = () if reading.problem is None else (reading.problem.spans,)
        return self._credentials.decoded(message, written, shown, bounds.EXPLANATION_CHARS)

    def _lines(self, reading: assessments.AssessmentsReading, explanations: tuple, excerpts: tuple) -> list[str]:
        """The record of each valid entry, then the diagnostic of each unscored one and of the line's problem."""
        kept = zip(reading.assessments, explanations, strict=True)
        written = [reviews.assessment_record(self._run, self._delivered, *scored) for scored in kept]
        for category, position in reading.unscored:
            written.append(self._diagnosed(category.value, position))
        problem = reading.problem
        if problem is not None:
            written.append(self._diagnosed(problem.category.value, excerpt=excerpts[0]))
        return [records.serialized(record, self._credentials.admits) for record in written]

    def _diagnosed(self, category: str, position: int | None = None, **detail: object) -> dict:
        """The finding-assessments diagnostic of `category`, naming the finding at `position` if any, with `detail`."""
        if position is not None:
            review = self._delivered.review_ref
            detail["finding_ref"] = reviews.finding_reference(review, position)
        return records.diagnostic_record(
            self._run, category, self._counts, item=attachments.FINDING_ASSESSMENTS, **detail,
        )

    def _diagnostic(self, failure: str) -> dict:
        """The `observation_diagnostic` of a failed step: the counts it reached and the failure's type."""
        return self._diagnosed(self._step.value, error=failure)
