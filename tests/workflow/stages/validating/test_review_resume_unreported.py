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
and the tick behind it pushes, relabels, and runs nothing. A launch owed again
only as the replacement for a session lost after it started is held the same
way once its subject reads again, standing or moved, with no replacement
launched; while the issue thread will not read, the request waits. Loose work
beside that commit drops the request for the stage's road instead, as for a
developer that may have run, nobody launched or charged.
"""
from __future__ import annotations

import unittest
from types import MappingProxyType
from unittest.mock import patch

from orchestrator.workflow.engine import report_delivery
from orchestrator.workflow.stages.validating import stranded as _stranded
from tests.workflow.fixtures import BACKEND_CLAUDE, LABEL_FIXING, MEASURED_CANDIDATE_SHA, _agent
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

# A resume onto a transcript that overflowed the context window, which a
# session may return after it committed.
OVERFLOWED = _agent(exit_code=1, last_message="Prompt is too long", session_id=_world.DEV_SESSION)

DEV_SESSION_ID = "dev_session_id"

# The park the report a stranded commit owes takes, announced, with the handed
# request retired.
PARKED_FOR_ITS_REPORT = ((UNDELIVERABLE, True), None, [UNDELIVERABLE])

# The lost session run once, then nobody over what it left, on a tick whose
# thread would not read and on the next, which charges nothing; the request
# waiting unparked between them.
NOBODY_REPLACES_IT = ([1, 0, 0], (None, True), True)

# Over a commit: that park, and the debt recorded.
REPLACEMENT_HELD = (NOBODY_REPLACES_IT, PARKED_FOR_ITS_REPORT, (True, True))

# Over loose work beside the commit: the request dropped, with nothing parked
# and no debt recorded.
REPLACEMENT_DROPPED = (NOBODY_REPLACES_IT, ((None, False), None, []), (None, None))

# A checkout standing on a commit of its own with loose work beside it.
LEFT_LOOSE_WORK = MappingProxyType({**LEFT_A_COMMIT, "dirty_files": ("uncommitted.txt",)})

# What the subject the handed request was reviewed on and its branch hold once
# the thread reads: a commit, the subject standing or moved by a later report
# settled, or loose work beside that commit.
REPLACEMENT_CASES = (
    ("its subject standing", None, LEFT_A_COMMIT, REPLACEMENT_HELD),
    ("its subject moved", _read.settles_a_later_report, LEFT_A_COMMIT, REPLACEMENT_HELD),
    ("loose work beside its commit", None, LEFT_LOOSE_WORK, REPLACEMENT_DROPPED),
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

    def test_a_lost_session_strands_its_replacement(self) -> None:
        # The overflowed session's replacement is owed, and its requirements
        # read failed. A fixing tick whose issue thread will not read holds
        # the request. Once it reads, with the subject standing or moved, no
        # replacement is launched over the commit that session left: the
        # request is retired in the park recording the report the commit owes.
        # Loose work beside the commit drops the request instead.
        for name, meanwhile, branch, expected in REPLACEMENT_CASES:
            with self.subTest(name):
                self.setUp()
                self.assertEqual(self._strands(meanwhile, branch), expected)

    def _strands(self, meanwhile, branch) -> tuple:
        """The lost session's tick, then one with the thread unread and one read over `branch`, `meanwhile` between.

        The developers each tick ran, the park and whether the request waited
        after the unread one, whether the last charged nothing, and the park
        and report debt it recorded.
        """
        runs, pending = self._loses_the_session(branch)
        charged = _read.spent(self)[:-1]
        if meanwhile is not None:
            meanwhile(self)
        runs.append(self.fixes(**{**_disposed.fixing(), **branch}).call_count)
        unchanged = _read.spent(self)[:-1] == charged
        debt = tuple(map(self.pinned().get, DEBT))
        return (runs, pending, unchanged), self.parked(), debt

    def _loses_the_session(self, branch) -> tuple:
        """A handed launch whose Claude session overflows, then a tick over `branch` whose issue thread will not read.

        The developers each ran, and the park and whether the request waited
        after the second.
        """
        state = self.github.read_pinned_state(self.issue)
        state.set("dev_agent", BACKEND_CLAUDE)
        state.set(DEV_SESSION_ID, _world.DEV_SESSION)
        self.github.write_pinned_state(self.issue, state)
        self.hands_over_unstarted()
        ticks = {**_disposed.fixing(), **branch}
        with patch.object(self.issue, "get_comments", side_effect=self._comments_until_the_drop):
            runs = [self.fixes(run_agent=[OVERFLOWED], **_disposed.ON_THE_HEAD).call_count]
            runs.append(self.fixes(**ticks).call_count)
        waiting = self.waiting() is not None
        return runs, (self.pinned().get("park_reason"), waiting)

    def _comments_until_the_drop(self):
        if self.pinned().get(DEV_SESSION_ID) is None:
            raise OSError("replacement comments unavailable")
        return type(self.issue).get_comments(self.issue)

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
