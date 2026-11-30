# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one reply's task snapshot is recorded as on the analytics sink.

A snapshot names its source invocation whole, the road it came down, what
the reply's report outcome read as, the requirements revision its prompt was
handed, and the task reference a reviewer of a report stamped with that
revision names it by; a reply with no snapshot is one diagnostic naming the
item, its category, the attachment lines found and readable, and a bounded
excerpt where there are lines. The records ride the
sink's own encoding into the database's `extras` -- a character `jsonb`
refuses written as the replacement character -- and a sink that is off reads
nothing at all.
"""
from __future__ import annotations

import json
import unittest
from dataclasses import replace
from types import MappingProxyType
from unittest.mock import patch

from orchestrator.observability.analytics import settings as analytics_settings
from orchestrator.observability.analytics.observations import attachments
from orchestrator.observability.analytics.sync import records as sync_records, rows
from tests.observability.analytics.observations import observation_test_support as _support
from tests.support import task_snapshots

_DIAGNOSTIC = "observation_diagnostic"

# How much of a reply a subtest names it by.
_SHOWN = 20
_ATTACHMENT_KIND = "task-snapshot"
_TASK_REF = "task_ref"
_REVISION = "requirements_revision"

# What every record names beside its own fields.
_VERDICT = "report_outcome"
_COMMON = MappingProxyType({
    "repo": _support.REPO,
    "issue": _support.ISSUE,
    "stage": _support.STAGE,
    "observation_version": 1,
    _support.SOURCE_FIELD: _support.SOURCE,
    "route": "implementation",
    _VERDICT: _support.READY,
    _REVISION: _support.HANDED,
    _TASK_REF: _support.TASK_REF,
})


def _without_ts(record: dict) -> dict:
    return {key: field for key, field in record.items() if key != "ts"}


def _whole(text: str) -> dict:
    """A text a record kept whole."""
    return {_support.TEXT: text, _support.CHARS: len(text), _support.TRUNCATED: False}


def _diagnostic(category: str, found: int, excerpt: str) -> dict:
    """The diagnostic `found` refused lines shown as `excerpt` become, beside everything every record names."""
    return {
        **_COMMON,
        _support.EVENT: _DIAGNOSTIC,
        "item": _ATTACHMENT_KIND,
        _support.CATEGORY: category,
        _support.COUNTS: {"found": found, "readable": 0},
        _support.EXCERPT_FIELD: _whole(excerpt),
    }


# A refused line, and two lines where one alone would read.
_MALFORMED_LINE = "ANALYTICS: task-snapshot v1 {broken"
_FIRST = task_snapshots.snapshot_line("first")
_SECOND = task_snapshots.snapshot_line("second")

# Replies with no snapshot, and the one diagnostic each becomes.
_REFUSED = (
    (_support.reply(f"Done.\n{_MALFORMED_LINE}"), _diagnostic("malformed", 1, _MALFORMED_LINE)),
    (
        _support.reply(_FIRST, f"{_support.OUTCOME}{_SECOND}\n"),
        {**_diagnostic("duplicate", 2, f"{_FIRST}\n{_SECOND}"), _VERDICT: "malformed"},
    ),
)

# What a record writes for a character `jsonb` refuses.
_REPLACED = "\ufffd"

# Lines decoding to, or carrying, a NUL and a lone surrogate, and the field each lands in.
_UNSTORABLE = (
    (task_snapshots.snapshot_line("Describe this task.\x00\ud800"), _support.DESCRIPTION_FIELD),
    ("ANALYTICS: task-snapshot v1 {broken \x00 and \ud800", _support.EXCERPT_FIELD),
)

# Replies carrying no attachment line, and what each one's outcome reads as:
# prose escaped deeper than redaction searches included, since with no text
# to show nothing of the reply is searched.
_DEEP_RUN = "\\" * 1024
_DEEP_PROSE = f"An escaped example: {_DEEP_RUN}"
_UNATTACHED = (
    (_support.reply("Done."), _support.READY),
    ("A question?", _support.NO_MARKER),
    (_DEEP_PROSE, _support.NO_MARKER),
)


class SnapshotRecordTest(_support.SinkCase):
    """A snapshot's record, and every problem's diagnostic."""

    def test_a_snapshot_names_its_source_and_task(self) -> None:
        recorded = self.record(_support.reply(f"Done.\n{task_snapshots.snapshot_line()}"))
        expected = {
            **_COMMON,
            _support.EVENT: "task_snapshot",
            "attachment_version": 1,
            _support.DESCRIPTION_FIELD: _whole(task_snapshots.DESCRIPTION),
        }
        self.assertEqual([_without_ts(record) for record in recorded], [expected])

    def test_an_unknown_identity_stays_unknown(self) -> None:
        # A cycle or comment the identity could not read is null, never a
        # guess; a road holding no revision names no task reference.
        damaged = replace(_support.INVOCATION, comment=None, cycle=None)
        unknown = replace(_support.RUN, invocation=damaged, requirements_revision=None, report_requirements=None)
        snapshot = self.record(_support.reply(task_snapshots.snapshot_line()), unknown)[0]
        source = snapshot[_support.SOURCE_FIELD]
        self.assertEqual((source["comment"], source["cycle"]), (None, None))
        self.assertNotIn(_REVISION, snapshot)
        self.assertNotIn(_TASK_REF, snapshot)

    def test_a_refused_reply_is_one_diagnostic(self) -> None:
        # One refused line is excerpted; two lines -- one above the outcome
        # that would read, one after it -- are a duplicate, excerpted together,
        # and no snapshot.
        for message, expected in _REFUSED:
            with self.subTest(category=expected[_support.CATEGORY]):
                self.path.unlink(missing_ok=True)
                run = replace(_support.RUN, report_outcome=expected[_VERDICT])
                recorded = [_without_ts(record) for record in self.record(message, run)]
                self.assertEqual(recorded, [expected])

    def test_a_missing_snapshot_has_no_excerpt(self) -> None:
        # Whatever the reply ends on: a question is asked for one too.
        for message, outcome in _UNATTACHED:
            with self.subTest(message=message[:_SHOWN]):
                self.path.unlink(missing_ok=True)
                missing = self.record(message, replace(_support.RUN, report_outcome=outcome))[0]
                read = (missing[_support.CATEGORY], missing[_support.COUNTS], missing[_VERDICT])
                self.assertEqual(read, ("missing", {"found": 0, "readable": 0}, outcome))
                self.assertNotIn(_support.EXCERPT_FIELD, missing)

    def test_records_ride_the_sink_encoding(self) -> None:
        # Each line is the canonical encoding the sync hashes, so a replay of
        # the same line deduplicates; what no column names lands in `extras`.
        self.record(_support.reply(f"Done.\n{task_snapshots.snapshot_line()}"))
        line = self.path.read_text(encoding="utf-8").splitlines()[0]
        prepared, refusal = rows.prepare_record(line)
        self.assertIsNone(refusal)
        self.assertEqual(sync_records.canonical_json(json.loads(line)), line)
        columns, extras = prepared.columns, prepared.extras
        self.assertEqual(columns[_support.EVENT], "task_snapshot")
        self.assertEqual(columns["stage"], _support.STAGE)
        self.assertEqual(
            (extras[_support.SOURCE_FIELD], extras[_TASK_REF], extras[_support.DESCRIPTION_FIELD]),
            (_support.SOURCE, _support.TASK_REF, _whole(task_snapshots.DESCRIPTION)),
        )

    def test_a_disabled_sink_decodes_nothing(self) -> None:
        with (
            patch.object(analytics_settings, "ANALYTICS_LOG_PATH", None),
            patch.object(attachments, "read_task_snapshot") as decode,
        ):
            self.record(_support.reply(task_snapshots.snapshot_line()))
            decode.assert_not_called()
        self.assertEqual(self.written(), [])


class StorableTextTest(_support.SinkCase):
    """A NUL or a surrogate a description or an excerpt carries, replaced before the sink takes it."""

    def test_unstorable_characters_are_replaced(self) -> None:
        for line, field in _UNSTORABLE:
            with self.subTest(field=field):
                self.path.unlink(missing_ok=True)
                self.record(_support.reply(line))
                line = self.path.read_text(encoding="utf-8")
                prepared, refusal = rows.prepare_record(line)
                self.assertIsNone(refusal)
                text = prepared.extras[field][_support.TEXT]
                self.assertEqual(text.count(_REPLACED), 2)
                self.assertNotIn("\x00", text)


if __name__ == "__main__":
    unittest.main()
