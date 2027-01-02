# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Auto-rebase contexts, snapshots, and decisions."""

from __future__ import annotations

import dataclasses
import unittest
from pathlib import Path
from types import MappingProxyType

from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.auto_rebase import models
from orchestrator.workflow.state import WorkflowLabel

_PRE_REBASE_SHA = "abc1234"

# What whoever builds a context has to name, save whose attempt it is.
_NAMED = MappingProxyType({
    "gh": "client-sentinel",
    "spec": "spec-sentinel",
    "issue": "issue-sentinel",
    "state": PinnedState(state_data={}),
    "worktree": Path("/tmp/worktree"),
    "pr_number": 7,
    "label": WorkflowLabel.VALIDATING,
    "pending_pre_rebase_sha": _PRE_REBASE_SHA,
})


class ModelDefaultsTest(unittest.TestCase):
    """Optional fields default so callers omit what their case does not use."""

    def test_a_context_states_whose_attempt_it_is(self) -> None:
        # Whether evidence an earlier finish captured is answered for hangs on
        # it, so a context built without saying is refused rather than read as
        # either kind of attempt.
        with self.assertRaisesRegex(TypeError, "recovering"):
            models._AutoRebaseContext(**_NAMED)

    def test_context_defaults(self) -> None:
        context = models._AutoRebaseContext(**_NAMED, recovering=True)

        self.assertEqual(context.behind, 0)
        self.assertEqual(context.pending_rewrite, models._PendingRewrite())
        self.assertIsNone(context.unparking_consumed_max)

    def test_recovery_snapshot_defaults(self) -> None:
        snapshot = models._AutoRebaseRecoverySnapshot(
            branch="issue-7",
            local_head=_PRE_REBASE_SHA,
        )

        self.assertEqual(snapshot.remote_head, "")
        self.assertEqual(snapshot.ahead, 0)
        self.assertEqual(snapshot.behind, 0)

    def test_decision_defaults_to_no_consumed_comment(self) -> None:
        decision = models._AutoRebaseDecision(should_continue=True)

        self.assertIsNone(decision.consumed_comment_id)


class FrozenModelTest(unittest.TestCase):
    """The models are frozen so an attempt's inputs cannot drift mid-flow."""

    def test_models_reject_attribute_assignment(self) -> None:
        frozen_cases = (
            (models._AutoRebaseDecision(should_continue=False), "should_continue"),
            (
                models._AutoRebaseRecoverySnapshot(branch="issue-7", local_head=_PRE_REBASE_SHA),
                "local_head",
            ),
            (models._AutoRebaseContext(**_NAMED, recovering=False), "recovering"),
        )
        for instance, field_name in frozen_cases:
            with self.subTest(model=type(instance).__name__), self.assertRaises(dataclasses.FrozenInstanceError):
                setattr(instance, field_name, "edited")
