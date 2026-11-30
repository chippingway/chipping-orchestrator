# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The replies a parked rebase's resolution road quotes are delivered once a launched run is back."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator.agents.models import AgentResult
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import comments as _comments, drift, prompt_notes
from orchestrator.workflow.stages.conflicts import models as _models
from tests.support import task_snapshots
from tests.support.fakes import FakeComment, FakeGitHubClient, FakeUser, make_issue
from tests.workflow import drift_reports as world
from tests.workflow.stages.conflicts import drift_report_support as conflict

DELIVERED_ID = 100
STAMPED_OVER_ID = 110
NOTICE_ID = 120
REPLY_ID = 130
DELIVERED_THROUGH = "delivered_through_comment_id"


def _comment(comment_id: int, body: str) -> FakeComment:
    return FakeComment(id=comment_id, body=body, user=FakeUser("alice"))


class ResolutionReplyDeliveryTest(unittest.TestCase):
    """The reply boundary goes over the batch before the run; delivery waits for one that was launched.

    The stretch then moves over the quoted reply only where the thread
    between it and that reply holds nothing anybody is owed: a reply the
    park's notice was stamped over keeps it below.
    """

    def test_a_launched_run_delivers_the_quoted_reply(self) -> None:
        for case, invoked, below, through in (
            ("a launched run", True, (), REPLY_ID),
            ("a refused launch", False, (), DELIVERED_ID),
            ("a reply the notice was stamped over", True, (STAMPED_OVER_ID,), DELIVERED_ID),
        ):
            with self.subTest(case=case):
                self.assertEqual(self._delivered(invoked, below).get(DELIVERED_THROUGH), through)

    def _delivered(self, invoked: bool, below: tuple) -> PinnedState:
        """The record a resolution run leaves, launched where `invoked`, `below` written ahead of the notice."""
        issue = make_issue(1, comments=[
            *(_comment(found, "keep the old column") for found in below),
            _comment(NOTICE_ID, _comments._with_orch_marker("rebase conflicted")),
            _comment(REPLY_ID, "take theirs"),
        ])
        state = PinnedState(state_data={
            "last_action_comment_id": REPLY_ID, "delivered_after_comment_id": 0, DELIVERED_THROUGH: DELIVERED_ID,
        })
        reply = _models._ParkedReply("take theirs", REPLY_ID, quoted=frozenset((REPLY_ID,)))
        run_result = AgentResult(None, "", 0, False, "", "", invoked=invoked)
        reply.delivered_by(run_result, FakeGitHubClient([issue]), issue, state)
        return state


class DeferredRequirementsTest(unittest.TestCase, conflict._ConflictDriftReportMixin):
    """Only a fresh conversation sees an issue edit deferred while the checkout is ahead."""

    def test_resumed_and_fresh_prompt_requirements(self) -> None:
        for session in (world.DEV_SESSION, None):
            with self.subTest(session=session):
                self.seeded_on_conflict(awaiting_human=True, park_reason="agent_timeout", dev_session_id=session)
                world.human_reply(self, "Use the upstream name.")
                baseline = self.pinned()["user_content_hash"]
                with task_snapshots.collection(True) as path:
                    run = self.drift(
                        f"{task_snapshots.snapshot_line()}\nWhich file should I resolve?",
                        **world.STRANDED, analytics_log_path=path,
                    )["run_agent"]
                    self.assertEqual(
                        [row["requirements_revision"] for row in task_snapshots.observations(path)],
                        [self.handed() if session is None else baseline],
                    )
                run.assert_called_once()
                prompt = run.call_args.args[1]
                self.assertIn("Use the upstream name.", prompt)
                self.assertEqual(self.issue.body in prompt, session is None)
                self.assertEqual(self.pinned()["user_content_hash"], baseline)


class EditedRetryTest(unittest.TestCase, conflict._ConflictDriftReportMixin):
    """A retry command becomes guidance between classification and the report-owed conflict prompt."""

    def setUp(self) -> None:
        self.seeded_on_conflict(documented=False)
        self.drift("Committed the fix without a report.")
        world.human_reply(self)
        self.drift(conflict.TIMED_OUT, **world.STRANDED)
        world.human_reply(self, "/orchestrator continue")
        self.command = self.issue.comments[-1]

    def test_edited_retry_command_remains_drift(self) -> None:
        before = self.handed()
        with patch.object(self.github, "comments_after", side_effect=self._edit_after_read):
            ran = self.drift(conflict.TIMED_OUT, **world.STRANDED)
        prompt = ran["run_agent"].call_args.args[1]
        self.assertIn(prompt_notes._CONTINUE_RETRY_PROMPT, prompt)
        self.assertNotIn(self.command.body, prompt)
        state = self.github.read_pinned_state(self.issue)
        self.assertGreaterEqual(state.get("last_action_comment_id"), self.command.id)
        self.assertEqual(state.get("user_content_hash"), before)
        changed = drift._detect_user_content_change(self.github, self.issue, state)
        self.assertEqual(changed, self.handed())

    def _edit_after_read(self, issue, after_id, **options):
        batch = type(self.github).comments_after(self.github, issue, after_id, **options)
        selected = {seen.id for seen in batch}
        if options.get("comments") is not None and self.command.id in selected:
            self.command.edit("Continue, and also rename the exported field.")
        return batch


if __name__ == "__main__":
    unittest.main()
