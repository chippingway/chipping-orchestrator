# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a reply's finding-assessments line records against the findings its prompt delivered.

Each valid entry is one `finding_assessment`, and each invalid one, or each
delivered item left out, a diagnostic naming its finding, the valid kept
beside it; a line refused whole,
a reply with none where findings were delivered, and a line where none were
each write one diagnostic and score nothing. A failing step is a diagnostic,
and a sink that is off writes nothing.
"""
from __future__ import annotations

import os
import sys
from dataclasses import replace
from functools import partial
from types import MappingProxyType
from unittest.mock import MagicMock, patch

from orchestrator.observability.analytics.observations import assessment_recording, assessments, findings, recorder
from orchestrator.workflow.engine import developer_reply, review_findings_fences
from tests.observability.analytics.observations import observation_test_support as _support

_DELIVERED = assessments.DeliveredFindings(_support.REVIEW_REF, 8, _support.REVIEWED_HEAD, _support.REVIEWED_REPORT)
_HEADER = "ANALYTICS: finding-assessments v1"
_KIND = "finding-assessments"
_FINDING_REF = "finding_ref"
_INVALID = "score_invalid"
_SECRET = "assessment-secret-value"
_COUNTED = assessments.DeliveredFindings.of
_UNREAD = RuntimeError("cannot read")

# One entry of each kind for the eight items delivered, and a ninth no prompt delivered.
_MIXED = f"""{_HEADER} {{"1": {{"score": 5, "explanation": "Real."}}, "2": {{"explanation": "None."}},
 "3": {{"score": true, "explanation": "Bool."}}, "4": {{"score": "4", "explanation": "Text."}},
 "5": {{"score": 4.0, "explanation": "Float."}}, "6": {{"score": 6, "explanation": "Range."}},
 "7": {{"score": 2}}, "8": {{"score": 1, "explanation": "Wrong."}}, "9": {{"score": 3, "explanation": "Extra."}}}}"""

# Entries for item 1 that disagree, for item 2 that agree in another member order, a third item, and entries
# for item 4 that disagree only in shape: an object, and an array of its name-value pairs.
_CONFLICT = f"""{_HEADER} {{"1": {{"score": 4, "explanation": "a"}}, "2": {{"score": 3, "explanation": "b"}},
 "1": {{"score": 2, "explanation": "a"}}, "2": {{"explanation": "b", "score": 3}},
 "3": {{"score": 5, "explanation": "c"}}, "4": {{"score": 4, "explanation": "d"}},
 "4": [["explanation", "d"], ["score", 4]]}}"""

# A score past the digits `int` converts, beside a valid entry.
_DIGITS = 4300
_NINES = "9" * (_DIGITS + 1)
_HUGE = f"""{_HEADER} {{"1": {{"score": {_NINES}, "explanation": "a"}},
 "2": {{"score": 5, "explanation": "b"}}}}"""

# Values nested deeper than Python recurses: an entry with no score, and two for one item.
_NEST = 2 * sys.getrecursionlimit()
_DEEP = "0".join(("[" * _NEST, "]" * _NEST))
_NESTED = f"""{_HEADER} {{"1": {{"explanation": {_DEEP}}}, "2": {{"score": 4, "explanation": "b"}},
 "3": {_DEEP}, "3": {_DEEP}}}"""

_ONE = f'{_HEADER} {{"1": {{"score": 4, "explanation": "Off by one, logged {_SECRET}."}}}}'
_NAN = f'{_HEADER} {{"1": {{"score": 4, "explanation": "a"}}, "2": {{"score": 5, "explanation": NaN}}}}'

# What a record of `_ONE` names of its finding, and of the review that finding is in.
_FIELDS = (_FINDING_REF, "score", "rubric_version", "task_ref")
_REVIEWED_FIELDS = ("review_ref", "head", "report")
_REPORT_FIELDS = ("pr_number", "report_revision", "content_revision")
_TWO = "1. One.\n2. Two.\n\nNotes."


def _ref(position: int | None) -> str | None:
    return None if position is None else f"{_support.REVIEW_REF}#{position}"


# Which category each unscored item of `_MIXED` is diagnosed with, and the finding it names.
_CATEGORIES = ("score_missing", _INVALID, _INVALID, _INVALID, _INVALID, "explanation_missing", "undelivered")
_POSITIONS = (2, 3, 4, 5, 6, 7, None)
_UNSCORED = tuple(zip(_CATEGORIES, map(_ref, _POSITIONS), strict=True))
_READ = MappingProxyType({"delivered": 8, "found": 1, "entries": 9, "scored": 2})

# Lines some of whose items are unscored, the items delivered, and each record's category, None where kept, beside its
# finding: one of them leaves the second of two delivered items out.
_CONFLICTED = (
    (None, _ref(2)), (None, _ref(3)),
    ("conflicting", _ref(1)), ("conflicting", _ref(4)),
)
_OVERSIZED = ((None, _ref(2)), (_INVALID, _ref(1)))
_DEEPLY = (
    (None, _ref(2)),
    ("score_missing", _ref(1)), ("conflicting", _ref(3)),
)
_LEFT_OUT = ((None, _ref(1)), ("score_missing", _ref(2)))
_PARTLY = (
    ("disagreeing entries", _CONFLICT, replace(_DELIVERED, count=4), _CONFLICTED),
    ("a score int refuses", _HUGE, replace(_DELIVERED, count=2), _OVERSIZED),
    ("values nested past recursion", _NESTED, replace(_DELIVERED, count=3), _DEEPLY),
    ("a delivered item left out", _ONE, replace(_DELIVERED, count=2), _LEFT_OUT),
)

# A reply refused whole, and the one diagnostic each writes with the items its prompt delivered.
_REFUSED = (
    ("no line", "", _DELIVERED, ("missing", 8)),
    ("no line for a request numbering none", "", replace(_DELIVERED, count=0), ("missing", 0)),
    ("a line nobody asked for", _ONE, None, ("unrequested", 0)),
    ("two lines", f"{_HEADER} {{}}\n{_HEADER} {{}}", _DELIVERED, ("duplicate", 8)),
    ("two lines nobody asked for", f"{_ONE}\n{_ONE}", None, ("duplicate", 0)),
    ("a second at another version", f"{_ONE}\nANALYTICS: {_KIND} v2 []", _DELIVERED, ("duplicate", 8)),
    ("no object", f'{_HEADER} ["1", 4]', _DELIVERED, ("malformed", 8)),
    ("a constant JSON lacks", _NAN, _DELIVERED, ("malformed", 8)),
    ("another version", _ONE.replace(" v1 ", " v2 "), _DELIVERED, ("unsupported", 8)),
)


def _named(rows: list[dict], *keys: str) -> list[tuple]:
    """Each of `rows` as its `keys` name it, an absent one as None."""
    return [tuple(row.get(key) for key in keys) for row in rows]


def _diagnosed(rows: list[dict]) -> list[tuple]:
    """Each of the diagnostics `rows` as its category and the items its prompt delivered."""
    categories = [row[_support.CATEGORY] for row in rows]
    delivered = [row[_support.COUNTS]["delivered"] for row in rows]
    return list(zip(categories, delivered, strict=True))


class FindingAssessmentRecordTest(_support.SinkCase):
    """The records one reply's scores are written as."""

    def assess(self, preamble: str, delivered=_DELIVERED) -> list[dict]:
        attachment = developer_reply.frame(_support.reply(preamble)).attachment
        assessment_recording.record_assessments(_support.RUN, delivered, attachment, recorder.sink_path())
        return self.written()

    def test_valid_entries_beside_invalid_ones(self) -> None:
        written = self.assess(_MIXED.replace("\n", ""))
        diagnosed = written[2:]
        scored = _named(written[:2], "position", "score")
        self.assertEqual(scored, [(1, 5), (8, 1)])
        self.assertEqual(_named(diagnosed, _support.CATEGORY, _FINDING_REF), list(_UNSCORED))
        self.assertEqual({row["item"] for row in diagnosed}, {_KIND})
        self.assertEqual(written[-1][_support.COUNTS], _READ)

    def test_a_record_names_finding_and_response(self) -> None:
        with patch.dict(os.environ, {"ANALYTICS_TEST_ASSESSMENT_TOKEN": _SECRET}):
            written = self.assess(_ONE, replace(_DELIVERED, count=1))
        report = dict(zip(_REPORT_FIELDS, _support.REVIEWED_REPORT, strict=True))
        reviewed = [(_support.REVIEW_REF, _support.REVIEWED_HEAD, report)]
        self.assertEqual(_named(written, *_REVIEWED_FIELDS), reviewed)
        named = [(_ref(1), 4, 1, _support.TASK_REF)]
        self.assertEqual(_named(written, *_FIELDS), named)
        self.assertEqual(_named(written, "event", "observation_version"), [("finding_assessment", 1)])
        self.assertEqual(written[0]["explanation"][_support.TEXT], "Off by one, logged ***.")
        self.assertEqual(written[0][_support.SOURCE_FIELD], dict(_support.SOURCE))

    def test_an_unscored_item_leaves_the_others_kept(self) -> None:
        self.addCleanup(sys.set_int_max_str_digits, sys.get_int_max_str_digits())
        sys.set_int_max_str_digits(_DIGITS)
        for name, preamble, delivered, records in _PARTLY:
            with self.subTest(name):
                self.path.unlink(missing_ok=True)
                written = self.assess(preamble.replace("\n", ""), delivered)
                self.assertEqual(tuple(_named(written, _support.CATEGORY, _FINDING_REF)), records)

    def test_a_refused_reply_scores_nothing(self) -> None:
        for name, preamble, delivered, diagnosed in _REFUSED:
            with self.subTest(name):
                self.path.unlink(missing_ok=True)
                written = self.assess(preamble, delivered)
                self.assertEqual(_diagnosed(written), [diagnosed])

    def test_a_failed_step_is_a_diagnostic(self) -> None:
        with patch.object(assessments, "read_assessments", side_effect=_UNREAD):
            written = self.assess(_MIXED.replace("\n", ""))
        failed = _named(written, _support.CATEGORY, "error", "item")
        self.assertEqual(failed, [("parse_failed", "RuntimeError", _KIND)])

    def test_an_off_sink_writes_nothing(self) -> None:
        attachment = developer_reply.frame(_support.reply(_ONE)).attachment
        assessment_recording.record_assessments(_support.RUN, _DELIVERED, attachment, None)
        self.assertEqual(self.written(), [])


class DeliveredFindingsTest(_support.SinkCase):
    """What a prompt quoting a change request delivers, and that a count which cannot be read delivers nothing."""

    def test_counted_as_the_review_batch_reads_them(self) -> None:
        reading = partial(partial, findings.read_findings, code_blocks=review_findings_fences.markdown_code_blocks)
        counted = _COUNTED(_support.named_review, reading(_TWO))
        self.assertEqual(counted, assessments.DeliveredFindings(_support.REVIEW_REF, 2))
        unnumbered = _COUNTED(_support.named_review, reading("Looks fine."))
        self.assertEqual(unnumbered, replace(counted, count=0))
        self.assertIsNone(_COUNTED(_support.named_review, MagicMock(side_effect=_UNREAD)))
