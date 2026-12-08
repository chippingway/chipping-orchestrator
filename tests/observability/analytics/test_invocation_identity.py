# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The one encoding a run record names its agent process by, and how a reader takes it back.

Every field of the identity the tracked spawn minted is written whole, a damaged cycle and a missing comment as null,
and a reader takes back exactly that shape. Anything else -- the absent field every earlier build's record carries, or
an object damaged in any field -- names no process at all, never a partial or a guessed one.
"""
from __future__ import annotations

import dataclasses
import json
import unittest
from types import MappingProxyType

from orchestrator.agents.models import AgentInvocation
from orchestrator.observability.analytics import invocation_identity as identity

_REPO = "owner/repo"

_ISSUE = 2524

_COMMENT = 9001

_CYCLE = 4

_ORDINAL = 3

_NONCE = "0123456789abcdef"

# An identity as every record spells it: the field names are the current format.
_ENCODED = MappingProxyType({
    "repo": _REPO,
    "issue": _ISSUE,
    "comment": _COMMENT,
    "cycle": _CYCLE,
    "ordinal": _ORDINAL,
    "nonce": _NONCE,
})

_INVOCATION = AgentInvocation(**_ENCODED)

# Identities whose comment or cycle is legitimately null or naming no cycle: a record whose cycle was damaged, one with
# no comment, and one on no late cycle.
_NULLABLE = (
    ("damaged cycle", dataclasses.replace(_INVOCATION, cycle=None)),
    ("no comment", dataclasses.replace(_INVOCATION, comment=None)),
    ("cycle none named", dataclasses.replace(_INVOCATION, cycle=0)),
)

# What a record's field can hold that no current writer spells, each read as no process.
_UNREADABLE = (
    ("absent", None),
    ("not an object", "owner/repo#2524"),
    ("a list", list(_ENCODED.values())),
    ("a field missing", {"repo": _REPO, "issue": _ISSUE, "comment": _COMMENT, "cycle": _CYCLE, "ordinal": _ORDINAL}),
    ("a field added", {**_ENCODED, "session_id": "sess-1"}),
    ("a boolean issue", {**_ENCODED, identity.ISSUE: True}),
    ("a string ordinal", {**_ENCODED, identity.ORDINAL: "3"}),
    ("a float ordinal", {**_ENCODED, identity.ORDINAL: 3.0}),
    ("a null ordinal", {**_ENCODED, identity.ORDINAL: None}),
    ("a string comment", {**_ENCODED, identity.COMMENT: "9001"}),
    ("a boolean cycle", {**_ENCODED, identity.CYCLE: False}),
    ("a null repository", {**_ENCODED, identity.REPO: None}),
    ("an empty nonce", {**_ENCODED, identity.NONCE: ""}),
    ("a numeric nonce", {**_ENCODED, identity.NONCE: 7}),
)


def _round_trip(invocation: AgentInvocation) -> identity.RecordedInvocation | None:
    """What a reader takes back of the identity a writer spelled, through the JSON line between them."""
    return identity.recorded_invocation(json.loads(json.dumps(identity.invocation_fields(invocation))))


class InvocationEncodingTest(unittest.TestCase):
    """A record spells the minted identity field for field, and nothing for a result no process produced."""

    def test_an_identity_is_spelled_whole(self) -> None:
        self.assertEqual(identity.invocation_fields(_INVOCATION), _ENCODED)

    def test_no_process_spells_no_identity(self) -> None:
        self.assertIsNone(identity.invocation_fields(None))


class InvocationReadingTest(unittest.TestCase):
    """A reader takes back exactly what was written, and nothing else as an identity."""

    def test_a_written_identity_reads_back_whole(self) -> None:
        for name, invocation in (("whole", _INVOCATION), *_NULLABLE):
            with self.subTest(identity=name):
                self.assertEqual(
                    dataclasses.astuple(_round_trip(invocation)),
                    dataclasses.astuple(invocation),
                )

    def test_any_other_shape_reads_as_unknown(self) -> None:
        for name, encoded in _UNREADABLE:
            with self.subTest(field=name):
                self.assertIsNone(identity.recorded_invocation(encoded))


if __name__ == "__main__":
    unittest.main()
