# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A handed request whose developer may have run is retired only in the park recording the report its commit owes.

Through `review_resume` on a `workflow:fixing` tick, over the launch the run
ledger cannot rule out (`review_handoffs.HandedLaunch.owed`), whose checkout
stands on a commit of its own that its pull request has not got: work a
developer may have left, which no report describes. Whether the evidence the
request claims still stands -- the branch reading `review_launch_park.
has_moved_on` takes then serving the drop -- or was superseded, the drop
taking that one reading itself, the request is retired only in the
`report_undeliverable` park that records the report the commit owes
(`report_delivery.parks_the_unreported_work`), nobody launched or charged,
and the tick behind it pushes, relabels, and runs nothing.
"""
from __future__ import annotations

import unittest
from types import MappingProxyType
from unittest.mock import patch

from orchestrator.workflow.engine import report_delivery
from orchestrator.workflow.stages.validating import stranded as _stranded
from tests.workflow.fixtures import LABEL_FIXING, MEASURED_CANDIDATE_SHA
from tests.workflow.stages.validating import (
    disposed_verdict_test_support as _disposed,
    resumed_verdict_test_support as _resumed,
    review_verdict_readings as _read,
    review_verdict_test_support as _world,
)

UNDELIVERABLE = report_delivery.UNDELIVERABLE_REPORT

# The debt the pinned comment records of work no report describes: the work
# itself, and the report it owes.
DEBT = (report_delivery.UNREPORTED_WORK, report_delivery.OWED_REPORT)

# A checkout a developer launch that may have run left standing on a commit of
# its own, which the pull request's branch counts ahead: work never pushed.
LEFT_A_COMMIT = MappingProxyType({"head_shas": (MEASURED_CANDIDATE_SHA,), "branch_ahead_behind": (1, 0)})

# What the first fixing tick over that commit did, and what the second did,
# as `_holds` reads them: the report it owes parked and announced, the handed
# request retired, and the branch read once; then nobody run or charged,
# nothing relabelled, the pull request where it stood, and the debt recorded.
STRANDED_AND_HELD = (
    (0, ((UNDELIVERABLE, True), None, [UNDELIVERABLE]), 1),
    (0, True),
    [(_world.ISSUE, LABEL_FIXING)],
    _world.HEAD,
    (True, True),
)

# What moves the evidence the handed request claims meanwhile: nothing, or a
# run of it settled since, which supersedes the claim.
CLAIMS = (("its claim standing", None), ("its claim superseded", _read.settles_evidence))


class StrandedCommitTest(_resumed.ResumedVerdictWorld, unittest.TestCase):
    """A handed request whose developer may have run and left a commit its pull request has not got."""

    def test_a_stranded_commit_is_held_for_its_report(self) -> None:
        # With the evidence its request claims standing or superseded, the
        # first fixing tick reads the branch once and retires the request in
        # the write parking the report the commit owes; the next runs and
        # charges nobody, relabels nothing, and leaves the pull request where
        # it stood.
        for name, meanwhile in CLAIMS:
            with self.subTest(name):
                self.setUp()
                self.assertEqual(self._holds(meanwhile), STRANDED_AND_HELD)

    def _holds(self, meanwhile) -> tuple:
        """A started launch over the stranded checkout, `meanwhile` moving its claim, across two fixing ticks.

        What the first did -- the developers it ran, the park, and how many
        times it read the branch -- and what the second did: the developers
        it ran and whether no run was charged across both, every relabel, the
        head the pull request stands on, and the report debt recorded.
        """
        self.hands_over_unstarted(_resumed.DECLARED_REQUEST)
        _resumed.starts(self, _resumed.STARTED)
        if meanwhile is not None:
            meanwhile(self)
        charged = _read.spent(self)[:-1]
        ticks = {**_disposed.fixing(), **LEFT_A_COMMIT}
        with patch.object(_stranded, "_stranded_evidence", wraps=_stranded._stranded_evidence) as reading:
            retired = (self.fixes(**ticks).call_count, self.parked(), reading.call_count)
        ran = self.fixes(**ticks)
        return (
            retired,
            (ran.call_count, _read.spent(self)[:-1] == charged),
            self.github.label_history,
            self.pull_request.head.sha,
            tuple(map(self.pinned().get, DEBT)),
        )


if __name__ == "__main__":
    unittest.main()
