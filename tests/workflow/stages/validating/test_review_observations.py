# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A live reviewer's verdict is recorded as the review its receipt digest names, and nothing else changes for it.

The same words returned in a later round over a later report are another
review; a fresh reviewer retried after its verdict's write was refused,
declaring no verification, is the same review in the same words and another
in other words, its own words the only ones posted; an approval is a batch of no findings under the digest its record
names, a return no tracked run produced records nothing, and with the sink
off or the recorder failing -- its digest included -- the verdict is posted,
handed over, and accounted as with it recording. That a lost post's recovery
and its replay to a fresh developer record nothing more is in
`test_review_feedback_recovery.py`.
"""
from __future__ import annotations

import contextlib
import unittest
from unittest.mock import patch

from orchestrator.observability.analytics.observations import findings
from orchestrator.workflow.engine import invocations as _invocations, review_verdict_records as _verdict_records
from orchestrator.workflow.stages.validating import feedback_posts as _feedback_posts, review_verdicts as _verdicts
from orchestrator.workflow.state import WorkflowLabel
from tests.support import task_snapshots as _sinks
from tests.workflow.fixtures import _agent
from tests.workflow.review_world import reviewer
from tests.workflow.stages.validating import (
    disposed_verdict_test_support as _disposed,
    resumed_verdict_test_support as _resumed,
    review_verdict_readings as _read,
    review_verdict_test_support as _world,
)

# How the sink stands while a reviewer returns: recording, off, or on with
# the recorder failing to read the feedback.
_RECORDING = "recording"
_OFF = "off"
_SINK_SETTINGS = (
    (_RECORDING, contextlib.nullcontext),
    (_OFF, contextlib.nullcontext),
    ("failing", lambda: patch.object(findings, "read_findings", side_effect=RuntimeError("cannot read"))),
)

# What an approval whose digest fails records, sink on or off: the batch
# alone, its diagnostics naming the failure, or nothing.
_DIGEST_FAILURES = (
    (True, [[{"category": "parse_failed", "error": "OSError"}]]),
    (False, []),
)


# What a fresh reviewer returns once its predecessor's verdict write was
# refused: the same feedback, or another first finding.
_RETRIES = (
    (_resumed.UNDECLARED_REQUEST, True),
    ("1. The suite hangs on the empty configuration; time it out.\n\nVERDICT: CHANGES_REQUESTED", False),
)


# A change request's two items, a lone carriage return between them, which
# Markdown breaks a line on; then how its return is invoked, and the texts and
# diagnostics it records: tracked, each item and none, or untracked, nothing.
_KEEP = "1. Preserve the existing flag."
_DOCUMENT = "2. Document its default."
_TWO_ITEMS = f"{_KEEP}\r{_DOCUMENT}"
_INVOKED = (
    ("tracked", contextlib.nullcontext, ([_KEEP, _DOCUMENT], [None])),
    ("untracked", lambda: patch.object(_invocations, "minted", return_value=None), ([], [])),
)

# How a pinned edit writing a returned verdict spells it.
_VERDICT_WRITTEN = '"review_returned_verdict": {'


class _RefusesTheVerdict:
    """`send`, a pinned edit, refusing every edit that writes a returned verdict."""

    def __init__(self, send) -> None:
        self._send = send

    def __call__(self, issue, body: str) -> str:
        if _VERDICT_WRITTEN in body:
            raise RuntimeError("returned verdict refused")
        return self._send(issue, body)


def _retried(case, retried: str) -> tuple:
    """The reviews `case` records, oldest first, and its feedback posts, once a fresh reviewer returns `retried`.

    The first reviewer returns the world's request, its verdict's write
    refused, so nothing waits and nothing is posted; the fresh one is handed
    to a developer who times out. Each is recorded as its own invocation, its
    one finding named by its review and the item's number.
    """
    refuses = _RefusesTheVerdict(case.github._send_pinned_edit)
    with patch.object(case.github, "_send_pinned_edit", refuses):
        case.validates(run_agent=[reviewer(_resumed.UNDECLARED_REQUEST)], **_disposed.ON_THE_HEAD)
    case.assertEqual((case.waiting(), case.feedback_posts()), (None, []))
    timed_out = _agent(session_id=_world.DEV_SESSION, timed_out=True)
    case.validates(run_agent=[reviewer(retried), timed_out], **_disposed.ON_THE_HEAD)
    invocations = [record["source"] for record in _sinks.reviews(case.sink)]
    case.assertNotEqual(invocations[0], invocations[-1])
    references = _references(case.sink)
    named = [f"{review}#1" for review in references[::2]]
    case.assertEqual(references[1::2], named)
    return references[::2], case.feedback_posts()


def _receipt_of(post: str) -> str:
    """The digest the receipt `post` closes on carries."""
    digest = post.partition("sha256=")[2]
    return digest.partition("-->")[0]


def _references(sink) -> list:
    """The reference of each review record on `sink`, oldest first: a batch's review's, a finding's own."""
    return [record.get("finding_ref", record["review_ref"]) for record in _sinks.reviews(sink)]


def _texts(sink) -> list:
    """The text of each finding recorded on `sink`, oldest first."""
    found = (record["finding"] for record in _sinks.reviews(sink) if "finding" in record)
    return [finding["text"] for finding in found]


def _diagnostics(sink) -> list:
    """The diagnostics of each review batch recorded on `sink`, oldest first."""
    return [record.get("diagnostics") for record in _sinks.reviews(sink) if "finding" not in record]


class ReviewObservationTest(_resumed.ResumedVerdictWorld, unittest.TestCase):
    """What a reviewer's return records, and that the request goes on the same whatever the sink does."""

    def setUp(self) -> None:
        super().setUp()
        self.sink = self.enterContext(_sinks.collection(True))
        self.analytics_sink = self.sink

    def test_a_later_review_names_its_own_findings(self) -> None:
        # The same findings returned again once a later report moved the
        # round on: each review is named by the receipt its verdict is
        # persisted under -- the first as its post carries it -- and its
        # finding by that receipt and the item's number.
        self.returns(_world.FAILED_REQUEST, **_disposed.fixing())
        posted = _receipt_of(self.feedback_posts()[-1])
        _read.settles_a_later_report(self)
        self.returns(_world.FAILED_REQUEST, **_disposed.fixing())
        held = _verdicts.read_returned_verdict(self.github.read_pinned_state(self.issue))
        later = _feedback_posts.receipt_digest(held)
        self.assertNotEqual(posted, later)
        named = [posted, f"{posted}#1", later, f"{later}#1"]
        self.assertEqual(_references(self.sink), named)
        self.assertEqual(_texts(self.sink), [_world.REQUESTED, _world.REQUESTED])

    def test_a_retry_is_named_by_what_it_returned(self) -> None:
        # A fresh reviewer after a refused verdict write, neither declaring
        # verification: the same feedback is the same review, other feedback
        # another -- and the one post carries the retry's words and receipt alone.
        for retried, same in _RETRIES:
            with self.subTest(same=same):
                self.setUp()
                reviews, posts = _retried(self, retried)
                self.assertEqual(len(reviews), 2)
                self.assertEqual(reviews[0] == reviews[1], same)
                self.assertEqual(len(posts), 1)
                self.assertEqual(_receipt_of(posts[0]), reviews[-1])
                self.assertIn(retried.partition("\n\n")[0], posts[0])
                self.assertEqual(_world.REQUESTED in posts[0], same)

    def test_an_approval_survives_a_failed_reference(self) -> None:
        # An approval posts nothing, so only analytics computes its digest: a
        # failure there, sink on or off, neither stops nor recounts it.
        for collects, diagnosed in _DIGEST_FAILURES:
            with self.subTest(collects=collects):
                self.setUp()
                self.analytics_sink = self.sink if collects else None
                with patch.object(_feedback_posts, "receipt_digest", side_effect=OSError("no digest")):
                    self.returns(_world.declared_run(), **_disposed.ON_THE_HEAD)
                self.assertEqual(self.labels(), (WorkflowLabel.DOCUMENTING,))
                self.assertEqual(self.spent(), (1, 1, _world.REVIEWER_TOKENS))
                self.assertEqual(_diagnostics(self.sink), diagnosed)

    def test_an_approval_is_an_empty_batch(self) -> None:
        self.holds_an_approval()
        held = _verdicts.read_returned_verdict(self.github.read_pinned_state(self.issue))
        recorded = _sinks.reviews(self.sink)
        self.assertEqual(len(recorded), 1)
        batch = recorded[0]
        self.assertEqual(
            (batch["verdict"], batch["review_ref"], batch["count"], batch["head"]),
            (_verdict_records.APPROVED, _feedback_posts.receipt_digest(held), 0, _world.HEAD),
        )

    def test_a_tracked_return_records_each_item(self) -> None:
        # The feedback is posted as returned either way.
        for name, invoked, recorded in _INVOKED:
            with self.subTest(name):
                self.setUp()
                with invoked():
                    self.returns(f"{_TWO_ITEMS}\n\nVERDICT: CHANGES_REQUESTED", **_disposed.fixing())
                posts = self.feedback_posts()
                self.assertEqual(len(posts), 1)
                self.assertIn(_TWO_ITEMS, posts[0])
                self.assertEqual((_texts(self.sink), _diagnostics(self.sink)), recorded)

    def test_a_request_goes_on_whatever_the_sink_does(self) -> None:
        # Recording, off, or failing: the same labels, findings posted and
        # handed to the one developer, and accounting.
        outcomes = {}
        for name, setting in _SINK_SETTINGS:
            with self.subTest(name):
                self.setUp()
                if name == _OFF:
                    self.analytics_sink = None
                with setting():
                    ran = self.returns(_world.FAILED_REQUEST, **_disposed.fixing())[_world.RUN_AGENT]
                handed = _disposed.handed_on(self, ran.call_args.args[1])
                outcomes[name] = (self.labels(), handed, ran.call_count, self.spent())
                self.assertEqual(outcomes[name], outcomes[_RECORDING])
                self.assertEqual(bool(_sinks.reviews(self.sink)), name != _OFF)
