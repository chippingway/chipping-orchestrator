# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Public reply text, original attachment offsets and report grammar at the workflow boundary."""
from __future__ import annotations

import unittest

from orchestrator.workflow.engine import developer_reply, report_outcome_models as outcomes
from tests.support import task_snapshots

_LINE = task_snapshots.snapshot_line()
_EXAMPLE = f"```text\r\n{_LINE}\r\n```"
# A quoted paragraph nested deeper than an exhaustive search over its quote markers could read in time.
_QUOTE_DEPTH = 34
_DEEP_QUOTE = "> " * _QUOTE_DEPTH
# A backslash escapes the pipe, so this table header holds one cell.
_ESCAPED_PIPE = r"| a \| b |"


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

    def test_another_text_is_not_consulted(self) -> None:
        report, attachment = developer_reply.read_return("Which flag?", f"{_LINE}\rWhich flag?")
        self.assertEqual((report.text, attachment.lines), ("Which flag?", ()))
