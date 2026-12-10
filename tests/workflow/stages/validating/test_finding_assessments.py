# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The scores the developer a reviewer's change request is handed gives that request's items.

Each round's developer, or its Antigravity continuation, scores its request's
items under its review beside its task snapshot; the line is published
nowhere, and the request goes on the same whatever the sink does. The live
round reads the request's findings once, for its review batch and the prompt
alike. A human's
answer to the developer's question delivers no findings, so its resume asks
for none and scores given anyway are `unrequested`, as on the route a human's
pull-request comment opens. A request numbering no item asks for the line's
empty object, which scores nothing. A captured fix's recovery and a report-only
refresh record and ask nothing. A replay is in
`test_review_feedback_recovery.py`.
"""
from __future__ import annotations

import contextlib
import unittest
from unittest.mock import patch

from orchestrator.agents.models import ToolLifecycle
from orchestrator.observability.analytics import sink as _analytics_sink
from orchestrator.observability.analytics.observations import assessments, attachments, findings
from orchestrator.workflow.engine import prompt_notes
from tests.support import task_snapshots as _sinks
from tests.workflow import captured_fixes as _held, fix_reports as _fix_world
from tests.workflow.fixtures import LABEL_VALIDATING, _agent, _reported
from tests.workflow.stages.validating import (
    disposed_verdict_test_support as _disposed,
    report_refresh_test_support as _refresh,
    resumed_verdict_test_support as _resumed,
    review_verdict_readings as _read,
    review_verdict_test_support as _world,
    review_write_test_support as _roads,
)

# Each sink setting, how it is stood in, and what the developer's scores record under it.
_SINK_SETTINGS = (
    ("recording", contextlib.nullcontext, [4]),
    ("off", contextlib.nullcontext, []),
    ("findings unread", lambda: patch.object(findings, "read_findings", side_effect=RuntimeError("no")),
     ["unrequested"]),
    ("scores unread", lambda: patch.object(assessments, "read_assessments", side_effect=RuntimeError("no")),
     ["parse_failed"]),
)

# Each way the review batch is left -- recorded, off, refused its append, or its findings unread -- beside whether
# the sink is on.
_UNREAD = "unread"
_BATCH_SETTINGS = (
    ("recorded", contextlib.nullcontext, True),
    ("off", contextlib.nullcontext, False),
    ("refused", lambda: patch.object(_analytics_sink, "write_jsonl_lines", side_effect=OSError("full")), True),
    (_UNREAD, lambda: patch.object(findings, "read_findings", side_effect=RuntimeError("no")), True),
)

# What the developer handed a request asks in place of a fix, and the human's answer.
_QUESTION = "Should the slow tests get a job of their own?"
_ANSWER = "Keep them in the main job."

# A change request numbering no item, and the line its developer is asked for in place of scores.
_UNNUMBERED = "Handle a failed checkout before reading HEAD.\n\nVERDICT: CHANGES_REQUESTED"
_EMPTY = f"{attachments.PREFIX} {attachments.FINDING_ASSESSMENTS} v{attachments.FINDING_ASSESSMENTS_VERSION} {{}}"

# An Antigravity developer run stopped mid-command, which the same tick continues.
_STOPPED = _agent(
    session_id=_world.DEV_SESSION, exit_code=1,
    unfinished_steps=(ToolLifecycle(step_index=1, tool_name="run_command", state="ACTIVE"),),
)


def _scoring(*before) -> dict:
    """A tick whose developer, after the runs `before`, snapshots its task, scores the one item, answers, and pushes."""
    run = _disposed.fixing()
    reply = f"{_sinks.snapshot_line()}\n{_sinks.SCORES}\n{_reported('fixed')}"
    scored = _agent(session_id=_world.DEV_SESSION, last_message=reply)
    run[_world.RUN_AGENT] = [*before, scored]
    return run


def _scores(sink) -> list:
    """Each score, or diagnostic category, the developer's replies recorded on `sink`, oldest first."""
    return [score for _, score in _sinks.scored(sink)]


def _scored_under(sink) -> list:
    """The item each review batch on `sink` numbers, scored 4 under that review, oldest first."""
    reviews = [record["review_ref"] for record in _sinks.reviews(sink) if "finding_ref" not in record]
    return [(f"{review}#1", 4) for review in reviews]


class FindingAssessmentTest(_resumed.ResumedVerdictWorld, unittest.TestCase):
    """What the developer handed a change request is asked, and what its scores record."""

    def setUp(self) -> None:
        super().setUp()
        self.sink = self.enterContext(_sinks.collection(True))
        self.analytics_sink = self.sink

    def test_each_review_round_is_scored_on_its_own(self) -> None:
        # Two rounds, a later report settled between them.
        first = self.returns(_world.FAILED_REQUEST, **_scoring())[_world.RUN_AGENT]
        _read.settles_a_later_report(self)
        later = self.returns(_resumed.UNDECLARED_REQUEST, **_scoring())[_world.RUN_AGENT]
        scored = _sinks.scored(self.sink)
        self.assertEqual(scored, _scored_under(self.sink))
        self.assertEqual(len(set(scored)), 2)
        snapshots = [row["event"] for row in _sinks.observations(self.sink)]
        self.assertEqual(snapshots, ["task_snapshot", "task_snapshot"])
        for ran in (first, later):
            self.assertIn(_sinks.ASKED, ran.call_args.args[1])

    def test_a_continuation_keeps_the_request(self) -> None:
        # An Antigravity fix stopped mid-command is continued in the same tick.
        _roads.Writes({"dev_agent": "agy"})(self)
        ran = self.returns(_world.FAILED_REQUEST, **_scoring(_STOPPED))[_world.RUN_AGENT]
        prompts = [launch.args[1] for launch in ran.call_args_list]
        self.assertTrue(prompts[1].startswith(prompt_notes._DEVELOPER_AGY_RECOVERY_PROMPT))
        for prompt in prompts:
            self.assertIn(_sinks.ASKED, prompt)
        self.assertEqual(_sinks.scored(self.sink), _scored_under(self.sink))

    def test_a_request_goes_on_whatever_the_sink_does(self) -> None:
        # The same labels, findings handed on, runs, and accounting.
        outcomes = {}
        for name, setting, scores in _SINK_SETTINGS:
            with self.subTest(name):
                self.setUp()
                if not scores:
                    self.analytics_sink = None
                with setting():
                    ran = self.returns(_world.FAILED_REQUEST, **_scoring())[_world.RUN_AGENT]
                outcomes[name] = self._left_by(ran)
                self.assertEqual(outcomes[name], next(iter(outcomes.values())))
                self.assertEqual(_scores(self.sink), scores)
                self.assertNotIn(attachments.FINDING_ASSESSMENTS, self._published())

    def test_a_human_answer_alone_asks_for_no_score(self) -> None:
        # The question's reply has no line (`missing`); the answer's resume asks nothing, yet is scored.
        question = {**_disposed.fixing(), **_disposed.ON_THE_HEAD}
        question[_world.RUN_AGENT] = [_agent(session_id=_world.DEV_SESSION, last_message=_QUESTION)]
        self.returns(_world.FAILED_REQUEST, **question)
        self.asks_to_continue(_ANSWER)
        answered = self.fixes(**_scoring()).call_args.args[1]
        self.assertIn(_ANSWER, answered)
        self.assertNotIn(attachments.FINDING_ASSESSMENTS, answered)
        self.assertEqual(_scores(self.sink), ["missing", "unrequested"])

    def _left_by(self, ran) -> tuple:
        """The labels, whether the findings were handed on, the runs, and the accounting a tick that ran `ran` left."""
        handed = _disposed.handed_on(self, ran.call_args.args[1])
        return (self.labels(), handed, ran.call_count, self.spent())

    def _published(self) -> str:
        """Every text this issue posted: on the issue, on the pull request, and as its description."""
        issue = [said for _, said in self.github.posted_comments]
        pull = [said.body for said in self.pull_request.issue_comments]
        return "\n".join((*issue, *pull, self.pull_request.body or ""))


class DeliveredRequestTest(_resumed.ResumedVerdictWorld, unittest.TestCase):
    """What a live change request delivers: its items read once, even where it numbers none."""

    def test_one_reading_serves_batch_and_prompt(self) -> None:
        # The prompt asks for the items wherever they read, whatever becomes of the batch.
        for name, setting, enabled in _BATCH_SETTINGS:
            with self.subTest(name):
                self.setUp()
                self.analytics_sink = self.enterContext(_sinks.collection(enabled))
                with setting(), patch.object(findings, "read_findings", wraps=findings.read_findings):
                    ran = self.returns(_world.FAILED_REQUEST, **_scoring())[_world.RUN_AGENT]
                    self.assertEqual(findings.read_findings.call_count, 1)
                prompt = ran.call_args.args[1]
                self.assertEqual(_sinks.ASKED in prompt, name != _UNREAD)


    def test_an_empty_object_answers_it(self) -> None:
        self.analytics_sink = self.enterContext(_sinks.collection(True))
        run = _disposed.fixing()
        reply = f"{_EMPTY}\n{_reported('fixed')}"
        run[_world.RUN_AGENT] = [_agent(session_id=_world.DEV_SESSION, last_message=reply)]
        ran = self.returns(_UNNUMBERED, **run)[_world.RUN_AGENT]
        prompt = ran.call_args.args[1]
        self.assertIn(_UNNUMBERED.partition("\n")[0], prompt)
        self.assertIn(f"  {_EMPTY}\n", prompt)
        self.assertEqual(_scores(self.analytics_sink), [])


class RecoveredFixTest(unittest.TestCase, _held.CapturedFixTicks):
    """A fix whose return was captured under a hold, finished by a recovery that runs no developer."""

    def test_a_recovery_records_nothing(self) -> None:
        sink = self.enterContext(_sinks.collection(True))
        self.seeded(_world.ISSUE, _world.PR, LABEL_VALIDATING)
        self.held_fix(f"{_sinks.SCORES}\n{_fix_world.reported()}", analytics_log_path=sink)
        self.assertEqual(_scores(sink), [4])
        self.unheld(analytics_log_path=sink, **_held.COMMITTED)
        self.assertEqual(_scores(sink), [4])


class RefreshedReportTest(unittest.TestCase, _refresh._RefreshedReports):
    """A report a rebase owes, which the developer is asked for alone."""

    def test_a_refresh_asks_for_no_score(self) -> None:
        self.rebased()
        refreshed = self.refreshed(_refresh.fresh())[_world.RUN_AGENT]
        self.assertNotIn(attachments.FINDING_ASSESSMENTS, refreshed.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
