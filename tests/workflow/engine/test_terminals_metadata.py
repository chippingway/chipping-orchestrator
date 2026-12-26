# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Stage-specific terminal-drain metadata tests."""
from __future__ import annotations

import unittest
from dataclasses import replace
from functools import partial

from orchestrator.workflow.engine import terminals
from tests.workflow.engine import terminals_test_support as support

# A closed issue whose recorded pull request closed unmerged, `validating` until a case relabels it.
_CLOSED_ISSUE = support._DrainScenario(
    support._CLOSED_ISSUE_ISSUE_NUMBER,
    support._CLOSED_ISSUE_PR_NUMBER,
    False,
    support.STATE_CLOSED,
    support.LABEL_VALIDATING,
    issue_closed=True,
)
_REVIEW_ROUND = 3
_RETRY_COUNT = 1
_CONFLICT_ROUND = 2
# The label the closed issue wears, the stage its event names, and the
# conflict round its state records. The last case is where this event and the
# drained arc part (`test_conflict_route_keeps_zero_round`): under the
# conflict label a round never recorded is still left out, not read as 0.
_CLOSED_ISSUE_CASES = (
    (support.LABEL_VALIDATING, support.STAGE_VALIDATING, {}),
    (support.LABEL_VALIDATING, support.STAGE_VALIDATING, {support._CONFLICT_ROUND_KEY: _CONFLICT_ROUND}),
    (support.LABEL_RESOLVING_CONFLICT, support.STAGE_RESOLVING_CONFLICT, {}),
)
# The record's envelope, which says nothing about the ending.
_ENVELOPE = frozenset(("ts", "repo"))


class DrainReviewPrMetadataTest(unittest.TestCase, support._DrainTestMixin):
    """Terminal events preserve stage-specific round metadata."""

    def test_conflict_route_keeps_zero_round(
        self,
    ) -> None:
        # Legacy / manually-relabelled `resolving_conflict` states may
        # land in the terminal arcs without `conflict_round` ever being
        # seeded (the in_review route normally initializes it to 0
        # before flipping the label). The pre-refactor inline code
        # coerced the value via `int(state.get("conflict_round") or 0)`
        # so the audit record always carried the field. `build_event_record`
        # drops None-valued extras, so the helper must keep that coercion
        # for `stage="resolving_conflict"` -- otherwise legacy states
        # silently lose `conflict_round` from `pr_merged` /
        # `pr_closed_without_merge` events.
        merged_scenario = support._DrainScenario(
            support._CONFLICT_MERGED_ISSUE_NUMBER,
            support._CONFLICT_MERGED_PR_NUMBER,
            True,
            support.STATE_CLOSED,
            support.LABEL_RESOLVING_CONFLICT,
            sha="feed1234",
        )
        # Deliberately omit `conflict_round` from the pinned state.
        merged_event = self._terminal_event(
            merged_scenario,
            support.EVENT_PR_MERGED,
        )
        self.assertEqual(
            merged_event[support._STAGE_KEY],
            support.STAGE_RESOLVING_CONFLICT,
        )
        # Field must be present (build_event_record drops None), and
        # the coerced default must be 0.
        self.assertIn(support._CONFLICT_ROUND_KEY, merged_event)
        self.assertEqual(merged_event[support._CONFLICT_ROUND_KEY], 0)

        # Same coercion for the closed-without-merge arc.
        closed_scenario = support._DrainScenario(
            support._CONFLICT_CLOSED_ISSUE_NUMBER,
            support._CONFLICT_CLOSED_PR_NUMBER,
            False,
            support.STATE_CLOSED,
            support.LABEL_RESOLVING_CONFLICT,
            sha="feed5678",
        )
        closed_event = self._terminal_event(
            closed_scenario,
            support.EVENT_PR_CLOSED_WITHOUT_MERGE,
        )
        self.assertIn(support._CONFLICT_ROUND_KEY, closed_event)
        self.assertEqual(closed_event[support._CONFLICT_ROUND_KEY], 0)

    def test_review_terminal_omits_missing_round(self) -> None:
        # The other two stages have always passed the raw
        # `state.get("conflict_round")` through, so a missing counter
        # naturally drops out via `build_event_record`. Pin that contract
        # so a future refactor doesn't accidentally start coercing for
        # `in_review` / `fixing` and start emitting a `conflict_round=0`
        # field on states that never had the counter.
        scenario = support._DrainScenario(
            support._REVIEW_MERGED_ISSUE_NUMBER,
            support._REVIEW_MERGED_PR_NUMBER,
            True,
            support.STATE_CLOSED,
            support.LABEL_IN_REVIEW,
            sha="cafe5678",
        )
        merged_event = self._terminal_event(scenario, support.EVENT_PR_MERGED)
        self.assertNotIn(support._CONFLICT_ROUND_KEY, merged_event)

    def test_closed_issue_event_carries_the_rounds(self) -> None:
        # A human closed the issue and its pull request closed unmerged: the
        # closed-issue counterpart says that ending in the event the drained
        # arc says it in, carrying the counters exactly as the state recorded
        # them, whatever label the issue wears.
        for label, stage, recorded in _CLOSED_ISSUE_CASES:
            with self.subTest(label=label, recorded=recorded):
                closed_event = self._closed_issue_event(
                    label, review_round=_REVIEW_ROUND, retry_count=_RETRY_COUNT, **recorded,
                )
                self.assertEqual(
                    {key: closed_event[key] for key in closed_event.keys() - _ENVELOPE},
                    {
                        support._EVENT_KEY: support.EVENT_PR_CLOSED_WITHOUT_MERGE,
                        "issue": support._CLOSED_ISSUE_ISSUE_NUMBER,
                        support._STAGE_KEY: stage,
                        "pr_number": support._CLOSED_ISSUE_PR_NUMBER,
                        "sha": support.DEFAULT_HEAD_SHA,
                        "review_round": _REVIEW_ROUND,
                        "retry_count": _RETRY_COUNT,
                    } | recorded,
                )

    def _closed_issue_event(self, label: str, **state_values) -> dict:
        """The one `pr_closed_without_merge` event finalizing `_CLOSED_ISSUE`, labeled `label`, records."""
        context = support._seed_terminal(replace(_CLOSED_ISSUE, label=label), **state_values)
        self._run(
            partial(terminals._finalize_if_issue_closed, context.gh, support._TEST_SPEC, context.issue, context.state),
            run_agent=support._agent(),
        )
        self.assertIn((context.issue.number, support.LABEL_REJECTED), context.gh.label_history)
        events = [
            event
            for event in context.gh.recorded_events
            if event[support._EVENT_KEY] == support.EVENT_PR_CLOSED_WITHOUT_MERGE
        ]
        self.assertEqual(len(events), 1)
        return events[0]
