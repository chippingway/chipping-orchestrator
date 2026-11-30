# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Record one reply's task snapshot, best-effort, behind one failure boundary.

Where the sink is (`sink_path`) is read first, behind a guard of its own: a
lookup that fails is warned of once and records nothing, so a caller that
asks it before anything else is never handed an error. The whole path a reply
then takes to the analytics sink runs inside one guard: decoding the
attachment payloads the workflow located, redacting and bounding the telemetry copy,
serializing the records, and appending them. The sink's own
`append_jsonl_record` catches only a filesystem error, and only around the
file -- a serialization error before it would reach the caller -- so this
path writes its lines itself (`sink.write_jsonl_lines`) and catches
everything. A step that fails before the append is named by the step --
`parse_failed`, `redaction_failed`, or `serialization_failed` -- and recorded
as a diagnostic of its own; where that write fails too, or the append itself
is what failed -- the snapshot or a refused reply's diagnostic lost with it --
the loss is logged once on the `orchestrator.analytics` channel, as
`append_failed` where the append was refused, and nothing is written or tried
again.

The attachment is read off the reply exactly as the agent wrote it, so
nothing the telemetry copy needs can repair or reshape the framing it is
validated against. Only what a record carries is redacted, and before it is
made storable, cut, or serialized (`redaction`): the decoded description, and
each refused line's excerpt with every credential the whole reply holds
masked, written raw or JSON-escaped. Every line written, a failed step's
diagnostic included, is searched once more as serialized: a record whose line
still holds a credential keeps no text (`records.serialized`), and a
diagnostic still refused is a loss warned of like any other. A failed
redaction leaves no text to excerpt, so its diagnostic carries none.

A diagnostic's `counts` say how far the reading got: the attachment lines
`found`, and how many were `readable` as a snapshot. They never claim a
write: a reply's one record is one append, and a diagnostic of a failed step
lands only where that record did not.

Collection follows the analytics sink alone: with `ANALYTICS_LOG_PATH` off,
no attachment is decoded, redacted, or written. It needs no usage parse, no
trajectory sink, and no database; nothing reads an observation back, and a
lost one -- a refused append, a crash between a run and its record -- is
lost: no export, checkpoint, or agent run is owed for it.
"""
from __future__ import annotations

import contextlib
from enum import StrEnum
from pathlib import Path

from orchestrator.observability.analytics import config as analytics_config, sink
from orchestrator.observability.analytics.observations import attachments, records, redaction


class Step(StrEnum):
    """The steps one reply's recording passes through, each spelled as the category its failure is diagnosed as."""

    PARSE = "parse_failed"
    REDACTION = "redaction_failed"
    SERIALIZATION = "serialization_failed"
    APPEND = "append_failed"


def sink_path() -> Path | None:
    """The file observations are written to: None where the analytics sink is off, or where that cannot be read.

    Raises nothing: a lookup that fails is warned of once, and nothing is
    recorded behind it. The warning is attempted once and its own failure lost
    with the observation.
    """
    try:
        return analytics_config.live_settings().log_path
    except Exception as error:  # noqa: BLE001 - an observation is lost, never the run that returned it
        failure = type(error).__name__
    with contextlib.suppress(Exception):
        sink.log.warning("analytics: could not read where observations are written (%s); recording none", failure)
    return None


def record_task_snapshot(run: records.ObservedRun, attachment: attachments.AttachmentLines, path: Path | None) -> None:
    """Record the snapshot from `attachment` or its diagnostic on the sink at `path`.

    `path` is what `sink_path` read; None records nothing and asks the reply
    nothing. Returns nothing and raises nothing: a recording that fails is a
    diagnostic, or a warning where the diagnostic cannot be written.
    """
    if path is None:
        return
    _Recording(run, path).record(attachment)


class _Recording:
    """One reply's recording: the step it is in, the counts it has reached, and the credentials it read."""

    def __init__(self, run: records.ObservedRun, path: Path) -> None:
        self._run = run
        self._path = path
        self._step = Step.PARSE
        self._counts: dict = {}
        self._credentials: redaction.Credentials | None = None

    def record(self, attachment: attachments.AttachmentLines) -> None:
        """Record `attachment`, diagnosing whatever step fails."""
        try:
            self._recorded(attachment)
        except Exception as error:  # noqa: BLE001 - an observation is lost, never the run that returned it
            self._diagnose(error)

    def _recorded(self, attachment: attachments.AttachmentLines) -> None:
        reading = attachments.read_task_snapshot(attachment)
        self._counts = {"found": reading.found, "readable": int(reading.description is not None)}
        self._step = Step.REDACTION
        self._credentials = redaction.Credentials.held()
        telemetry = self._credentials.sanitized(attachment.message, reading)
        self._step = Step.SERIALIZATION
        lines = self._lines(reading, telemetry)
        self._step = Step.APPEND
        sink.write_jsonl_lines(self._path, sink.ANALYTICS_FILE_LOCK, lines)

    def _lines(self, reading: attachments.SnapshotReading, telemetry: redaction.Telemetry) -> list[str]:
        """The snapshot's record where it read, else the diagnostic of the one problem that refused it, serialized."""
        admits = self._credentials.admits
        if telemetry.description is not None:
            return [records.serialized(records.task_snapshot_record(self._run, telemetry.description), admits)]
        return [
            records.serialized(records.diagnostic_record(
                self._run, problem.category.value, self._counts, excerpt=excerpt,
            ), admits)
            for problem, excerpt in zip(reading.problems, telemetry.excerpts, strict=True)
        ]

    def _diagnose(self, error: Exception) -> None:
        """Write the diagnostic a failed step earns; warn once, and only, where nothing more can be written.

        A refused append is that already: whatever it carried -- the snapshot
        or the diagnostic of a refused reply -- is lost, and a second append
        would be the retry nothing owes, so it is warned of and nothing else.
        """
        if self._step is Step.APPEND:
            self._warn(error, "nothing more was written")
            return
        try:
            self._write_diagnostic(error)
        except Exception as lost:  # noqa: BLE001 - the one warning a lost observation earns
            self._warn(error, f"its diagnostic could not be written either ({type(lost).__name__})")

    def _warn(self, error: Exception, rest: str) -> None:
        """Warn of a lost observation by the issue number, the charge ordinal, and the failures' types.

        A record can be lost because a field of it held a credential, so of
        the run only its two integers are repeated here, never a text field
        such as the nonce. The warning is attempted once, and a logger that
        fails loses it with the observation, never the run.
        """
        invocation = self._run.invocation
        with contextlib.suppress(Exception):
            sink.log.warning(
                "issue=#%d analytics: lost the task snapshot of the invocation charged %d to %s (%s); %s",
                invocation.issue, invocation.ordinal, self._step.value, type(error).__name__, rest,
            )

    def _write_diagnostic(self, error: Exception) -> None:
        """Write a failed step's diagnostic, held to the same last look at its line as any record."""
        diagnostic = records.diagnostic_record(
            self._run, self._step.value, self._counts, error=type(error).__name__,
        )
        # Read again where the step reading them never ran.
        credentials = self._credentials or redaction.Credentials.held()
        line = records.serialized(diagnostic, credentials.admits)
        sink.write_jsonl_lines(self._path, sink.ANALYTICS_FILE_LOCK, (line,))
