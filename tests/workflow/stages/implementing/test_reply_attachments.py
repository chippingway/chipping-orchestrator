# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The same developer reply on GitHub and in the analytics sink, with collection on or off."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator.agents.backends import codex
from orchestrator.github import developer_reports
from orchestrator.observability.analytics.observations import attachments
from tests.support import task_snapshots
from tests.workflow.fixtures import _agent
from tests.workflow.stages.implementing import report_test_support as support

_DESCRIPTION = "Describe the private task."
_LINE = task_snapshots.snapshot_line(_DESCRIPTION)
_EXAMPLE = task_snapshots.snapshot_line("An example for users.")
_REPORT = f"    Preserve indentation.\r\n\r\n- ~~~text\r\n  {_EXAMPLE}\r\n  ~~~\r\nDone.  "
_READY = f"REPORT: READY\r\n{_REPORT}\r\nREPORT: END"
_QUESTION = "Which flag should I use?"
_SNAPSHOT = "task_snapshot"
_MISPLACED = "misplaced"
_TRAILER = f"{_READY}\n{_LINE}"

_INDENTED_QUESTION = f"Should the docs show this?\n\n\t{_EXAMPLE}"
_FENCED_QUESTION = f"{_QUESTION}\n\n```text\n{_EXAMPLE}\n  ```"
_LIST_QUESTION = f"{_QUESTION}\n\n- Example\n  ```text\n  {_EXAMPLE}\n   ```"
_SETEXT_QUESTION = f"{_QUESTION}\n=======\n2. Details\n   ```text\n   {_EXAMPLE}"
_HTML_EXAMPLE = "<pre>\n```\n</pre>\n"
_LINE_WITH_CR = _LINE.replace('": ', '":\r')
_INDENTED_REPORT = f"The attachment format is:\r\n\r\n    {_EXAMPLE}\r\n\r\nDone."
_PARKS = (
    (f"{_LINE}\n", "", True),
    (f"{_LINE}\n{_QUESTION}", _QUESTION, True),
    (f"{_LINE}\n{task_snapshots.QUESTION_OPTIONS}", task_snapshots.QUESTION_OPTIONS, True),
    (_INDENTED_QUESTION, _INDENTED_QUESTION, False),
    (f"{_FENCED_QUESTION}\r\n{_LINE_WITH_CR}", _FENCED_QUESTION, True),
    (f"{_LIST_QUESTION}\n{_LINE}", _LIST_QUESTION, True),
    (f"{_SETEXT_QUESTION}\n{_LINE}", _SETEXT_QUESTION, True),
    (f"{_HTML_EXAMPLE}{_LINE}\n{_QUESTION}", f"{_HTML_EXAMPLE}{_QUESTION}", True),
)
_UNSUPPORTED = 'ANALYTICS: task-snapshot v2 {"description": "A future format."}'
_BROKEN = "ANALYTICS: task-snapshot v1 {broken"
_PUBLISHABLE = (
    (f"{_LINE}\r\n{_READY}", _REPORT, _SNAPSHOT),
    (f"{_BROKEN}\n{_READY}", _REPORT, "malformed"),
    (f"REPORT: READY\r\n{_LINE}\r\n{_REPORT}\r\nREPORT: END", _REPORT, _MISPLACED),
    (f"{_LINE}\nREPORT: READY\r\n{_REPORT}\r\n{_BROKEN}\r\nREPORT: END", _REPORT, "duplicate"),
    (f"REPORT: READY\n{task_snapshots.AREA_REPORT}\nREPORT: END", task_snapshots.AREA_REPORT, None),
    (f"REPORT: READY\n{task_snapshots.PROSE_LINE}\nREPORT: END", task_snapshots.PROSE_LINE, None),
    (f"REPORT: READY\n{_UNSUPPORTED}\nREPORT: END", _UNSUPPORTED, _MISPLACED),
    (f"REPORT: READY\r\n{_INDENTED_REPORT}\r\nREPORT: END", _INDENTED_REPORT, None),
    (f"{_LINE}\nREPORT: READY\n{task_snapshots.SCHEMA_PROSE}\nREPORT: END", task_snapshots.SCHEMA_PROSE, _SNAPSHOT),
)
_REFUSED = (
    (f"- ~~~\n  sample\n   ~~~\nREPORT: READY\n{_LINE}\nDone.\nREPORT: END", _MISPLACED),
    (f"- ```text\n{_LINE}\n  ```\n{_READY}", _SNAPSHOT),
    (f"The format:\n```\nREPORT: READY\n```\n{_LINE}\n{_READY}", _SNAPSHOT),
    (f"```\nREPORT: READY\n```\n{_LINE}\n{_QUESTION}", _SNAPSHOT),
    (f"REPORT: READY\n{_LINE}\nREPORT: END", _MISPLACED),
    (_TRAILER, _MISPLACED),
    (f"{_LINE}\n{_READY}\nTrailing prose.", _SNAPSHOT),
)


class ReplyAttachmentsTest(unittest.TestCase, support._ReportDeliveryMixin):
    def test_published_report_and_digest(self) -> None:
        for message, report, event in _PUBLISHABLE:
            with self.subTest(message=message):
                task_snapshots.check_collection(self, self._published, message, report, event)

    def test_attachment_cannot_license_publication(self) -> None:
        for message, event in _REFUSED:
            with self.subTest(message=message):
                task_snapshots.check_collection(self, self._refused, message, event)
        task_snapshots.check_collection(self, self._refused, _TRAILER, _MISPLACED, False)

    def test_park_shows_public_codex_text(self) -> None:
        for message, question, supplied in _PARKS:
            with self.subTest(question=question), codex.codex_last_message_file() as scratch:
                scratch.write_bytes(message.encode())
                returned = codex.read_last_message(scratch)
                task_snapshots.check_collection(self, self._parked, returned, question, supplied)

    def test_recorder_failure_preserves_fenced_report(self) -> None:
        with patch.object(attachments, "read_task_snapshot", side_effect=ValueError("unreadable snapshot")):
            task_snapshots.check_collection(self, self._published, f"{_LINE}\n{_READY}", _REPORT, "parse_failed")

    def _published(self, path, message, report, event):
        github, issue = self.seeded()
        self.deliver(github, issue, message, analytics_log_path=path)
        posted = support.published_reports(github, 1)[0]
        self.assertEqual(developer_reports.developer_report_from_comment(posted, bot_login=None).text, report)
        digest = github.pinned_data(issue.number)[support.CURRENT_RECORD]["content"]
        self.assertEqual(digest, developer_reports.content_digest(report))
        expected = [(event, "ready")] if path and event else []
        self.assertEqual(task_snapshots.verdicts(path), expected)
        if path and event == _SNAPSHOT:
            self.assertEqual(
                task_snapshots.observations(path)[0]["description"]["text"],
                _DESCRIPTION,
            )

    def _refused(self, path, message, event, committed=True):
        github, issue = self.seeded()
        self.deliver(github, issue, message, analytics_log_path=path, has_new_commits=[False, committed])
        self.assertFalse(github.opened_prs)
        expected_park = "report_undeliverable" if committed else None
        self.assertEqual(github.pinned_data(issue.number)["park_reason"], expected_park)
        notice = github.posted_comments[-1][1]
        self.assertEqual(task_snapshots.PLACEMENT_NOTE in notice, message == _TRAILER)
        self.assertNotIn(_LINE, notice)
        expected = [(event, "malformed")] if path and event else []
        self.assertEqual(task_snapshots.verdicts(path), expected)

    def _parked(self, path, message, question, supplied):
        github, issue = self.seeded()
        returned = _agent(last_message=message, stderr="ANALYTICS: CLI diagnostics")
        self._run_implementing(github, issue, run_agent=returned, has_new_commits=False, analytics_log_path=path)
        notice = github.posted_comments[-1][1]
        self.assertNotIn(_DESCRIPTION, notice)
        self.assertIn(question.replace("\n", "\n> ") or "produced no output", notice)
        if not question:
            self.assertIn("ANALYTICS: CLI diagnostics", notice)
        expected = [(_SNAPSHOT, "no_marker")] if path and supplied else []
        self.assertEqual(task_snapshots.verdicts(path), expected)
