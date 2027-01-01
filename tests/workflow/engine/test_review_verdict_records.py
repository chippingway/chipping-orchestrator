# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A returned reviewer's verdict and its evidence claim, read back fail-closed.

What goes down is what the next tick finishes a verdict from without asking a
reviewer again, so it reads back exactly as written or not at all: a record
short of a member, carrying one nothing writes, or holding a value in a shape
its writer never spells is no verdict anybody may act on.
"""
from __future__ import annotations

import unittest
from dataclasses import replace

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import review_verdict_records as _verdict_records
from tests.workflow.engine import verification_record_test_support as _record_support
from tests.workflow.engine.verdict_record_test_support import (
    CLAIM,
    CLAIMING,
    DIGEST,
    HANDED_AT,
    LONE_SURROGATE,
    PAST_THE_ROOM,
    POSTED_ID,
    RETURNED,
)

# A digest cut short, which names no evidence.
SHORT_DIGEST = DIGEST[: len(_record_support.TESTED_SHA)]


def _read(state: PinnedState) -> _verdict_records.ReturnedVerdict | None:
    """The verdict `state` records as waiting."""
    return _verdict_records.ReturnedVerdict.read(state.get(_pinned_keys.REVIEW_RETURNED_VERDICT))


def _with(record: dict, **members) -> dict:
    """`record` with `members` replaced, or removed where given as `...`."""
    edited = {**record, **members}
    return {key: member for key, member in edited.items() if member is not ...}


class ReturnedVerdictRecordTest(unittest.TestCase):
    """What the record reads back as."""

    def test_every_shape_its_writer_spells_reads_back(self) -> None:
        for returned in (
            RETURNED,
            _verdict_records.ReturnedVerdict(0, _verdict_records.APPROVED, RETURNED.subject),
            replace(RETURNED, handed=HANDED_AT, anchor=POSTED_ID),
            # As a handoff wrote it before it anchored its post.
            replace(RETURNED, handed=HANDED_AT),
            CLAIMING,
            _verdict_records.ReturnedVerdict(
                2, _verdict_records.APPROVED, RETURNED.subject,
                evidence=replace(CLAIMING.evidence, passed=False),
            ),
        ):
            with self.subTest(returned=returned):
                state = _record_support.reread(PinnedState(
                    comment_id=1, state_data={_pinned_keys.REVIEW_RETURNED_VERDICT: returned.recorded()},
                ))
                self.assertEqual(_read(state), returned)

    def test_anything_else_reads_as_no_verdict(self) -> None:
        recorded = RETURNED.recorded()
        claim = CLAIM.recorded()
        for name, damaged in (
            ("null", None),
            ("a member missing", _with(recorded, feedback=...)),
            ("a member nothing writes", _with(recorded, session="rev-sess")),
            ("a verdict nobody acts on", _with(recorded, verdict="unknown")),
            ("a round below zero", _with(recorded, round=-1)),
            ("a round that is a flag", _with(recorded, round=True)),
            ("a handoff below zero", _with(recorded, handed=-1, anchor=POSTED_ID)),
            ("a handoff naming no post", _with(recorded, handed=HANDED_AT, anchor=None)),
            ("a post behind no handoff", _with(recorded, anchor=POSTED_ID)),
            ("a post that is a flag", _with(recorded, handed=HANDED_AT, anchor=True)),
            (
                "an approval handed to a developer",
                _with(recorded, verdict="approved", feedback="", handed=HANDED_AT, anchor=POSTED_ID),
            ),
            ("an approval carrying feedback", _with(recorded, verdict="approved")),
            ("a subject short of its head", _with(recorded, subject=_with(RETURNED.subject, sha=...))),
            ("feedback that is no text", _with(recorded, feedback=["1."])),
            ("feedback UTF-8 cannot carry", _with(recorded, feedback=LONE_SURROGATE)),
            ("a handoff wider than its room", _with(recorded, handed=PAST_THE_ROOM, anchor=POSTED_ID)),
            ("a post wider than its room", _with(recorded, handed=HANDED_AT, anchor=PAST_THE_ROOM)),
            ("a claim of another revision", _with(recorded, evidence=_with(claim, revision=4))),
            ("a claim with a short digest", _with(recorded, evidence=_with(claim, digest=SHORT_DIGEST))),
            ("a claim nobody spells", _with(recorded, evidence=_with(claim, use="carried"))),
            ("a claim passing as text", _with(recorded, evidence=_with(claim, passed="yes"))),
            ("a coverage that is no flag", _with(recorded, evidence=_with(claim, covers=1))),
            ("a claim short of a member", _with(recorded, evidence=_with(claim, passed=...))),
        ):
            with self.subTest(name):
                state = PinnedState(comment_id=1, state_data={_pinned_keys.REVIEW_RETURNED_VERDICT: damaged})
                self.assertIsNone(_read(state))
