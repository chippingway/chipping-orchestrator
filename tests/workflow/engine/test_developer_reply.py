# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Public reply text, original attachment offsets and report grammar at the workflow boundary."""
from __future__ import annotations

import unittest
from functools import partial
from unittest.mock import patch

from orchestrator.observability.analytics.observations import attachments
from orchestrator.workflow.engine import (
    developer_reply,
    messages,
    report_outcome_models as outcomes,
    review_findings_fences,
)
from tests.support import task_snapshots

_LINE = task_snapshots.snapshot_line()
_EXAMPLE = f"```text\r\n{_LINE}\r\n```"
# A quoted paragraph nested deeper than an exhaustive search over its quote markers could read in time.
_QUOTE_DEPTH = 34
_DEEP_QUOTE = "> " * _QUOTE_DEPTH
# A backslash escapes the pipe, so this table header holds one cell.
_ESCAPED_PIPE = r"| a \| b |"
# A report, and replies ending on it beside a malformed v1 line where a fence reader could misread it: a lone carriage
# return putting a fence run at a line's start in either kind's payload, a score header, read as never written,
# between two indented runs, and one behind a snapshot that a lone carriage return parts from the list item before it,
# where the empty line after them still ends that item as written.
_FIXED = "Fixed the off-by-one error."
_REPORT = f"REPORT: READY\n{_FIXED}\nREPORT: END"
_READY = outcomes._ReadyReport(_FIXED)
_FIXES = 'ANALYTICS: task-snapshot v1 {"description":"Fixes."}\n'
_LISTED_RETURN = f"- list\n  Progress\r  {_FIXES}"
_OUTSIDE_LIST = f"\nOutside the list\n  ~~~\n  example\n~~~\n{_REPORT}"
# A v1 line of the kind `{0}` names above a list item, opened by `2.` only where no paragraph is open above it, whose
# fence holds an example line of that kind.
_LISTED_EXAMPLE = "ANALYTICS: {0} v1 {{}}\n2. Example\n    ~~~\n   ANALYTICS: {0} v1 {{}}\n    ~~~\n\nDone."
# Replies the plain reader reads as READY and as malformed, each read alike behind a malformed score line.
_SCORE_LINE = "ANALYTICS: finding-assessments v1 broken\n"
# A report whose fenced example heads a line the reading for attachments has held back since the snapshot.
_FENCED_BODY = "Verified the fix.\n\n```text\nANALYTICS: finding-assessments v1 {}\n```"
_FENCED_REPORT = f"{_FIXES}{_SCORE_LINE}REPORT: READY\n{_FENCED_BODY}\nREPORT: END"
_PLAINLY_READ = (
    (f"~~~\n ~~~\n~~~\n{_REPORT}", _READY),
    (f"~~~\n ~~~\n{_REPORT}", outcomes._ReportRefusal.MALFORMED),
)
_AROUND_FENCES = (
    *((_REPORT, f"ANALYTICS: {kind} v1 [\r```\n{_REPORT}") for kind in ("task-snapshot", "finding-assessments")),
    (f"    ~~~\n    ~~~\n{_REPORT}", f"    ~~~\n{_SCORE_LINE}    ~~~\n{_REPORT}"),
    (f"{_LISTED_RETURN}{_OUTSIDE_LIST}", f"{_LISTED_RETURN}{_SCORE_LINE}{_OUTSIDE_LIST}"),
)
# A list item's fence around a snapshot line, which ends the item, so the line meant to close that fence opens one
# around the report.
_ITEM_FENCE = "2. Example\n   ~~~\n{}   ~~~\nREPORT: READY\nDone.\nREPORT: END"
# Snapshot replies the possible-fence check reads as written: a header ending a list, so the fence below it is
# top-level and closes before the report, and one between two indented runs, after which a run may open a fence.
_SNAPSHOT_AS_WRITTEN = (
    (f"- list\n\n{_FIXES}  ~~~\n  example\n~~~\n{_REPORT}", _READY),
    (f"    ~~~\n{_FIXES}    ~~~\n{_REPORT}", outcomes._ReportRefusal.MALFORMED),
)
# A question whose paragraph keeps the numbered example below it out of a list, so the example's score line is fenced,
# and the same question with a malformed score header or a snapshot header behind the lone carriage return its CRLF
# splits into, beside the one line each withholds.
_EXAMPLE_ITEM = f"2. Example\n   ~~~\n{task_snapshots.SCORES}\n   ~~~\nWhich option?"
_EXAMPLE_QUESTION = f"Progress\r\n{_EXAMPLE_ITEM}"
_JOINED_QUESTIONS = tuple(
    (f"Progress\r{header}\n{_EXAMPLE_ITEM}", header.rstrip("\n")) for header in (_SCORE_LINE, _FIXES)
)
# A list item whose HTML comment holds a fence run, so the Markdown framing reads the run below the comment as opening
# a fence around READY, a marker line `report_markers` reads all the same; and a prefix behind the lone carriage return
# Claude keeps in its reply, where the framing finds a marker line and `report_markers` reads none.
_COMMENTED_RUN = "- <!--\n  ~~~\n  -->\n  ~~~\n  REPORT: READY\n  Done.\n"
_ENDED = f"{_COMMENTED_RUN}  REPORT: END\n"
_BEHIND_RETURN = "Progress\rREPORT: example\n"
_QUESTION = f"{_BEHIND_RETURN}Which option?\n"
# Replies with and without a score line around those markers, each beside its public text, outcome, and whether a
# withheld line follows the report, then why the score line is not placed, if it is not.
_PLACED_BY_MARKERS = (
    (f"{_ENDED}{_SCORE_LINE}", (_ENDED, outcomes._ReportRefusal.MALFORMED, True), attachments.Problem.MISPLACED),
    (
        f"{_COMMENTED_RUN}{task_snapshots.SCORES}\nREPORT: END",
        (f"{_COMMENTED_RUN}REPORT: END", outcomes._ReadyReport("  Done."), False), attachments.Problem.MISPLACED,
    ),
    (_QUESTION, (_QUESTION, outcomes._ReportRefusal.NO_MARKER, False), attachments.Problem.MISSING),
    (f"{_QUESTION}{_SCORE_LINE.strip()}", (_QUESTION, outcomes._ReportRefusal.NO_MARKER, False), None),
    (
        f"{_BEHIND_RETURN}{task_snapshots.SCORES}\n{_REPORT}",
        (f"{_BEHIND_RETURN}{_REPORT}", _READY, False), None,
    ),
)


def _unplaced(attachment: attachments.AttachmentLines) -> attachments.Problem | None:
    """Why the score line a reply holds is not read, if it is not."""
    problem = attachment.placed(attachments.FINDING_ASSESSMENTS).problem
    return None if problem is None else problem.category


class DeveloperReplyTest(unittest.TestCase):
    def test_prose_and_code_examples_remain_public(self) -> None:
        for body in (
            task_snapshots.AREA_REPORT, task_snapshots.PROSE_LINE, task_snapshots.SCHEMA_PROSE,
            _EXAMPLE, f"    {_LINE}", f" \t{_LINE}",
            "ANALYTICS:", "ANALYTICS: task-snapshot v1",
        ):
            message = f"REPORT: READY\n{body}\nREPORT: END"
            with self.subTest(body=body):
                frame = developer_reply.frame(message)
                self.assertEqual(frame.public_text, message)
                self.assertEqual(frame.outcome(), outcomes._ReadyReport(body))
                self.assertEqual(frame.attachment.lines, ())
        frame = developer_reply.frame(task_snapshots.QUESTION_OPTIONS)
        self.assertEqual(frame.public_text, task_snapshots.QUESTION_OPTIONS)
        self.assertEqual(frame.attachment.lines, ())
        self.assertIs(frame.outcome(), outcomes._ReportRefusal.NO_MARKER)

    def test_only_the_current_header_is_withheld(self) -> None:
        for line, withheld in (
            (_LINE, True),
            (f"   {_LINE}", True),
            (_LINE.replace("v1 ", "v1\t"), True),
            ("  ANALYTICS: task-snapshot v1 {broken", True),
            (_LINE.replace("v1", "v2"), False), (_LINE.replace("task-snapshot", "other-kind"), False),
        ):
            with self.subTest(line=line):
                report = f"REPORT: READY\r\n{_EXAMPLE}\r\nREPORT: END"
                message = f"{line}\r\n{report}"
                frame = developer_reply.frame(message)
                self.assertEqual(frame.public_text, report if withheld else message)
                self.assertEqual(frame.outcome(), outcomes._ReadyReport(_EXAMPLE))
                self.assertEqual(len(frame.attachment.lines), 1)
                self.assertEqual(
                    frame.attachment.lines[0].span(), (0, len(line)),
                )
                self.assertEqual(frame.attachment.outcome_at, message.index("REPORT: READY"))

    def test_snapshot_after_a_top_level_fence(self) -> None:
        for opening, closing in (
            ("```text", " ```"), (" ~~~", "  ~~~~"), ("  ```", "   ```\t"), ("   ~~~", "~~~"),
        ):
            with self.subTest(opening=opening, closing=closing):
                example = f"{opening}\r\n    {closing.strip()}\r\n{_LINE}\r\n{closing}\r\n"
                report = "REPORT: READY\r\nDone.\r\nREPORT: END"
                frame = developer_reply.frame(f"{example}{_LINE}\r\n{report}")
                self.assertEqual(frame.public_text, f"{example}{report}")
                self.assertEqual(frame.outcome(), outcomes._ReadyReport("Done."))
                self.assertEqual(
                    [line.start() for line in frame.attachment.lines], [len(example)],
                )

    def test_dedented_list_fence_can_open_a_new_block(self) -> None:
        message = f"- Example\n  ```text\n  sample\n ```\n{_LINE}"
        frame = developer_reply.frame(message)
        self.assertEqual(frame.public_text, message)
        self.assertEqual(frame.attachment.lines, ())

    def test_raw_html_cannot_open_a_fence(self) -> None:
        for html in (
            '<PRE class="sample">\r\n\r\n~~~\r\n</pRe>\r\n',
            "<!-- note\n```\n-->\n", "<?example\n```\n?>\n",
            "<![CDATA[\n```\n]]>\n", "<!DOCTYPE\n```\n>\n",
            "Text\n<div>\n```\n</div>\n\n", '<custom-tag id="1">\n```\n\n',
            "- <pre>\n  ```\n", "- A paragraph\n<pre>\n```\n</pre>\n", "> A quoted paragraph\n<custom-tag>\n```\n\n",
        ):
            with self.subTest(html=html):
                example = f"{html}~~~\n{_LINE}\n~~~\n"
                frame = developer_reply.frame(f"{example}{_LINE}\nWhich example?")
                self.assertEqual(frame.public_text, f"{example}Which example?")
                starts = [line.start() for line in frame.attachment.lines]
                self.assertEqual(starts, [len(example)])

    def test_html_inside_code_or_a_paragraph(self) -> None:
        for before in ("<pre></pre>", "    <pre>", "A paragraph\n<custom-tag>", "```\n<pre>\n```"):
            with self.subTest(before=before):
                example = f"{before}\n~~~\n{_LINE}\n~~~\n"
                frame = developer_reply.frame(f"{example}{_LINE}")
                self.assertEqual(frame.public_text, example)
                starts = [line.start() for line in frame.attachment.lines]
                self.assertEqual(starts, [len(example)])

    def test_an_attachment_cannot_repair_a_report(self) -> None:
        for message in (f"REPORT: READY\n{_LINE}\nREPORT: END", f"REPORT: READY\nDone.\nREPORT: END\n{_LINE}"):
            with self.subTest(message=message):
                frame = developer_reply.frame(message)
                self.assertNotIn(_LINE, frame.public_text)
                self.assertIs(frame.outcome(), outcomes._ReportRefusal.MALFORMED)


class ParagraphBeforeListTest(unittest.TestCase):
    def test_list_fence_ends_at_the_dedented_snapshot(self) -> None:
        for heading in (
            "Heading\r\n=======", "Heading\r\n   =\t", "Heading\r\n--", "Heading\r\n-",
            "> # Options", "> > ---", ">", "> ```text", "> Options\r\n> =======", "> ```text\r\n> Quoted code",
            "| Flag | Effect |\r\n| --- | --- |\r\n| --help | Show usage |", "Flag | Effect\r\n--- | ---",
            "> | a | b |\r\n> | - | - |", "- | a | b |\r\n  | - | - |", "> Quoted text", "> Options\r\n=======",
            f"{_DEEP_QUOTE}Quoted text", ">     Quoted code", "> ~~~\r\n> code\r\n> ~~~~\r\n> Quoted text\r\nLazy text",
            "[ref]: /reference\r\n===\r\n===", "Text\r\n[ref]: /reference\r\n===", "> [ref]: /reference\r\n> ===",
            '[ref]: /reference\r\n"Title" text\r\n===', "[ref]: /reference)\r\n===",
            "> > ```text\r\n> Quoted paragraph\r\nLazy continuation", "> Quoted text\r\n>     continued\r\nLazy text",
            "[ref]: /reference\r\n===\r\n[two]: /x\r\n===",
        ):
            with self.subTest(heading=heading):
                example = f"{heading}\r\n2. Details\r\n   ```text\r\n   {_LINE}\r\n"
                frame = developer_reply.frame(f"{example}{_LINE}\r\nWhich case?")
                self.assertEqual(frame.public_text, f"{example}Which case?")
                spans = [line.span() for line in frame.attachment.lines]
                start = len(example)
                self.assertEqual(spans, [(start, start + len(_LINE))])

    def test_a_withheld_header_opens_no_paragraph(self) -> None:
        for kind in ("task-snapshot", "finding-assessments"):
            with self.subTest(kind=kind):
                written = _LISTED_EXAMPLE.format(kind)
                frame = developer_reply.frame(written)
                self.assertEqual(frame.public_text, written.split("\n", 1)[1])
                self.assertEqual(len(frame.attachment.lines), 1)

    def test_score_header_opens_no_marker_paragraph(self) -> None:
        written = _ITEM_FENCE.format(_FIXES)
        for reply in (written, f"{_SCORE_LINE}{written}"):
            with self.subTest(reply=reply):
                report = developer_reply.read_return(reply, None)[0]
                self.assertEqual(report.text, _ITEM_FENCE.format(""))
                self.assertIs(report.outcome, outcomes._ReportRefusal.MALFORMED)

    def test_possible_fences_read_a_snapshot_header(self) -> None:
        for reply, outcome in _SNAPSHOT_AS_WRITTEN:
            with self.subTest(reply=reply):
                report = developer_reply.read_return(reply, None)[0]
                public = reply.replace(_FIXES, "")
                self.assertEqual((report.text, report.outcome), (public, outcome))

    def test_lazy_line_heads_the_table_below_it(self) -> None:
        for lazy, kept in (("c", True), ("c | d", False)):
            with self.subTest(lazy=lazy):
                list_fence = f"- a | b\n{lazy}\n  --|--\n  2. Details\n     ```text\n  {_LINE}\n     ```\n"
                frame = developer_reply.frame(f"{list_fence}Which case?")
                self.assertEqual(not frame.attachment.lines, kept)

    def test_lazy_definition_keeps_an_underline_text(self) -> None:
        for lazy, kept in (("[b]: /y", True), ("b", False)):
            with self.subTest(lazy=lazy):
                list_fence = f"- [a]: /x\n{lazy}\n  ===\n  2. Details\n     ```text\n  {_LINE}\n     ```\n"
                frame = developer_reply.frame(f"{list_fence}Which case?")
                self.assertEqual(not frame.attachment.lines, kept)

    def test_plain_paragraph_keeps_a_top_level_fence(self) -> None:
        for paragraph in (
            "=======", "Heading\n    ===", "Heading\n= =", "> ~~~\n> code\nText", "Text\n[ref]: /reference",
            "[ref]: /reference", '[ref]: <a b> "Title"', "[ref]: /reference\n===", "[ref]: /reference\n---",
            "[ref]: /reference\n[two]: /x\n===", "Text\n| - | - |", f"{_ESCAPED_PIPE}\n| - | - |",
            "| a | b |\n    | - | - |", "| a | b |\n| - | - |\n\nText", "- | a | b |\n  | - | - |\nText",
            "> | a | b |\n> | - | - |\nText", "[ref]:\n  /reference\n===", '[ref]: /reference\n"Title"\n===',
            "[two\nlines]: /reference\n===", "[ref]: /a((b))\n===", "[ref]: /a(\n===",
            ">     Quoted code\nOutside paragraph", "> <!-- note -->\nText", "> <div>\n> text\nText",
            "> <!--\n> note\n> -->\nText", "> > <!-- note -->\nText",
        ):
            with self.subTest(paragraph=paragraph):
                message = f"{paragraph}\n2. Details\n   ```text\n{_LINE}"
                frame = developer_reply.frame(message)
                self.assertEqual(frame.public_text, message)
                self.assertEqual(frame.attachment.lines, ())


class EmptyListItemTest(unittest.TestCase):
    def test_shallow_blank_line_ends_an_empty_item(self) -> None:
        for listed, kept in (
            ("-\n\n    ~~~\n  {}\n", False), ("-\n\n  ~~~\n{}\n  ~~~\n", True), ("-\n  \n  ~~~\n{}\n  ~~~\n", False),
            ("-   \n  ~~~\n{}\n  ~~~\n", False), ("- -\n\n  ~~~\n{}\n  ~~~\n", False),
            ("-     \n\n    ~~~\n  {}\n", False), ("-\n  Text\n\n  ~~~\n{}\n  ~~~\n", False),
        ):
            with self.subTest(listed=listed):
                message = f"{listed.format(_LINE)}\nWhich option?"
                frame = developer_reply.frame(message)
                self.assertEqual(not frame.attachment.lines, kept)


class LoneCarriageReturnTest(unittest.TestCase):
    def test_snapshot_after_a_lone_carriage_return(self) -> None:
        split_payload = _LINE.replace('": ', '":\r')
        for snapshot in (_LINE, split_payload, f"{_LINE}\r{_LINE}"):
            with self.subTest(snapshot=snapshot):
                frame = developer_reply.frame(f"Which flag?\r{snapshot}\nNext.")
                self.assertEqual(frame.public_text, "Which flag?\rNext.")
                self.assertEqual([line.group() for line in frame.attachment.lines], [snapshot])

    def test_a_withheld_line_changes_no_fence(self) -> None:
        for without, reply in _AROUND_FENCES:
            with self.subTest(reply=reply):
                plain = developer_reply.read_return(without, None)[0]
                framed = developer_reply.read_return(reply, None)[0]
                self.assertEqual(framed.text, plain.text)
                self.assertEqual((framed.outcome, plain.outcome), (_READY, _READY))

    def test_score_removal_joins_no_empty_line(self) -> None:
        plain = developer_reply.read_return(_EXAMPLE_QUESTION, None)[0]
        for reply, withheld in _JOINED_QUESTIONS:
            with self.subTest(reply=reply):
                report, attachment = developer_reply.read_return(reply, None)
                self.assertEqual(report.text, plain.text)
                self.assertIs(report.outcome, outcomes._ReportRefusal.NO_MARKER)
                self.assertEqual([line.group() for line in attachment.lines], [withheld])


class OriginalSpellingTest(unittest.TestCase):
    """A backend's original spelling is framed, and the public report spelled as its `last_message`."""

    def test_public_report_reads_as_last_message(self) -> None:
        split_payload = _LINE.replace('": ', '":\r')
        original = f"Which flag?\r\n{split_payload}\r\nREPORT: READY\r\nAdds\rthe flag.\r\nREPORT: END"
        universal = original.replace("\r\n", "\n").replace("\r", "\n")
        report, attachment = developer_reply.read_return(universal, original)
        self.assertEqual(report.text, "Which flag?\nREPORT: READY\nAdds\nthe flag.\nREPORT: END")
        self.assertEqual(report.outcome, outcomes._ReadyReport("Adds\nthe flag."))
        self.assertEqual([line.group() for line in attachment.lines], [split_payload])

    def test_score_lines_alone_keep_the_plain_reading(self) -> None:
        for plain, outcome in _PLAINLY_READ:
            for reply in (plain, f"{_SCORE_LINE}{plain}"):
                with self.subTest(reply=reply):
                    self.assertEqual(developer_reply.read_return(reply, None)[0].outcome, outcome)
        trailing = developer_reply.read_return(f"{_REPORT}\n{_SCORE_LINE}", None)[0]
        self.assertIs(trailing.outcome, outcomes._ReportRefusal.MALFORMED)

    def test_score_lines_alone_read_the_outcome_once(self) -> None:
        reply = f"{_SCORE_LINE}{_REPORT}"
        scanned = partial(patch.object, messages, "_drift_ack_reason", wraps=messages._drift_ack_reason)
        for original in (None, reply.replace("\n", "\r\n")):
            with self.subTest(original=original), scanned() as scan:
                report = developer_reply.read_return(reply, original)[0]
                self.assertEqual((report.outcome, scan.call_count), (_READY, 1))

    def test_each_line_read_once(self) -> None:
        after = review_findings_fences._Reading.after
        for reply in (f"{_SCORE_LINE}{_REPORT}", f"{_FIXES}{_SCORE_LINE}{_REPORT}"):
            with (
                self.subTest(reply=reply),
                patch.object(review_findings_fences._Reading, "after", autospec=True, side_effect=after) as read,
            ):
                developer_reply.read_return(reply, None)
                lines = [call.args[2] for call in read.call_args_list]
                self.assertEqual(lines, reply.splitlines())

    def test_a_fenced_example_reads_no_line_thrice(self) -> None:
        after = review_findings_fences._Reading.after
        with patch.object(review_findings_fences._Reading, "after", autospec=True, side_effect=after) as read:
            report, attachment = developer_reply.read_return(_FENCED_REPORT, None)
            numbers = [call.args[1] for call in read.call_args_list]
        self.assertEqual(report.outcome, outcomes._ReadyReport(_FENCED_BODY))
        self.assertEqual(len(attachment.lines), 2)
        self.assertLessEqual(max(map(numbers.count, numbers)), 2)

    def test_score_lines_placed_by_the_markers_read(self) -> None:
        for reply, read, refused in _PLACED_BY_MARKERS:
            with self.subTest(reply=reply):
                report, attachment = developer_reply.read_return(reply, None)
                self.assertEqual((report.text, report.outcome, report.trailing_snapshot), read)
                self.assertIs(_unplaced(attachment), refused)

    def test_another_text_is_not_consulted(self) -> None:
        report, attachment = developer_reply.read_return("Which flag?", f"{_LINE}\rWhich flag?")
        self.assertEqual((report.text, attachment.lines), ("Which flag?", ()))
