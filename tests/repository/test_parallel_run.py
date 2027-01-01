# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What `python -m tests.support.parallel` runs, and when it says the suite passed.

The command stands in for one `pytest tests` as the evidence that the suite
passed, so what it runs is held to what that pytest collects, test by test, and
what it reports to how its processes end: any that fails, errors, or is killed
fails the run, and every failed test is named last. The cases that need a suite
failing on purpose run the command in a checkout of their own.
"""
from __future__ import annotations

import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.repository.layout_test_support import TESTS_ROOT
from tests.repository.parallel_run_test_support import COMMAND, ENCODING, ScratchSuite, ended

_ONE_PYTEST = ("-m", "pytest", "-p", "no:cacheprovider", "-q", "tests")
_OWN_ID = (
    "tests/repository/test_parallel_run.py::SelectionTest"
    "::test_it_runs_what_one_pytest_collects"
)
# What a shell adds to the number of the signal that ended a command.
_SIGNALLED = 128

_TWO_AT_ONCE = "--processes=2"
# How many files the command deals into four shares, run two at once.
_FOUR_SHARES = 16

_FIRST = "tests/test_a.py"
_SECOND = "tests/test_b.py"

_PASSING = "def test_passes():\n    pass\n"
_FAILING = "def test_fails():\n    raise ValueError('broken')\n"
_ERRORING = """
import pytest

@pytest.fixture
def broken():
    raise OSError('gone')

def test_errors(broken):
    pass
"""
_UNIMPORTABLE = "import no_such_module\n"
# A module skipped whole, which collects no test.
_SKIPPED = "import pytest\n\npytest.skip('not here', allow_module_level=True)\n"
# A test that runs the line given, which can end its process, after another has
# failed.
_ENDED = """
import os

def test_fails_first():
    raise ValueError('broken')

def test_ends_the_process():
    {0}

def test_never_runs():
    pass
"""
_FAILED_FIRST = "FAILED tests/test_b.py::test_fails_first - ValueError: broken"
_LAST_STARTED = "last test started: tests/test_b.py::test_ends_the_process, 1 collected tests never started"
_KILLED = _ENDED.format("os.kill(os.getpid(), {0:d})")
# A signal Python has no name for.
_REAL_TIME = signal.SIGRTMIN + 1
# A process that ends itself with a status pytest ends with where no test failed:
# as it imports a module, when it has reported nothing, in a test, and as it
# shuts down after its test has passed.
_LEAVING = (
    "os._exit(0)",
    "os._exit(5)",
    "def test_leaves():\n    os._exit(0)",
    "def test_leaves_last():\n    atexit.register(os._exit, 5)",
)
# What has pytest exit as if every test had passed.
_PASSING_STATUS = "def pytest_sessionfinish(session):\n    session.exitstatus = 0\n"
_HANGING = """
import time
from pathlib import Path

def test_hangs():
    Path('hanging').touch()
    time.sleep(600)
"""

# A test that says it started, then waits to be released, for longer than the
# case waits for it to start.
_WAITING = """
import time
from pathlib import Path

def test_waits():
    Path('arrived-{0}').touch()
    for _ in range(2400):
        if Path('released').exists():
            return
        time.sleep(0.05)
    raise TimeoutError('never released')
"""

# A module that leaves a line for each interpreter importing it, and a test
# asking the shared probe about it.
_COUNTED = "with open('launches', 'a') as launches:\n    print('launched', file=launches)\n"
_PROBING = """
from tests.support.import_probes import probe_import

def test_probes():
    assert 'counted' in probe_import('counted').modules
"""

# A module two test files each run a part of, and a part neither runs.
_MEASURED = """
def halved(number):
    if number % 2:
        return None
    return number // 2

def unused():
    return 0
"""
_MEASURING = """
from measured import halved

def test_halves():
    assert halved({0}) == {1}
"""
_MEASURED_ROW = "measured.py 6 1 83% 8"


def _collecting(command: tuple[str, ...]) -> subprocess.Popen[str]:
    """An interpreter started on this checkout's own suite, running none of it."""
    return subprocess.Popen(
        (sys.executable, *command, "--collect-only"),
        cwd=TESTS_ROOT.parent,
        stdout=subprocess.PIPE,
        text=True,
    )


def _node_ids(process: subprocess.Popen[str]) -> list[str]:
    """Each test ID a collection that passes prints, in an order of their own."""
    status, printed = ended(process)
    if status:
        raise AssertionError("\n".join(printed))
    return sorted(line for line in printed if line.startswith("tests/"))


def _rows(printed: list[str]) -> list[str]:
    """The rows a coverage report among the lines `printed` gives, its total the last."""
    return [
        " ".join(line.split()) for line in printed
        if line.startswith(("Name ", "measured.py ", "TOTAL "))
    ]


class SelectionTest(unittest.TestCase):
    """The run takes every test one pytest takes, each once."""

    def test_it_runs_what_one_pytest_collects(self) -> None:
        split, whole = map(_collecting, (COMMAND, _ONE_PYTEST))
        collected = _node_ids(whole)
        self.assertEqual(_node_ids(split), collected)
        self.assertIn(_OWN_ID, collected)


class _ScratchCase(unittest.TestCase):
    """A case with a checkout of its own to write a suite into."""

    def setUp(self) -> None:
        self.suite = ScratchSuite(Path(self.enterContext(tempfile.TemporaryDirectory())))

    def failed(self, *arguments: str) -> list[str]:
        """The lines a run that has to fail prints."""
        status, printed = self.suite.run(*arguments)
        self.assertEqual(status, 1)
        return printed


class EndingTest(_ScratchCase):
    """How the run ends, by how its processes ended."""

    def test_each_failure_is_named_last(self) -> None:
        self.suite.write({
            _FIRST: _PASSING,
            _SECOND: _FAILING,
            "tests/test_c.py": _ERRORING,
            "tests/test_d.py": _UNIMPORTABLE,
            "tests/test_e.py": _SKIPPED,
        })
        printed = self.failed("--processes=5")
        self.assertEqual(len(self.suite.logs()), 5)
        self.assertEqual(printed[-5:-1], [
            "SKIPPED [1] tests/test_e.py:3: not here",
            "FAILED tests/test_b.py::test_fails - ValueError: broken",
            "ERROR tests/test_c.py::test_errors - OSError: gone",
            "ERROR tests/test_d.py",
        ])
        self.assertIn(" 2 error, 1 failed, 1 passed, 1 skipped in ", printed[-1])
        # The log of a process that failed is printed with its traceback.
        self.assertIn("E       ValueError: broken", printed)

    def test_a_killed_process_fails_the_run(self) -> None:
        for number, name in ((signal.SIGKILL, "SIGKILL"), (_REAL_TIME, f"signal {_REAL_TIME}")):
            with self.subTest(signal=name):
                self.suite.write({_FIRST: _PASSING, _SECOND: _KILLED.format(number)})
                printed = self.failed(_TWO_AT_ONCE)
                self.assertEqual(printed[-3], _FAILED_FIRST)
                self.assertEqual(printed[-2], f"ERROR process 2 killed by {name}, {_LAST_STARTED}")

    def test_no_status_hides_a_failure(self) -> None:
        # The statuses of a run that passed and of one that collected nothing,
        # from a process leaving by itself and from one pytest brought to its end.
        self.suite.write({"tests/conftest.py": _PASSING_STATUS, _FIRST: _PASSING})
        for ending in ("os._exit(0)", "os._exit(5)", "pass"):
            with self.subTest(ending=ending):
                self.suite.write({_SECOND: _ENDED.format(ending)})
                printed = self.failed(_TWO_AT_ONCE)
                self.assertEqual(printed[-2], _FAILED_FIRST)

    def test_a_process_that_ends_itself_fails(self) -> None:
        for leaving in _LEAVING:
            with self.subTest(leaving=leaving):
                self.suite.write({_FIRST: _PASSING, _SECOND: f"import atexit, os\n\n{leaving}\n"})
                printed = self.failed(_TWO_AT_ONCE)
                self.assertRegex(printed[-2], "^ERROR process 2 exited with status [05], naming no failed test$")

    def test_a_share_with_no_test_fails_nothing(self) -> None:
        # As one pytest over both files passes, and over the skipped one alone
        # says it collected nothing.
        self.suite.write({_FIRST: _PASSING, _SECOND: _SKIPPED})
        self.assertEqual(self.suite.run(_TWO_AT_ONCE)[0], 0)
        self.assertEqual(self.suite.run(_SECOND)[0], 5)
        self.assertEqual(self.suite.run(f"--ignore={_FIRST}")[0], 5)

    def test_a_path_outside_the_tests_is_refused(self) -> None:
        for path in ("temporary", "tests/test_no_such_file.py"):
            with self.subTest(path=path):
                status, printed = self.suite.run(path)
                self.assertEqual(status, 2)
                self.assertIn(path, printed[-1])

    def test_a_stopped_run_leaves_nothing_behind(self) -> None:
        self.suite.write({_FIRST: _HANGING})
        process = self.suite.start(*COMMAND)
        while not (self.suite.root / "hanging").exists():
            self.assertIsNone(process.poll())
        process.send_signal(signal.SIGTERM)
        # Reading its output to the end waits for every process still writing it.
        self.assertEqual(ended(process)[0], _SIGNALLED + signal.SIGTERM)
        self.assertEqual(self.suite.shared(), [])


class TogetherTest(_ScratchCase):
    """What the processes of one run do side by side, and once between them."""

    def test_as_many_run_at_a_time_as_asked(self) -> None:
        # Each test holds its process until released, so two that have arrived
        # are two processes overlapping. One past the limit would have opened its
        # log by then: a process has its log before it loads any test.
        waiting = {f"tests/test_{number}.py": _WAITING.format(number) for number in range(_FOUR_SHARES)}
        self.suite.write(waiting)
        process = self.suite.start(*COMMAND, _TWO_AT_ONCE)
        release = (self.suite.root / "released").touch
        self.addCleanup(process.wait)
        self.addCleanup(release)
        self.assertEqual(self.suite.arrived(2), 2)
        self.assertEqual(len(self.suite.logs()), 2)
        release()
        self.assertEqual(ended(process)[0], 0)
        self.assertEqual(len(self.suite.logs()), 4)

    def test_a_module_is_probed_once_a_run(self) -> None:
        probing = {f"tests/test_{number}.py": _PROBING for number in range(4)}
        self.suite.write({"counted.py": _COUNTED, **probing})
        launches = self.suite.root / "launches"
        for run in (1, 2):
            with self.subTest(run=run):
                self.assertEqual(self.suite.run("--processes=4")[0], 0)
                self.assertEqual(launches.read_text(encoding=ENCODING).count("launched"), run)
                self.assertEqual(self.suite.shared(), [])

    def test_coverage_reads_as_one_process_measures(self) -> None:
        self.suite.write({
            "measured.py": _MEASURED,
            _FIRST: _MEASURING.format(4, 2),
            _SECOND: _MEASURING.format(3, None),
        })
        serial = ended(self.suite.start(
            "-m", "pytest", "tests", "--cov=measured", "--cov-report=term-missing",
        ))
        status, printed = self.suite.run(_TWO_AT_ONCE, "--cov=measured")
        self.assertEqual(status, 0)
        self.assertEqual(_rows(printed), _rows(serial[1]))
        self.assertIn(_MEASURED_ROW, _rows(printed))

    def test_a_coverage_error_hides_no_failure(self) -> None:
        # Nothing imports either source: a module then leaves no data, and every
        # file of a package is read for the report.
        (self.suite.root / "sample").mkdir()
        self.suite.write({
            "measured.py": _MEASURED,
            "sample/__init__.py": "",
            "sample/broken.py": "def broken(:\n",
            _FIRST: _FAILING,
        })
        for source, error in (("measured", "NoDataError: No data to report."), ("sample", "NotPython: ")):
            with self.subTest(source=source):
                printed = self.failed(f"--cov={source}")
                self.assertEqual(printed[-3], "FAILED tests/test_a.py::test_fails - ValueError: broken")
                self.assertIn(f"ERROR coverage report: {error}", printed[-2])

    def test_a_coverage_error_fails_a_passing_run(self) -> None:
        # A file coverage cannot decode, which it raises no error of its own over.
        (self.suite.root / "sample").mkdir()
        self.suite.write({
            "sample/__init__.py": "",
            "sample/encoded.py": "# coding: unknown\n",
            _FIRST: _PASSING,
        })
        printed = self.failed("--cov=sample")
        self.assertIn("ERROR coverage report: SyntaxError: ", printed[-2])
        self.assertIn(" 1 passed in ", printed[-1])
