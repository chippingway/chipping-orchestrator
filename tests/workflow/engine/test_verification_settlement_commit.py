# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The commit making verification evidence current, over a comment other roads keep writing.

A settling tick reads the pinned comment four times: to prepare the settlement
ahead of the post, ahead of the proof, behind the proof -- the reading the
settlement is composed over -- and to commit it. Each case lets another road
write right behind one of those readings, as a whole-record write over the
comment as that road reads it, and reads back the record, the artifacts on the
pull request, and what the next tick does.

A field the settlement owns none of -- a usage total, a watermark, another
road's comment on the ledger, a reviewer's verdict, a field no binary here
knows -- is kept as that road left it. A bound record it moves, however the
comment's JSON spells the move, refuses the commit: the move is kept, nothing
is declared current, the transaction stays owed, and the artifact is still
recorded as ours. A comment replaced, no longer parsing, or refused admission
holds the tick with nothing written over it, whichever write meets it -- the
settlement's commit or the artifact's ledger entry committed alone -- and every
refusal a guarded write can answer is one the tick holds or defers on. However
the commit was refused, a
later tick settles the one artifact once wherever the proof still holds. And
the room proved before the post reserves the artifact's ledger entry against
the ledger as it stands, so a slot another road took since posts nothing.

A record nesting as deep as admission takes settles like any other.
"""
from __future__ import annotations

import itertools
import json
import unittest
from types import MappingProxyType
from unittest.mock import patch

from orchestrator.github.pinned_comments import GitHubStateMixin
from orchestrator.github.pinned_state import SCHEMA_VERSION_KEY, PinnedState
from orchestrator.github.pinned_wire_format import MAX_PINNED_BODY, pinned_state_body
from orchestrator.workflow.engine import (
    pinned_commit_models as _commit_models,
    report_records as _report_records,
    review_subjects as _review_subjects,
    verification_durable as _durable,
    verification_record_state as _record_state,
    verification_records as _records,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.engine.report_evidence_models import ReportEvidenceVerdict
from tests.workflow.engine import evidence_road_test_support as road, verification_evidence_test_support as support

# The reading the settlement is composed over, and the one its commit takes.
_COMPOSED_OVER = 3
_COMMITTED_OVER = 4

# The client's pinned-state roads taken from the production client: the
# reader, the whole-state writer, and the two requests the strict edit makes.
_PRODUCTION_PINNED_ROADS = ("read_pinned_state", "write_pinned_state", "_pinned_comment", "_send_pinned_edit")

# Where a comment is spoiled under a settlement, and whether a push during the
# post refused the binding first: behind the reading the settlement is composed
# over, behind the commit's own reading, and behind the reading a refused
# binding leaves the artifact's ledger entry over.
_SPOILING_WINDOWS = ((_COMPOSED_OVER, False), (_COMMITTED_OVER, False), (_COMPOSED_OVER, True))


def _unsupports(case) -> None:
    """The pinned comment edited in place into its record under a version this build refuses."""
    reading = case.gh.read_pinned_state(case.issue)
    refused = {**reading.state_data, SCHEMA_VERSION_KEY: 2}
    case.gh.seed_state(case.issue, raw=True, **refused)
    case.gh._pinned[case.issue.number].comment_id = reading.comment_id


# What spoils the comment under a settlement: replaced by another carrying the
# same record, edited into something that does not parse, or edited into its
# record under a version this build refuses.
_SPOILERS = MappingProxyType({"replaced": road.repins, "unparsed": road.unparses, "unsupported": _unsupports})

_APPROVAL_RECORDED = road.Move(
    "an approval recorded", _review_subjects.APPROVED_SUBJECT, lambda case: case.subject.recorded(),
)

# Every bound record another road can move, and whether a later tick's proof
# still settles over the move: a developer report recorded, the review subject
# removed, an approval recorded or written `null` where none was, and the pull
# request repointed or the same number spelled as a float. The approvals
# settle on a later tick; every other move is one the proof refuses there too
# -- a report owed, a subject gone, a pull request it does not pin.
_BOUND_MOVES = (
    (road.Move(
        "a later report recorded", _report_records.PENDING_REPORT,
        lambda _case: {"receipt": f"issue-{support.ISSUE_NUMBER}-report-2"},
    ), False),
    (road.Move("the review subject removed", _review_subjects.REVIEW_SUBJECT, lambda _case: road.GONE), False),
    (_APPROVAL_RECORDED, True),
    (road.Move("an approval written null", _review_subjects.APPROVED_SUBJECT, lambda _case: None), True),
    (road.Move("the pull request repointed", "pr_number", lambda _case: support.PR_NUMBER + 1), False),
    (road.Move("the pull request as a float", "pr_number", lambda _case: float(support.PR_NUMBER)), False),
)


class IndependentUpdatesTest(unittest.TestCase, support.VerificationEvidenceCase):
    """What another road writes beside a settlement is kept, whenever it lands."""

    def setUp(self) -> None:
        support.VerificationEvidenceCase.setUp(self)

    def test_another_roads_fields_are_kept(self) -> None:
        # Behind the reading the settlement is composed over, its commit reads
        # the fields afresh and lands over them. Behind the commit's own
        # reading, the edit finds the comment moved and sends nothing: the
        # transaction stays owed with the artifact recorded as ours, and the
        # next tick settles it. Either way the fields are kept as written,
        # the ledger holds that road's comment and the artifact, and one
        # artifact is on the pull request.
        for number, settled in ((_COMPOSED_OVER, True), (_COMMITTED_OVER, False)):
            with self.subTest(number=number):
                self.setUp()
                pending = self.record()

                self.assertFalse(road.Behind(self, number, road.writes_bookkeeping).reconciles())
                self.assertEqual(self.state.state_data, self.gh.pinned_data(support.ISSUE_NUMBER))
                self.assertEqual(_record_state.carries_pending_evidence(self.state), not settled)
                if not settled:
                    self.assertFalse(self.reconcile())

                record = self.gh.pinned_data(support.ISSUE_NUMBER)
                current = _settlement.read_current_evidence(self.state)
                self.assertEqual(current.receipt, pending.receipt)
                self.assertEqual(self.artifacts(), [pending.artifact])
                self.assertEqual({**record, **road.INDEPENDENT}, record)
                self.assertLessEqual(
                    {road.ANOTHER_ROADS_COMMENT, current.comment_id}, set(record[support.LEDGER]),
                )


    def test_the_artifacts_slot_is_reserved_afresh(self) -> None:
        # After this tick read the comment, another road records a comment at
        # the very id the tick's reading would reserve for the artifact, and
        # fills the comment to where the settlement and the invalidation behind
        # it fit only if that reservation costs nothing. Reserved against the
        # ledger as it stands, the artifact's entry still takes a slot of its
        # own, so nothing is posted or written and the transaction stays owed.
        pending = self.record()
        filled = PinnedState(comment_id=self.state.comment_id, state_data=dict(self.state.state_data))
        filled.set(road.FILLER, "")
        invalidated = PinnedState(state_data=dict(_record_state.settled_payload(filled, pending)))
        self.assertTrue(_settlement.retire_current_evidence(invalidated))
        room = MAX_PINNED_BODY - len(pinned_state_body(invalidated.state_data))
        filled.set(road.FILLER, "y" * room)
        filled.set(support.LEDGER, invalidated.get(support.LEDGER))
        self.gh.write_pinned_state(self.issue, filled)
        writes = self.gh.write_state_calls

        with self.assertLogs(support.WORKFLOW_LOG, "WARNING"):
            self.assertFalse(self.reconcile(self.state))

        self.assertEqual((self.artifacts(), self.gh.write_state_calls), ([], writes))
        self.assertEqual(_record_state.read_pending_evidence(self.gh.read_pinned_state(self.issue)), pending)

    def test_a_record_nested_to_the_bound_settles(self) -> None:
        # On the production pinned roads, so the comment is read, admitted,
        # and edited as a deployed poller's is. The settlement is composed and
        # committed over a record nesting as deep as admission takes as over
        # any other: the one artifact is published and made current, and the
        # nested field is kept as that road spelled it.
        for pinned_road in _PRODUCTION_PINNED_ROADS:
            production = getattr(GitHubStateMixin, pinned_road)
            self.enterContext(patch.object(type(self.gh), pinned_road, production))
        pending = self.record()
        road.NESTED.lands(self)

        self.assertFalse(self.reconcile())

        kept = self.gh.read_pinned_state(self.issue).get(road.NESTED.record)
        current = _settlement.read_current_evidence(self.state)
        self.assertEqual(current.receipt, pending.receipt)
        self.assertEqual(self.artifacts(), [pending.artifact])
        self.assertEqual(json.dumps(kept), road.NESTED_SPELLING)


class StaleSettlementTest(unittest.TestCase, support.VerificationEvidenceCase):
    """A settlement whose bound records moved is refused, and the move is kept."""

    def setUp(self) -> None:
        support.VerificationEvidenceCase.setUp(self)
        self.pending = self.record()
        self.newer: list[_records.PendingEvidence] = []

    def test_a_bound_record_moved_refuses_the_commit(self) -> None:
        # Behind the reading the settlement is composed over, another road
        # moves one bound record. The commit refuses: nothing is current, the
        # transaction is owed, the record is spelled as that road left it,
        # and the artifact is on the ledger. A later tick settles the one
        # artifact where the proof still holds, and leaves it owed where not.
        for move, settles in _BOUND_MOVES:
            with self.subTest(move.name):
                self.setUp()
                with self.assertLogs(support.WORKFLOW_LOG, "ERROR") as logged:
                    self.assertFalse(road.Behind(self, _COMPOSED_OVER, move.lands).reconciles())
                    self.assertIn(f"{move.record} moved since this tick read it", support.logged_refusal(logged))

                persisted = self.gh.read_pinned_state(self.issue)
                posted = self.pull_request.issue_comments[-1].id
                self.assertEqual(*move.spelled_on(self))
                self.assertEqual(
                    (_settlement.read_current_evidence(persisted), _record_state.read_pending_evidence(persisted)),
                    (None, self.pending),
                )
                self.assertIn(posted, persisted.get(support.LEDGER))

                self.reconcile()

                self.assertEqual(
                    getattr(_settlement.read_current_evidence(self.state), "receipt", None),
                    self.pending.receipt if settles else None,
                )
                self.assertEqual(self.artifacts(), [self.pending.artifact])

    def test_newer_evidence_recorded_meanwhile(self) -> None:
        # Another road records a newer transaction behind the reading the
        # settlement is composed over, abandoning this one into history. The
        # commit refuses rather than put this one back over it or lower the
        # floor under it, and the next tick publishes and settles the newer
        # one -- each artifact once, the earlier indexed once.
        self.assertFalse(road.Behind(self, _COMPOSED_OVER, self.records_newer).reconciles())
        persisted = self.gh.read_pinned_state(self.issue)
        newer = self.newer[0]
        self.assertEqual(
            (
                _record_state.read_pending_evidence(persisted),
                persisted.get(_records.REVISION_FLOOR),
                _settlement.read_current_evidence(persisted),
            ),
            (newer, newer.revision, None),
        )

        self.assertFalse(self.reconcile())

        self.assertEqual(self.artifacts(), [self.pending.artifact, newer.artifact])
        self.assertEqual(_settlement.read_current_evidence(self.state).receipt, newer.receipt)
        self.assertEqual(
            [(entry.receipt, entry.retired) for entry in _settlement.read_evidence_history(self.state)],
            [(self.pending.receipt, _records.Retirement.ABANDONED)],
        )

    def test_a_bound_record_moved_before_the_post(self) -> None:
        # The approval is recorded after this tick read the comment and
        # before anything is posted: the settlement prepared over the comment
        # as it stands is refused, so nothing is posted or written, and the
        # next tick posts and settles over the approval as written.
        tick = self.gh.read_pinned_state(self.issue)
        _APPROVAL_RECORDED.lands(self)
        writes = self.gh.write_state_calls

        with self.assertLogs(support.WORKFLOW_LOG, "WARNING"):
            self.assertFalse(self.reconcile(tick))
        self.assertEqual((self.artifacts(), self.gh.write_state_calls), ([], writes))

        self.assertFalse(self.reconcile())

        self.assertEqual(self.artifacts(), [self.pending.artifact])
        self.assertEqual(_settlement.read_current_evidence(self.state).receipt, self.pending.receipt)
        self.assertEqual(self.state.get(_review_subjects.APPROVED_SUBJECT), self.subject.recorded())

    def records_newer(self, _case) -> None:
        """Another road's transaction, recorded on its own reading of the comment."""
        elsewhere = self.gh.read_pinned_state(self.issue)
        self.newer.append(self.record(onto=elsewhere))


class ReplacedCommentTest(unittest.TestCase, support.VerificationEvidenceCase):
    """A comment replaced, unparsed, or refused under a settlement holds the tick, with nothing written over it."""

    def setUp(self) -> None:
        support.VerificationEvidenceCase.setUp(self)
        self.pending = self.record()
        self.posts = self.gh._post_verification_artifact

    def test_nothing_is_written_over_another_comment(self) -> None:
        # The pinned comment is replaced by another carrying the same record,
        # or edited into something that does not parse or into its record
        # under a version this build refuses: behind the reading the
        # settlement is composed over, behind the commit's own reading -- where
        # the edit finds the comment moved and the artifact's ledger entry is
        # committed alone -- or behind the reading a binding refused by a push
        # during the post leaves that entry over. Whichever write meets it
        # holds the tick and writes nothing. Over a replacement the next tick
        # settles the one artifact unless the push refuses it; over a comment
        # that does not parse or is refused admission it finds nothing it may
        # act on and writes nothing.
        for (name, spoils), window in itertools.product(_SPOILERS.items(), _SPOILING_WINDOWS):
            with self.subTest(name, window=window):
                self.setUp()
                writes = self.gh.write_state_calls

                with self.assertLogs(support.WORKFLOW_LOG, "WARNING"):
                    self.assertTrue(self.holds_behind(window, spoils))
                self.assertEqual(self.gh.write_state_calls, writes)

                self.assertFalse(self.reconcile())

                settles = spoils is road.repins and not window[1]
                self.assertEqual(
                    (
                        self.gh.write_state_calls - writes,
                        getattr(_settlement.read_current_evidence(self.state), "receipt", None),
                        self.artifacts(),
                    ),
                    (int(settles), self.pending.receipt if settles else None, [self.pending.artifact]),
                )

    def holds_behind(self, window: tuple[int, bool], spoils) -> bool:
        """The tick with `spoils` behind the reading `window` names, after a push during the post where it says."""
        number, pushed = window
        with patch.object(self.gh, "_post_verification_artifact", self.posts_then_pushes if pushed else self.posts):
            return road.Behind(self, number, spoils).reconciles()

    def posts_then_pushes(self, pull_request, body: str):
        """Land the artifact, then push the pull request past the head it was proved on."""
        landed = self.posts(pull_request, body)
        self.moves_the_head(support.REBASED_SHA)
        return landed


class RefusalVerdictTest(unittest.TestCase):
    """Every refusal a guarded evidence write can answer holds or defers the tick."""

    def test_every_refusal_has_a_verdict(self) -> None:
        # A refusal this domain gave no verdict would raise out of the write
        # rather than hold or defer it, stopping the tick with nothing said.
        for refusal in _commit_models.CommitRefusal:
            with self.subTest(refusal=refusal):
                outcome = _commit_models.CommitOutcome(_commit_models.CommitStatus.REFUSED, refusal=refusal)

                verdict = _durable.refusal_of(outcome).verdict

                self.assertIn(verdict, (ReportEvidenceVerdict.HOLD, ReportEvidenceVerdict.DEFER))
