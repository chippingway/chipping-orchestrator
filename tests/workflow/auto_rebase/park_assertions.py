# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Shared assertions for a recovery's rollback park, and for a surviving auto-rebase park and its retry."""

from __future__ import annotations

from tests.git.base_sync import base_sync_helpers as fixtures
from tests.workflow.auto_rebase import refresh_test_support as support
from tests.workflow.auto_rebase.refresh_scenarios import PUSH_PATCH, REBASE_PATCH

# What a recovery's park leaves on the comment, read back in this order: the
# park, its reason, and the anchor its reset retired.
_PARKED_FIELDS = (fixtures.KEY_AWAITING_HUMAN, fixtures.KEY_PARK_REASON, fixtures.KEY_PENDING_PUSH_SHA)

_RESET = ("reset", "--hard", fixtures.PRE_REBASE_SHA)


def _rolled_back_notice(test_case, context, hardened, *, reason: str = fixtures.PARK_PUSH_FAILED, cleans=()) -> str:
    """The one notice `context`'s recovery parked with, its checkout put back on the anchor and the attempt dropped.

    `cleans` are the commands expected of git behind the reset.
    """
    pinned = context.gh.pinned_data(fixtures.ISSUE)
    parked = tuple(map(pinned.get, _PARKED_FIELDS))
    test_case.assertEqual(parked, (True, reason, None))
    test_case.assertEqual(_checkout_moves(hardened), [_RESET, *cleans])
    return _one_notice(test_case, context.gh)


def _checkout_moves(hardened) -> list:
    """The commands `hardened` was asked that were no reading of a head, in order."""
    asked = [recorded_call.args for recorded_call in hardened.call_args_list]
    return [command for command in asked if command[0] != "rev-parse"]


def _one_notice(test_case, gh) -> str:
    """The one comment `gh` was given, naming the pull request and saying once, by the tail, what the reset came to."""
    test_case.assertEqual(len(gh.posted_comments), 1)
    issue_number, notice = gh.posted_comments[0]
    test_case.assertEqual(issue_number, fixtures.ISSUE)
    test_case.assertIn(f"#{fixtures.PR_NUMBER}", notice)
    test_case.assertEqual(notice.count("has been reset"), 1)
    return notice


def _assert_untouched(test_case, gh) -> None:
    """Nothing was posted through `gh`, and the pinned comment stands as it was."""
    test_case.assertEqual(gh.write_state_calls, 0)
    test_case.assertEqual(gh.posted_comments, [])


def _assert_park_state(
    test_case,
    fixture,
    *,
    reason: str,
    watermark: int,
) -> None:
    state = fixture.gh.pinned_data(support.ISSUE)
    test_case.assertTrue(state.get(support.KEY_AWAITING_HUMAN))
    test_case.assertEqual(state.get(support.KEY_PARK_REASON), reason)
    test_case.assertEqual(
        state.get(support.KEY_LAST_ACTION_COMMENT_ID),
        watermark,
    )


def _assert_retry_success(
    test_case,
    fixture,
    scenario,
    *,
    watermark: int,
) -> None:
    state = fixture.gh.pinned_data(support.ISSUE)
    test_case.assertFalse(state.get(support.KEY_AWAITING_HUMAN))
    test_case.assertIsNone(state.get(support.KEY_PARK_REASON))
    test_case.assertEqual(
        state.get(support.KEY_LAST_ACTION_COMMENT_ID),
        watermark,
    )
    scenario[REBASE_PATCH].assert_called_once()
    scenario[PUSH_PATCH].assert_called_once()
    test_case.assertIn(
        (support.ISSUE, support.LABEL_VALIDATING),
        fixture.gh.label_history,
    )


def _assert_scenario_idle(test_case, fixture, scenario) -> None:
    scenario[REBASE_PATCH].assert_not_called()
    scenario[PUSH_PATCH].assert_not_called()
    test_case.assertEqual(fixture.gh.label_history, [])
