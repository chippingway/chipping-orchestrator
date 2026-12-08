# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The identity a tracked run stamps on the result of each process it starts.

Every case goes through `_run_agent_tracked`, the one boundary a process is
started from: a process is identified by the charge it was started under and a
random nonce, never by its request, so two runs of an identical request -- with
no session id between them -- are two invocations, each accounted once, as it
returns through that boundary. The run's baseline `agent_exit` record and its
opt-in trajectory both name the process by that identity, so two runs sharing a
session id and a review round still read as two processes in either stream.
"""
from __future__ import annotations

import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from orchestrator.observability.analytics import settings as _analytics_settings
from orchestrator.workflow.engine import usage_checkpoint as _usage_checkpoint
from tests.workflow.engine import (
    run_circuit_test_support as support,
    usage_checkpoint_test_support as _accounting,
)
from tests.workflow.value_helpers import _analytics_records

# The workflow cycle a record names, one no reader can name, and the charge a
# reservation an earlier tick left standing was taken at.
_CYCLE = "late_cycle_id"
_LATE_CYCLE = 4
_DAMAGED_CYCLE = "damaged"
_STANDING_COUNT = 6

# Two launches of one request, and what settling each again twice comes to
# once the tracked run accounted it.
_LAUNCHES = range(2)
_SETTLED_AGAIN = (_accounting.STATUS.COVERED,) * 4

# The meter two unpriced runs leave: two exits, no tokens, and no cost.
_TWO_UNPRICED_RUNS = (2, 0, None, ["no-usage"])

# A backend whose usage and trajectory are read off stdout alone, so a run
# with both sinks on opens no native session log.
_CLAUDE = "claude"

_INVOCATION = "invocation"

_TRAJECTORY_EVENT = "agent_trajectory"

# One session every launch resumes and returns, and the round a reset counter
# starts over at.
_SESSION = "sess-reused"
_RESET_ROUND = 1


@dataclasses.dataclass(frozen=True)
class _Sinks:
    """The analytics and trajectory sinks a case points both knobs at, for its own duration."""

    analytics: Path
    trajectories: Path

    @classmethod
    def opened(cls, case: unittest.TestCase) -> _Sinks:
        directory = tempfile.TemporaryDirectory()
        case.addCleanup(directory.cleanup)
        root = Path(directory.name)
        sinks = cls(root / "analytics.jsonl", root / "trajectory.jsonl")
        for patcher in (
            patch.object(_analytics_settings, "ANALYTICS_LOG_PATH", sinks.analytics),
            patch.object(_analytics_settings, "TRAJECTORY_LOG_PATH", sinks.trajectories),
        ):
            patcher.start()
            case.addCleanup(patcher.stop)
        return sinks

    def exits(self) -> list[dict]:
        return _analytics_records(self.analytics, event=support.EVENT_AGENT_EXIT)

    def runs(self) -> list[dict]:
        return _analytics_records(self.trajectories, event=_TRAJECTORY_EVENT)


class InvocationIdentityTest(unittest.TestCase):
    """Each process is identified by the charge it was started under, never by its request."""

    def test_identical_launches_are_two_invocations(self) -> None:
        # One request launched twice -- the same role, stage, command, and
        # prompt, and the same session-less result -- is one logical launch
        # and two processes.
        launch = support.seeded(**{_CYCLE: _LATE_CYCLE})

        identities = [
            support.run_launch(launch, outcome=support.agent_result(session_id=None)).answer.invocation
            for _ in _LAUNCHES
        ]

        self.assertEqual([identity.ordinal for identity in identities], [1, 2])
        self.assertNotEqual(identities[0].nonce, identities[1].nonce)
        self.assertEqual(
            {(identity.repo, identity.issue, identity.comment, identity.cycle) for identity in identities},
            {(launch.gh.repo_slug, support.ISSUE_NUMBER, launch.state.comment_id, _LATE_CYCLE)},
        )
        self.assertEqual(launch.durable[support.FINGERPRINT], support.fingerprint())

    def test_a_reused_charge_names_its_process(self) -> None:
        # A charge an earlier tick reserved and never started is the one this
        # process is started under, so it is identified by that count.
        launch = support.run_launch(support.seeded(**{
            support.USED: _STANDING_COUNT,
            support.RESERVATION: support.RESERVED,
            support.FINGERPRINT: support.fingerprint(),
        }))

        self.assertEqual((launch.spent, launch.answer.invocation.ordinal), (_STANDING_COUNT, _STANDING_COUNT))

    def test_a_damaged_cycle_names_no_cycle(self) -> None:
        # A record whose cycle identity no reader can name charges a process
        # that belongs to no cycle -- not the absent one -- so nothing of it
        # is accounted while that identity stays damaged.
        launch = support.run_launch(support.seeded(**{_CYCLE: _DAMAGED_CYCLE}))

        outcome = _usage_checkpoint.checkpoint(launch.gh, launch.issue, launch.state, launch.answer)

        self.assertIsNone(launch.answer.invocation.cycle)
        self.assertIs(outcome.status, _accounting.STATUS.REFUSED)
        self.assertIs(outcome.refusal, _accounting.REFUSAL.DAMAGED)

    def test_both_streams_name_the_process(self) -> None:
        # The baseline exit record and the trajectory beside it each carry the
        # identity the run's result was stamped with, field for field.
        sinks = _Sinks.opened(self)
        launch = support.run_launch(support.seeded(**{_CYCLE: _LATE_CYCLE}), backend=_CLAUDE)
        minted = dataclasses.asdict(launch.answer.invocation)

        self.assertEqual(
            [record[_INVOCATION] for record in (*sinks.exits(), *sinks.runs())],
            [minted, minted],
        )
        self.assertEqual((minted["cycle"], minted["ordinal"]), (_LATE_CYCLE, 1))

    def test_one_session_and_round_are_two_processes(self) -> None:
        # Two launches resume one session on the round a reset counter starts
        # over at and return that session: every key the records share agrees,
        # and only the identity -- the same in both streams -- tells them apart.
        sinks = _Sinks.opened(self)
        launch = support.seeded()
        for _ in _LAUNCHES:
            support.run_launch(
                launch,
                outcome=support.agent_result(session_id=_SESSION),
                backend=_CLAUDE,
                resume_session_id=_SESSION,
                review_round=_RESET_ROUND,
            )
        exits, runs = sinks.exits(), sinks.runs()
        identities = [record[_INVOCATION] for record in exits]

        self.assertEqual(
            {(record["session_id"], record["review_round"]) for record in (*exits, *runs)},
            {(_SESSION, _RESET_ROUND)},
        )
        self.assertEqual([identity["ordinal"] for identity in identities], [1, 2])
        self.assertNotEqual(identities[0]["nonce"], identities[1]["nonce"])
        self.assertEqual([record[_INVOCATION] for record in runs], identities)

    def test_identical_runs_are_each_counted_once(self) -> None:
        # The same parsed usage from two runs of one request: only the
        # identity each was started under tells them apart, so the meter
        # counts two exits as they return, and settling each again -- a later
        # settlement of the same run, twice over -- adds nothing.
        launch = support.seeded()
        answers = [support.run_launch(launch).answer for _ in _LAUNCHES]
        counted = _accounting.counted(launch.durable)

        outcomes = tuple(
            _usage_checkpoint.checkpoint(launch.gh, launch.issue, launch.state, answer).status
            for answer in (*answers, *answers)
        )

        self.assertFalse(any(answer.unaccounted for answer in answers))
        self.assertEqual(outcomes, _SETTLED_AGAIN)
        self.assertEqual(counted, _TWO_UNPRICED_RUNS)
        self.assertEqual(_accounting.counted(launch.durable), _TWO_UNPRICED_RUNS)


if __name__ == "__main__":
    unittest.main()
