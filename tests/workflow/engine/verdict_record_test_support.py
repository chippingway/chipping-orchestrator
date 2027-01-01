# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The returned verdicts a record case reads back, and the transaction one of them claims.

One change request over the reviewed subject, reusing the evidence its reviewer was handed, and the same request
claiming a transaction minted from the reviewer's own commands -- spelled once, for the record's own cases and for
the validating stage's over its room and its writers.
"""
from __future__ import annotations

from dataclasses import replace

from orchestrator.github import verification_evidence as _evidence
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import review_verdict_records as _verdict_records
from tests.workflow.engine import verification_record_test_support as _record_support

RECEIPT = "issue-7-verification-3-00000000000000000000000000000000"

DIGEST = "d" * len(_record_support.REQUIREMENTS)

# A reuse of the current evidence a reviewer was handed, which stages no
# transaction beside the verdict claiming it.
CLAIM = _verdict_records.EvidenceClaim(
    use=_verdict_records.EvidenceUse.REUSED,
    receipt=RECEIPT,
    revision=3,
    digest=DIGEST,
    passed=True,
)

# The lifetime agent-run count a change request was handed to `fixing` on.
HANDED_AT = 4

RETURNED = _verdict_records.ReturnedVerdict(
    round_n=0,
    verdict=_verdict_records.CHANGES_REQUESTED,
    subject=_record_support.SUBJECT.recorded(),
    feedback="1. Handle the empty configuration.",
    evidence=CLAIM,
)

# The transaction a reviewer's own commands are minted as on an issue that has
# spent no revision, and a change request claiming it.
PENDING = _record_support.minted(
    PinnedState(comment_id=1, state_data={}),
    _record_support.binding(source=_evidence.EvidenceSource.REVIEWER_REPORTED),
)

CLAIMING = replace(RETURNED, evidence=replace(
    CLAIM,
    use=_verdict_records.EvidenceUse.PUBLISHED,
    receipt=PENDING.receipt,
    revision=PENDING.revision,
    digest=PENDING.content_revision,
))

# Words a reviewer's JSON decodes into a `str` UTF-8 cannot carry.
LONE_SURROGATE = "1. Handle \ud800 too."

# The id of a feedback comment a change request is handed over with, at a width
# GitHub spells one in practice.
POSTED_ID = 3_456_789_012

# A count or an id one wider than the room the record's handoff is reserved at.
PAST_THE_ROOM = _pinned_values.MAX_RECORDED_NUMBER + 1
