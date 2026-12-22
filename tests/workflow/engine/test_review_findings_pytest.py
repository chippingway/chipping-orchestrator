# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""pytest's output read for the sections it printed, each with its title and the exception it shows.

A section's exception is the first line set out least in its last run of
marked lines, else where Python's own traceback ends -- an exception group's
at its rail's margin -- and with `--tb=line` each failure's crash line is a
section titled by nothing. A title says what failed, and a test's name is the
title pytest gives its section.
"""
from __future__ import annotations

import unittest

from orchestrator.workflow.engine.review_findings_pytest import PytestOutput, Section
from tests.workflow.engine.review_findings_pytest_test_support import (
    ERRORS_HEADING,
    FAILURES_HEADING,
    GROUPS_LINE,
    MODULE,
    QUIET_PROGRESS,
)

_TEST_FAILURE = "test_failure"

# Sections as pytest prints them: a fixture's assertion over its explanation
# and diff hint, a line marked blank among them; a syntax error below its
# source set out further; an exception raised handling another, its lines
# ended CRLF too, a frame separator's carriage return no title, nor a line of
# spaced dashes' a rule; a local named `E` `--showlocals` printed; a long
# title padded by one underscore each side over a frame separator; Python's
# own tracebacks `--tb=native` prints, one chained, one whose exception's
# message runs on in a marked line's shape; an exception group of failed
# finalizers, and one an exception pytest marks was raised from; `--tb=line`
# crash lines -- one in a helper, one below an explanation holding a colon a
# blank follows and a diff holding a line of their shape set out further,
# ones naming a path holding blanks or a colon -- beside a fixture's section,
# one quoted set in with no marked line above it, and exception groups'
# below what was captured, one holding one exception and one two, above a
# later failure's; a conftest and a plugin
# pytest could not load, alone and below the statistics closing a run printed
# with no summary; and a doctest's section marking no line.
_DIFF_HINT = (
    "___________________________ ERROR at setup of test_x ___________________________\n"
    "E       assert [1, 2] == [3, 4]\nE         \nE         At index 0 diff: 1 != 3\n"
    "E         Use -v to get more diff"
)
_SYNTAX = (
    "_______________________ ERROR collecting tests/test_syntax.py _______________________\n"
    'E     File "/tmp/run/tests/test_syntax.py", line 1\nE       def broken(:\nE                  ^\n'
    "E   SyntaxError: '(' was never closed"
)
_CHAINED = (
    "__________________________________ test_chain __________________________________\n"
    "E           KeyError: 'x'\nDuring handling of the above exception, another exception occurred:\n"
    "_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ \n"
    "E           ValueError: chained failure"
)
_CHAINED_SECTION = ("test_chain", "ValueError: chained failure")
_DASHES_CRLF = "___ test_dashes ___\r\nE   ValueError: first\r\n- - - - -\r\nE   TypeError: last\r"
_SHOWN_LOCALS = (
    "_________________________________ test_failure _________________________________\n\n"
    '    def test_failure():\n        E = "local value"\n>       assert value == 1\n'
    f"E       assert 0 == 1\n\nE          = 'local value'\nvalue      = 0\n\n{MODULE}:4: AssertionError"
)
_LONG_TITLE = "test_value[a_very_long_parameter_value_with_separators_left] - Error: right]"
_LONG = (
    f"_ {_LONG_TITLE} _\n    def test_value(case):\n"
    "_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _\n"
    "E       assert 0 == 1"
)
_NATIVE = (
    "__________________________________ test_check __________________________________\n"
    f'Traceback (most recent call last):\n  File "/tmp/run/{MODULE}", line 9, in test_check\n'
    '    raise RuntimeError("the supplied diagnostic")\nRuntimeError: the supplied diagnostic\n'
    "__________________________________ test_chain __________________________________\n"
    "Traceback (most recent call last):\n    {}[\"x\"]\nKeyError: 'x'\n\n"
    "During handling of the above exception, another exception occurred:\n\n"
    "Traceback (most recent call last):\n    raise ValueError(\"chained failure\")\nValueError: chained failure"
)
_NATIVE_MARKED = (
    "_________________________________ test_native __________________________________\n"
    'Traceback (most recent call last):\n  File "test_native.py", line 2, in test_native\n'
    "RuntimeError: actual failure\nE   ValueError: text in the exception message"
)
_GROUP_RAISED = 'ExceptionGroup: errors while tearing down fixture "broken" of <Function test_group> (2 sub-exceptions)'
_GROUPED = (
    "_______________________ ERROR at teardown of test_group ________________________\n"
    "  + Exception Group Traceback (most recent call last):\n"
    f"  |     raise BaseExceptionGroup(msg, exceptions[::-1])\n  | {_GROUP_RAISED}\n"
    "  +-+---------------- 1 ----------------\n"
    "    | Traceback (most recent call last):\n    |     raise ValueError('first finalizer')\n"
    "    | ValueError: first finalizer\n"
    "    +---------------- 2 ----------------\n"
    "    | Traceback (most recent call last):\n    | TypeError: second finalizer\n"
    "    +------------------------------------"
)
_GROUP_CAUSED = (
    "__________________________________ test_mixed __________________________________\n"
    "  + Exception Group Traceback (most recent call last):\n  | ExceptionGroup: group cause (1 sub-exception)\n"
    "  +-+---------------- 1 ----------------\n    | ValueError: inner\n    +------------------------------------\n\n"
    "The above exception was the direct cause of the following exception:\n\n"
    '    def test_mixed():\n>       raise RuntimeError("final") from group\nE       RuntimeError: final'
)
_LINE_TRACEBACKS = (
    f"{ERRORS_HEADING}_________________________ ERROR at setup of test_setup _________________________\n"
    f"E   RuntimeError: fixture exploded\n{FAILURES_HEADING}"
    f"E   RuntimeError: the supplied diagnostic\n/tmp/run/{MODULE}:9: RuntimeError: the supplied diagnostic\n"
    "E   KeyError: 'deep in a helper'\n/tmp/run/tests/helper_mod.py:2: KeyError: 'deep in a helper'\n"
    "E   assert [1, 2] == [3, 4]\n      \n      At index 0 diff: 1 != 3\n      Full diff: a:12: b\n"
    "      -     'pkg/foo.py:123: expected',\n"
    f"/tmp/run/{MODULE}:18: assert [1, 2] == [3, 4]\n"
    "E   RuntimeError: failure 0\n/tmp/run/test spaced_module.py:2: RuntimeError: failure 0\n"
    "E   KeyError: 'colon'\n/tmp/run/test:probe.py:2: KeyError: 'colon'"
)
_SINGLE_GROUP = "ValueError('inner') [single exception in ExceptionGroup]"
_LATER = "RuntimeError: later failure"
_CONFTEST = "ImportError while loading conftest '/tmp/run/conftest.py'."
_CONFTEST_UNLOADED = (
    f"{_CONFTEST}\n/tmp/run/conftest.py:1: in <module>\n    import missing_dependency\n"
    "E   ModuleNotFoundError: No module named 'missing_dependency'"
)
_PLUGIN = 'ImportError: Error importing plugin "missing_plugin": No module named \'missing_plugin\''
_PLUGIN_UNIMPORTED = (
    "Traceback (most recent call last):\n"
    '  File "/venv/lib/python3.12/site-packages/_pytest/config/__init__.py", line 913, in import_plugin\n'
    f"    mod = importlib.import_module(importspec)\n{_PLUGIN}"
)
_UNSUMMARISED_FIRST = (
    f"{QUIET_PROGRESS}{FAILURES_HEADING}"
    "__________________________________ test_first __________________________________\n"
    "E   ValueError: first failure\n1 failed in 0.01s\n"
)
_FIRST_LEFT = ("test_first", "ValueError: first failure")
_MISSING = "ModuleNotFoundError: No module named 'missing_dependency'"
_DOCTEST = (
    f"{FAILURES_HEADING}____________________________ [doctest] sample.txt _____________________________\n"
    "001 >>> 1\nExpected:\n    2\nGot:\n    1\n\n/tmp/run/sample.txt:1: DocTestFailure"
)
_SECTIONS = (
    (_DIFF_HINT, [("ERROR at setup of test_x", "assert [1, 2] == [3, 4]")]),
    (_SYNTAX, [("ERROR collecting tests/test_syntax.py", "SyntaxError: '(' was never closed")]),
    (_CHAINED, [_CHAINED_SECTION]),
    (_CHAINED.replace("\n", "\r\n"), [_CHAINED_SECTION]),
    (_DASHES_CRLF, [("test_dashes", "TypeError: last")]),
    (_SHOWN_LOCALS, [(_TEST_FAILURE, "assert 0 == 1")]),
    (_LONG, [(_LONG_TITLE, "assert 0 == 1")]),
    (_NATIVE, [("test_check", "RuntimeError: the supplied diagnostic"), ("test_chain", "ValueError: chained failure")]),
    (_NATIVE_MARKED, [("test_native", "RuntimeError: actual failure")]),
    (_GROUPED, [("ERROR at teardown of test_group", _GROUP_RAISED)]),
    (_GROUP_CAUSED, [("test_mixed", "RuntimeError: final")]),
    (_LINE_TRACEBACKS, [
        ("ERROR at setup of test_setup", "RuntimeError: fixture exploded"),
        ("", "RuntimeError: the supplied diagnostic"),
        ("", "KeyError: 'deep in a helper'"),
        ("", "assert [1, 2] == [3, 4]"),
        ("", "RuntimeError: failure 0"),
        ("", "KeyError: 'colon'"),
    ]),
    (f"   {FAILURES_HEADING}   /tmp/run/test_quoted.py:3: assert 0", [("", "assert 0")]),
    (_CONFTEST_UNLOADED, [(_CONFTEST, _MISSING)]),
    (_PLUGIN_UNIMPORTED, [(_PLUGIN, _PLUGIN)]),
    (GROUPS_LINE, [("", _SINGLE_GROUP), ("", "ExceptionGroup: grouped failure (2 sub-exceptions)"), ("", _LATER)]),
    (f"{_UNSUMMARISED_FIRST}{_CONFTEST_UNLOADED}", [(_CONFTEST, _MISSING), _FIRST_LEFT]),
    (f"{_UNSUMMARISED_FIRST}{_PLUGIN_UNIMPORTED}", [(_PLUGIN, _PLUGIN), _FIRST_LEFT]),
    (_DOCTEST, [("[doctest] sample.txt", "")]),
)


class PytestSectionsTest(unittest.TestCase):
    """Each section pytest printed reads with its title and the exception it shows."""

    def test_sections_show_their_exception(self) -> None:
        for output, sections in _SECTIONS:
            with self.subTest(output=output):
                read = PytestOutput(output.split("\n"))
                self.assertEqual([(section.title, section.raised) for section in read.sections], sections)

    def test_titles_say_what_failed(self) -> None:
        # A title says what failed and in which phase -- a test's own failure
        # in none, one `--tb=line` printed naming nothing.
        titled = (
            ("ERROR collecting tests/test_[b].py", ("collection", "tests/test_[b].py")),
            ("ERROR at setup of test_x[a b]", ("setup", "test_x[a b]")),
            ("ERROR at teardown of TestK.test_m", ("teardown", "TestK.test_m")),
            (_CONFTEST, ("conftest", "/tmp/run/conftest.py")),
            (_PLUGIN, ("plugin", "missing_plugin")),
            ("TestK.test_m[a::b]", ("", "TestK.test_m[a::b]")),
            ("", ("", "")),
        )
        for title, failed in titled:
            with self.subTest(title=title):
                self.assertEqual(Section(title, "", 0).failed, failed)

    def test_names_are_titles(self) -> None:
        # A test's name is its node ID past the path, classes dotted,
        # parameters as written; a path alone names no test.
        named = (
            ("tests/test_a.py::TestK::Inner::test_m[a::b.c]", "TestK.Inner.test_m[a::b.c]"),
            ("test - named.py::test_value[left - right]", "test_value[left - right]"),
            ("sample.txt::sample.txt", "sample.txt"),
            ("tests/test_b.py", ""),
        )
        for node, name in named:
            with self.subTest(node=node):
                self.assertEqual(PytestOutput.name(node), name)


if __name__ == "__main__":
    unittest.main()
