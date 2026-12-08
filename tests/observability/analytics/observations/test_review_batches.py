# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one reviewer's verdict is recorded as: its review batch, and one record per numbered finding.

An approval is a batch of none, and feedback not numbered from 1, in order,
in ASCII digits, and outside code keeps the items that read and says what did
not. That the same words in a later live review are that review's findings is
in `tests/workflow/stages/validating/test_review_observations.py`.
"""
from __future__ import annotations

import os
from dataclasses import replace
from types import MappingProxyType
from unittest.mock import patch

from orchestrator.observability.analytics import settings as analytics_settings
from orchestrator.observability.analytics.observations import findings
from tests.observability.analytics.observations import observation_test_support as _support

_REF = _support.REVIEW_REF

_FIRST = "1. The flag is never read.\n   It is parsed and dropped."
_SECOND = "2. The docs name the wrong default."

# A change request's feedback: two items, the first wrapping onto an indented
# line, then the follow-ups a review closes on below them.
_FEEDBACK = f"{_FIRST}\n{_SECOND}\n\nFollow-ups:\n\n- Rename the flag later."

# What every record of the review names beside its own fields.
_COMMON = MappingProxyType({
    "repo": _support.REPO,
    "issue": _support.ISSUE,
    "stage": "validating",
    "observation_version": 1,
    _support.SOURCE_FIELD: _support.SOURCE,
    "route": "validating",
    "requirements_revision": _support.HANDED,
    "task_ref": _support.TASK_REF,
    "review_ref": _REF,
})

_DIAGNOSTICS = "diagnostics"

_CATEGORY = "category"

_COUNT = "count"

# What an approval's batch counts: none collected, none left out, nothing to diagnose.
_APPROVED = MappingProxyType({"verdict": "approved", _COUNT: 0, "omitted": 0, _DIAGNOSTICS: None})

_MALFORMED = "malformed"


def _stopped(category: str, line: int, expected: int, found: int | None = None) -> list:
    """The one diagnostic of a reading stopped at `line` (from 1), expecting `expected`, finding `found` if numbered."""
    problem = {_CATEGORY: category, "line": line, "expected": expected, "found": found}
    return [{key: known for key, known in problem.items() if known is not None}]


# Feedback that does not number its items as asked, or holds code beside
# them, the items that read, and the diagnostics the batch records: an
# unnumbered list, one numbered in digits Markdown reads as text, a gapped
# one, one wholly fenced, a numbered list quoted in a fence inside an item,
# which numbers nothing, an item whose fence opens after its marker, one a
# heading at the margin ends with no blank line above it, items marked `1)`
# as Markdown also lists them -- alone, or past two marked as asked -- a
# zero-padded number, a bullet the list runs into with no blank line, a
# divider between two items, which ends the first, with LF or CRLF line ends,
# a number set in short of the item above's text -- where it starts past one
# space, two, a tab, or none -- and one set in as far, which nests in it.
_FENCED_INSIDE = "1. The docs say:\n\n   ```\n   1. Run it.\n   2. Stop.\n   ```"
_FENCE_ON_MARKER = "1. ```text\n   sample\n   ```"
_MISREAD = (
    ("unnumbered", "- The flag is never read.", (), [{_CATEGORY: "unnumbered"}]),
    ("non-ASCII digits", "\u0661. The flag is never read.", (), [{_CATEGORY: "unnumbered"}]),
    (
        "gapped",
        "1. First.\n2. Second.\n4. Fourth.\n5. Fifth.",
        ("1. First.", "2. Second."),
        _stopped("out_of_order", 3, 3, 4),
    ),
    ("fenced", "```\n1. First.\n2. Second.\n```", (), [{_CATEGORY: "fenced"}]),
    ("fenced inside an item", f"{_FENCED_INSIDE}\n2. Second.", (_FENCED_INSIDE, "2. Second."), None),
    ("fence opened after the marker", f"{_FENCE_ON_MARKER}\n2. Second.", (_FENCE_ON_MARKER, "2. Second."), None),
    ("heading below an item", "1. First.\n## Follow-ups:\n\n- Later.", ("1. First.",), None),
    ("parenthesized", "1) First.\n2) Second.", (), _stopped(_MALFORMED, 1, 1, 1)),
    (
        "parenthesized past two items",
        "1. Sort.\n2. Import.\n\n3) Export.",
        ("1. Sort.", "2. Import."),
        _stopped(_MALFORMED, 4, 3, 3),
    ),
    ("zero-padded", "1. Keep.\n02. Drop.", ("1. Keep.",), _stopped(_MALFORMED, 2, 2, 2)),
    ("bullet run into", "1. Keep it.\n- Drop it.", ("1. Keep it.",), _stopped(_MALFORMED, 2, 2)),
    ("divider between items", "1. Keep.\n- - -\n2. Drop.", ("1. Keep.", "2. Drop."), None),
    ("CRLF divider between items", "1. Keep.\r\n- - -\r\n2. Drop.", ("1. Keep.", "2. Drop."), None),
    ("number set in", "1. Keep it.\n 2. Drop it.", ("1. Keep it.",), _stopped(_MALFORMED, 2, 2, 2)),
    ("number set in short of wider text", "1.  Sort.\n   2. Drop.", ("1.  Sort.",), _stopped(_MALFORMED, 2, 2, 2)),
    ("number set in under a tab", "1.\tSort.\n   2. Drop.", ("1.\tSort.",), _stopped(_MALFORMED, 2, 2, 2)),
    ("number set in under no text", "1.\n  2. Drop.", ("1.",), _stopped(_MALFORMED, 2, 2, 2)),
    ("number nested", "1. Sort.\n   1. Sub.\n2. Import.", ("1. Sort.\n   1. Sub.", "2. Import."), None),
)


def _without_ts(record: dict) -> dict:
    return {key: field for key, field in record.items() if key != "ts"}


def _finding(position: int, text: str) -> dict:
    """The record of the finding numbered `position`, kept whole."""
    finding = {_support.TEXT: text, _support.CHARS: len(text), _support.TRUNCATED: False}
    return {
        **_COMMON,
        _support.EVENT: _support.FINDING,
        "finding_ref": f"{_REF}#{position}",
        "position": position,
        "finding": finding,
    }


def _texts(recorded: list[dict]) -> tuple:
    """The text of every finding recorded, in order."""
    shown = (record["finding"] for record in recorded[1:])
    return tuple(finding[_support.TEXT] for finding in shown)


class ReviewBatchTest(_support.SinkCase):
    """A change request's batch and findings, an approval's empty batch, and feedback that does not read."""

    def test_a_change_request_records_its_findings(self) -> None:
        report = dict(zip(("pr_number", "report_revision", "content_revision"), _support.REVIEWED_REPORT))
        batch = {
            **_COMMON,
            _support.EVENT: _support.BATCH,
            "verdict": "changes_requested",
            "head": _support.REVIEWED_HEAD,
            "report": report,
            _COUNT: 2,
            "omitted": 0,
        }
        first, second = _finding(1, _FIRST), _finding(2, _SECOND)
        recorded = list(map(_without_ts, self.record_review(_FEEDBACK)))
        self.assertEqual(recorded, [batch, first, second])

    def test_an_approval_is_an_empty_batch(self) -> None:
        recorded = self.record_review("", replace(_support.REVIEW, verdict="approved"))
        self.assertEqual(len(recorded), 1)
        counted = {key: recorded[0].get(key) for key in _APPROVED}
        self.assertEqual(counted, _APPROVED)

    def test_misread_feedback_keeps_what_did_read(self) -> None:
        for name, feedback, read, diagnosed in _MISREAD:
            with self.subTest(name):
                self.path.unlink(missing_ok=True)
                recorded = self.record_review(feedback)
                self.assertEqual(recorded[0][_COUNT], len(read))
                self.assertEqual(recorded[0].get(_DIAGNOSTICS), diagnosed)
                self.assertEqual(_texts(recorded), read)

    def test_a_credential_in_a_finding_is_masked(self) -> None:
        secret = "review-secret-0123456789abcdef"
        with patch.dict(os.environ, {"ANALYTICS_TEST_REVIEW_TOKEN": secret}):
            recorded = self.record_review(f"1. The log prints {secret} in full.")
        self.assertEqual(_texts(recorded), ("1. The log prints *** in full.",))
        self.assertNotIn(secret, self.path.read_text(encoding="utf-8"))

    def test_a_disabled_sink_reads_no_feedback(self) -> None:
        with (
            patch.object(analytics_settings, "ANALYTICS_LOG_PATH", None),
            patch.object(findings, "read_findings") as reads,
        ):
            self.record_review(_FEEDBACK)
            reads.assert_not_called()
        self.assertEqual(self.written(), [])
