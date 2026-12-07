# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The same developer reply on GitHub and in the analytics sink, with collection on or off."""
from __future__ import annotations

import unittest
from unittest.mock import patch

from orchestrator.github import developer_reports
from orchestrator.observability.analytics.observations import attachments
from tests.support import codex_returns, task_snapshots
from tests.workflow.stages.implementing import report_test_support as support

_DESCRIPTION = "Describe the private task."
_LINE = task_snapshots.snapshot_line(_DESCRIPTION)
_EXAMPLE = task_snapshots.snapshot_line("An example for users.")
_REPORT = f"    Preserve indentation.\r\n\r\n- ~~~text\r\n  {_EXAMPLE}\r\n  ~~~\r\nDone.  "
_READY = f"REPORT: READY\r\n{_REPORT}\r\nREPORT: END"
_QUESTION = "Which flag should I use?"
_SNAPSHOT = "task_snapshot"
_RUNS_USED = "agent_runs_used"
_MISPLACED = "misplaced"
_TRAILER = f"{_READY}\n{_LINE}"

_INDENTED_QUESTION = f"Should the docs show this?\n\n\t{_EXAMPLE}"
_FENCED_QUESTION = f"{_QUESTION}\n\n```text\n{_EXAMPLE}\n  ```"
_LIST_QUESTION = f"{_QUESTION}\n\n- Example\n  ```text\n  {_EXAMPLE}\n   ```"
_SETEXT_QUESTION = f"{_QUESTION}\n=======\n2. Details\n   ```text\n   {_EXAMPLE}"
_HTML_EXAMPLE = "<pre>\n```\n</pre>\n"
_LINE_WITH_CR = _LINE.replace('": ', '":\r')
_INDENTED_REPORT = f"The attachment format is:\r\n\r\n    {_EXAMPLE}\r\n\r\nDone."
# A quoted heading leaves no paragraph, so the numbered line below it opens a list item.
_QUOTED_LIST = "> # Options\n2. Example\n   ```text\n   sample\n"
_QUOTED_EXAMPLE = f"> # Options\n2. Example\n    ```text\n   {_EXAMPLE}\n    ```\n{_QUESTION}"
_QUOTED_REPORT = f"{_QUOTED_LIST}    ```\n   ```\nDone."
# A quoted underline ends the quoted paragraph above it; one outside the quote continues that paragraph, and a
# numbered line below it leaves the quote, opening a list item.
_UNDERLINED_LIST = "> Options\n> =======\n2. Example\n   ```text\n   sample\n"
_LAZY_LIST = "> Options\n=======\n2. Example\n   ~~~text\n   sample\n"
_LAZY_REPORT = "> Options\n=======\n2. Example\n   <div>\n   ~~~\n   </div>\n\n   ~~~\n   sample"
_QUOTED_INDENTED_LIST = ">     Quoted code\n2. Example\n   ~~~text\n   sample\n"
# A line behind fewer quote markers ends a nested quote's fence; the quoted paragraph it starts goes on lazily.
_NESTED_QUOTE_LIST = "> > ```text\n> Quoted paragraph\nLazy continuation\n2. Example\n   ```text\n   sample\n"
# Quoted indented code leaves no paragraph to continue, so the unquoted line below starts one outside the quote.
_AFTER_QUOTED_CODE = f">     Quoted code\nOutside paragraph\n2. Example\n   ```text\n{_EXAMPLE}\n   ```\n{_QUESTION}"
# Quoted code leaves no paragraph, so the numbered line below the quote opens a list item holding the example.
_QUOTED_CODE = f"> ```text\n> Quoted code\n2. Example\n    ```text\n   {_EXAMPLE}\n   ```\n"
# Quoted raw HTML leaves no paragraph, so the unquoted line below starts one outside the quote, which the numbered
# line continues, and the fence below them is top-level.
_AFTER_QUOTED_HTML = "> <!-- note -->\nText\n2. Example\n   ~~~\n ~~~\n"
_QUOTED_HTML_EXAMPLE = f"> <!-- note -->\nText\n2. Example\n   ~~~\n{_EXAMPLE}\n   ~~~\n{_QUESTION}"
# A table leaves no paragraph, so the numbered line below it opens a list item.
_TABLE_LIST = "| Flag | Effect |\n| --- | --- |\n| --help | Show usage |\n2. Example\n   ```text\n   sample\n"
# A link reference definition is paragraph text, which the numbered line below it continues, and so is an
# underline below it.
_DEFINED_EXAMPLE = f"[ref]: /reference\n2. Example\n   ```text\n{_EXAMPLE}\n   ```\n{_QUESTION}"
_UNDERLINED_DEFINITION = f"[ref]: /reference\n===\n2. Example\n   ~~~text\n{_EXAMPLE}\n   ~~~\n\n{_QUESTION}"
# A blank line ends a list item holding nothing past its marker, so the fence below is top-level code.
_EMPTY_ITEM = "-\n\n    ~~~\n"
# Definitions alone, however many lines they span, leave the underline below them paragraph text.
_SPLIT_DEFINITION = f"[guide]:\n  /guide\n===\n2. Example\n   ~~~\n{_EXAMPLE}\n   ~~~\n\n{_QUESTION}"
# Setting aside a leading snapshot leaves an indented fence first; a notice quotes it stripped, as it does any reply.
_INDENTED_FENCE = f"   ~~~text\r\n   {_EXAMPLE}\r\n   ~~~"
# The reply's Markdown reading puts READY and END in the fence opening below the raw HTML comment.
_HTML_FENCED_READY = "```text\nAn example\n ```\n<!--\n```\n-->\n```\n"
# Codex's readers take the lone carriage return for a line break, so the acknowledgement sits beside the report.
_CODEX_ACK = f"{_LINE}\nImplemented.\rACK: No further changes.\n\n{_READY}"
_PARKS = (
    (f"{_LINE}\n", "", True),
    (f"{_LINE}\n{_QUESTION}", _QUESTION, True),
    (f"{_LINE}\n{task_snapshots.QUESTION_OPTIONS}", task_snapshots.QUESTION_OPTIONS, True),
    (_INDENTED_QUESTION, _INDENTED_QUESTION, False),
    (f"{_FENCED_QUESTION}\r\n{_LINE_WITH_CR}", _FENCED_QUESTION, True),
    (f"{_LIST_QUESTION}\n{_LINE}", _LIST_QUESTION, True),
    (f"{_SETEXT_QUESTION}\n{_LINE}", _SETEXT_QUESTION, True),
    (f"{_HTML_EXAMPLE}{_LINE}\n{_QUESTION}", f"{_HTML_EXAMPLE}{_QUESTION}", True),
    (f"{_QUOTED_LIST}{_LINE}\n{_QUESTION}", f"{_QUOTED_LIST}{_QUESTION}", True),
    (_QUOTED_EXAMPLE, _QUOTED_EXAMPLE, False),
    (f"{_UNDERLINED_LIST}{_LINE}\n{_QUESTION}", f"{_UNDERLINED_LIST}{_QUESTION}", True),
    (f"{_LAZY_LIST}{_LINE}\n\n{_QUESTION}", f"{_LAZY_LIST}\n{_QUESTION}", True),
    (f"{_QUOTED_INDENTED_LIST}{_LINE}\n\n{_QUESTION}", f"{_QUOTED_INDENTED_LIST}\n{_QUESTION}", True),
    (_UNDERLINED_DEFINITION, _UNDERLINED_DEFINITION, False),
    (f"{_LINE}\r\n\r\n{_INDENTED_FENCE}\r\n", _INDENTED_FENCE, True),
    (f"{_QUOTED_CODE}{_LINE}\n{_QUESTION}", f"{_QUOTED_CODE}{_QUESTION}", True),
    (f"{_TABLE_LIST}{_LINE}\n{_QUESTION}", f"{_TABLE_LIST}{_QUESTION}", True),
    (_DEFINED_EXAMPLE, _DEFINED_EXAMPLE, False),
    (f"{_EMPTY_ITEM}  {_LINE}\n\n{_QUESTION}", f"{_EMPTY_ITEM}\n{_QUESTION}", True),
    (_SPLIT_DEFINITION, _SPLIT_DEFINITION, False),
    (f"{_NESTED_QUOTE_LIST}{_LINE}\n{_QUESTION}", f"{_NESTED_QUOTE_LIST}{_QUESTION}", True),
    (_AFTER_QUOTED_CODE, _AFTER_QUOTED_CODE, False),
    (f"{_AFTER_QUOTED_HTML}{_LINE}\n{_QUESTION}", f"{_AFTER_QUOTED_HTML}{_QUESTION}", True),
    (_QUOTED_HTML_EXAMPLE, _QUOTED_HTML_EXAMPLE, False),
)
_PLAIN_REPORT = "Implemented the new option."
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
    (
        f"REPORT: READY\n{_QUOTED_LIST}    ```\n   {_LINE}\n   ```\nDone.\nREPORT: END",
        _QUOTED_REPORT, _MISPLACED,
    ),
    (f"REPORT: READY\n\n{_LAZY_REPORT}\n{_LINE}\nREPORT: END", _LAZY_REPORT, _MISPLACED),
    # A lone carriage return ends a line, as Markdown reads one.
    (f"REPORT: READY\n{_PLAIN_REPORT}\r{_LINE}\nREPORT: END", _PLAIN_REPORT, _MISPLACED),
)
_REFUSED = (
    (f"- ~~~\n  sample\n   ~~~\nREPORT: READY\n{_LINE}\nDone.\nREPORT: END", _MISPLACED),
    (f"- ```text\n{_LINE}\n  ```\n{_READY}", _SNAPSHOT),
    (f"The format:\n```\nREPORT: READY\n```\n{_LINE}\n{_READY}", _SNAPSHOT),
    (f"```\nREPORT: READY\n```\n{_LINE}\n{_QUESTION}", _SNAPSHOT),
    (f"REPORT: READY\n{_LINE}\nREPORT: END", _MISPLACED),
    (_TRAILER, _MISPLACED),
    (f"{_LINE}\n{_READY}\nTrailing prose.", _SNAPSHOT),
    (f"{_LINE}\n{_HTML_FENCED_READY}{_READY}", _SNAPSHOT),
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
        # Codex's notice quotes the public text with universal newlines, the snapshot read from the reply as written.
        for message, question, supplied in _PARKS:
            with self.subTest(question=question):
                shown = question.replace("\r\n", "\n").strip()
                task_snapshots.check_collection(self, self._parked, message, shown, supplied)

    def test_recorder_failure_preserves_fenced_report(self) -> None:
        with patch.object(attachments, "read_task_snapshot", side_effect=ValueError("unreadable snapshot")):
            task_snapshots.check_collection(self, self._published, f"{_LINE}\n{_READY}", _REPORT, "parse_failed")

    def _published(self, path, message, report, event):
        github, issue = self.seeded()
        self.deliver(github, issue, message, analytics_log_path=path)
        posted = support.published_reports(github, 1)[0]
        self.assertEqual(developer_reports.developer_report_from_comment(posted, bot_login=None).text, report)
        pinned = github.pinned_data(issue.number)
        self.assertEqual(pinned[support.CURRENT_RECORD]["content"], developer_reports.content_digest(report))
        self.assertEqual(pinned[_RUNS_USED], 1)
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
        pinned = github.pinned_data(issue.number)
        self.assertEqual(
            (pinned["park_reason"], pinned[_RUNS_USED]), ("report_undeliverable" if committed else None, 1),
        )
        notice = github.posted_comments[-1][1]
        self.assertEqual(task_snapshots.PLACEMENT_NOTE in notice, message == _TRAILER)
        self.assertNotIn(_LINE, notice)
        expected = [(event, "malformed")] if path and event else []
        self.assertEqual(task_snapshots.verdicts(path), expected)

    def _parked(self, path, message, question, supplied):
        github, issue = self.seeded()
        returned = codex_returns.completed(message, stderr="ANALYTICS: CLI diagnostics")
        self._run_implementing(github, issue, run_agent=returned, has_new_commits=False, analytics_log_path=path)
        notice = github.posted_comments[-1][1]
        self.assertNotIn(_DESCRIPTION, notice)
        self.assertIn(question.replace("\n", "\n> ") or "produced no output", notice)
        if not question:
            self.assertIn("ANALYTICS: CLI diagnostics", notice)
        expected = [(_SNAPSHOT, "no_marker")] if path and supplied else []
        self.assertEqual(task_snapshots.verdicts(path), expected)


class CodexAcknowledgementTest(unittest.TestCase, support._ReportDeliveryMixin):
    """A Codex report beside an acknowledgement its readers see is refused, as on any reply."""

    def test_codex_ack_beside_report_is_refused(self) -> None:
        task_snapshots.check_collection(self, self._refused, _CODEX_ACK)

    def _refused(self, path, message):
        github, issue = self.seeded()
        returned = codex_returns.completed(message)
        self._run_implementing(
            github, issue, run_agent=returned, has_new_commits=[False, True], analytics_log_path=path,
        )
        self.assertFalse(github.opened_prs)
        self.assertEqual(github.pinned_data(issue.number)["park_reason"], "report_undeliverable")
        expected = [(_SNAPSHOT, "malformed")] if path else []
        self.assertEqual(task_snapshots.verdicts(path), expected)


class CheckoutNoticeTest(unittest.TestCase, support._ReportDeliveryMixin):
    """A checkout park quotes the public reply, stripped as any reply is, without the snapshot above it."""

    def test_checkout_park_quotes_the_public_text(self) -> None:
        quoted = _INDENTED_FENCE.strip().replace("\n", "\n> ")
        for tree in ({"dirty_files": ("README.md",)}, {"tree_readable": False}):
            with self.subTest(tree=tree):
                github, issue = self.seeded()
                self.deliver(github, issue, f"{_LINE}\r\n\r\n{_INDENTED_FENCE}\r\n", **tree)
                notice = github.posted_comments[-1][1]
                self.assertNotIn(_DESCRIPTION, notice)
                self.assertIn(f"> {quoted}", notice)
