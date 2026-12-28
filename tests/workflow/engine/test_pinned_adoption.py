# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a caller's state takes over from a guarded commit that landed.

Whole or field by field, the state carries what the comment now does and
remembers it as synced with, and holds a copy of its own: nothing the caller
stages afterwards moves the reading the commit answered with.
"""
from __future__ import annotations

import json
import sys
import unittest

from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import pinned_adoption as _adoption, pinned_commit_models as _models
from tests.workflow.engine import pinned_commit_test_support as support

_ANOTHER_TOTAL = 2000
_STAGED_WATERMARK = 70
_STAGED_ENTRY = 99

# A record whose ledger nests arrays one level short of the recursion limit, so
# the record nests as deep as the reader admits.
_NESTED_ARRAYS = sys.getrecursionlimit() - 1
_NESTED_LEDGER = "".join(("[" * _NESTED_ARRAYS, "]" * _NESTED_ARRAYS))
_NESTED_RECORD = f'{{"schema_version": 1, "{support.LEDGER}": {_NESTED_LEDGER}}}'


def _landed(world: support.CommitWorld) -> _models.CommitOutcome:
    """The caller's settled record committed over another road's moved total and dropped marker."""
    world.settle()
    world.another_road(**{support.TOTAL: _ANOTHER_TOTAL, support.RETIRED: _models.ABSENT})
    return world.commit()


def _spelled(record: dict) -> str:
    """`record` as the comment's JSON spells it, to compare exactly and hold still."""
    return json.dumps(record, sort_keys=True)


def _stages_over_nested(world: support.CommitWorld) -> None:
    """The caller staging on, in place, every nested object its state holds."""
    world.state.get(support.SETTLED)["at"]["comment"] = 0
    world.state.get(support.LEDGER).append(_STAGED_ENTRY)


class LandedAdoptionTest(unittest.TestCase):
    """A state adopting what landed shares no object with the commit's reading."""

    def test_a_whole_reading_is_adopted_as_a_copy(self) -> None:
        world = support.seeded()
        outcome = _landed(world)
        landed = _spelled(outcome.reading.state_data)

        _adoption.adopts(world.state, outcome.reading)
        adopted = (_spelled(world.state.state_data), world.state.synced)
        _stages_over_nested(world)

        self.assertIs(outcome.status, _models.CommitStatus.COMMITTED)
        self.assertEqual(adopted, (landed, landed), "the state and its synced reading are the landed record")
        self.assertEqual(_spelled(outcome.reading.state_data), landed, "the commit's reading is not the state's")

    def test_a_reading_nested_to_the_bound_is_adopted(self) -> None:
        # A reading nesting as deep as admission takes is adopted as a copy
        # like any other: the state and its synced reading are that record,
        # and an entry the caller stages in the innermost array is not in the
        # reading's.
        world = support.seeded()
        reading = PinnedState(comment_id=world.state.comment_id, state_data=json.loads(_NESTED_RECORD))
        landed = _spelled(reading.state_data)

        _adoption.adopts(world.state, reading)
        adopted = (_spelled(world.state.state_data), world.state.synced)
        innermost = world.state.get(support.LEDGER)
        while innermost:
            innermost = innermost[0]
        innermost.append(_STAGED_ENTRY)

        self.assertEqual(adopted, (landed, landed), "the state and its synced reading are the reading's record")
        self.assertEqual(_spelled(reading.state_data), landed, "the reading is not the state's")
        self.assertIn(f"[{_STAGED_ENTRY}]", _spelled(world.state.state_data))

    def test_fields_laid_back_are_copies(self) -> None:
        # The fields laid back are the comment's -- the settled record, and a
        # marker another road dropped -- while a watermark the caller staged
        # and every field outside them stay its own, and so does its synced
        # reading of them.
        world = support.seeded()
        outcome = _landed(world)
        landed = _spelled(outcome.reading.state_data)
        world.state.set(support.WATERMARK, _STAGED_WATERMARK)

        _adoption.lays_back(world.state, outcome.reading, (support.SETTLED, support.RETIRED))
        laid = (_spelled(world.state.state_data), world.state.synced)
        _stages_over_nested(world)

        self.assertIs(outcome.status, _models.CommitStatus.COMMITTED)
        self.assertEqual(laid, (
            _spelled(support.recorded(settled=True, **{
                support.WATERMARK: _STAGED_WATERMARK, support.RETIRED: _models.ABSENT,
            })),
            _spelled(support.recorded(settled=True, **{support.RETIRED: _models.ABSENT})),
        ))
        self.assertEqual(_spelled(outcome.reading.state_data), landed, "the commit's reading is not the state's")
