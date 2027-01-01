# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Which CI job runs the tests in which directory.

The `repository` job runs `tests/repository/` once, on one interpreter, and
every leg of the `ci` matrix runs the rest. The two are separate runs of the
parallel command (`python -m tests.support.parallel`), so a directory one
leaves out runs only where the other names it: a directory both leave out runs
nowhere, while every job stays green. The directories are read off disk and off
the commands themselves, each `--ignore` included, so a directory added under
`tests/` has a job the day it lands.

The `dashboard` job runs no directory the matrix leaves out. It runs again,
with the optional `dashboard` group installed, the paths whose tests skip
without it, and its step fails on every skip the run names but a missing
browser's: a group that did not install, or a test that skips although it did,
would otherwise leave the job green over tests nothing ran.

Nothing in the tree runs the workflow -- GitHub does -- so a test command
written in a form this reader cannot follow is refused rather than guessed at.
A plain `pytest`, which would run the same tests in one process, is one of
those forms.
"""
from __future__ import annotations

import re
import shlex
import subprocess
import textwrap
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.repository.layout_test_support import TESTS_ROOT, module_directories
from tests.repository.workflow_jobs_test_support import jobs, run_commands, step_lines, workflow_text

_REPO_ROOT = TESTS_ROOT.parent
_REPOSITORY_TESTS = TESTS_ROOT / "repository"
_GIT_TESTS = TESTS_ROOT / "git"
_WORKFLOW = "ci.yml"
_REPOSITORY_JOB = "repository"
_MATRIX_JOB = "ci"
_DASHBOARD_JOB = "dashboard"

# The repository job's pytest step, line for line, so nothing beside the
# command can narrow it or forgive its failure.
_REPOSITORY_STEP_NAME = "Repository tests (pytest)"
_REPOSITORY_STEP = (
    f"name: {_REPOSITORY_STEP_NAME}",
    "        run: poetry run python -m tests.support.parallel tests/repository",
)
# The dashboard job's pytest step up to its script, `shell: bash` included: that
# is what has GitHub run the script with `pipefail`.
_DASHBOARD_STEP_NAME = "Dashboard tests (pytest)"
_DASHBOARD_STEP = (
    f"name: {_DASHBOARD_STEP_NAME}",
    "        shell: bash",
    "        run: |",
)
_DASHBOARD_RUN = (
    "poetry run python -m tests.support.parallel"
    " tests/observability/dashboard tests/apps/test_analytics_dashboard_render.py"
)
# How GitHub runs a `shell: bash` script, and the lines a run names its skips in.
_BASH = ("bash", "--noprofile", "--norc", "-e", "-o", "pipefail")
_NO_BROWSER = "SKIPPED [2] unittest.py:521: DASHBOARD_TEST_BROWSER names no headless Chrome or Chromium"
_NO_PLOTLY = "SKIPPED [59] tests/observability/dashboard/charts/test_usage.py:55: plotly not installed"
_NO_PANDAS = "SKIPPED [1] tests/apps/test_analytics_dashboard_render.py:184: pandas not installed"
_PASSED = "===== 572 passed, 2 skipped in 9.55s ====="
_REPEAT = re.compile(r"^ +strategy:", re.MULTILINE)
# A key that would skip a job or one of its steps, or let it pass over a
# failing one.
_SKIP = re.compile(r"^ +(?:- )?(?:if|continue-on-error):", re.MULTILINE)

# A command naming either way of running tests.
_TESTING = re.compile(r"\bpytest\b|\btests\.support\.parallel\b")
# A test run as a job spells one, and the arguments it passes.
_TEST_RUN = re.compile(r"(?:poetry run )?python -m tests\.support\.parallel (.+)")
_IGNORE = "--ignore="
# The option that changes what a run reports and not which tests it runs.
_REPORTING = "--cov="

_ALL = "poetry run python -m tests.support.parallel tests"
# Forms whose tests this reader cannot tell: a run in one pytest process, one
# narrowed by an expression, by a test, by a pattern, or to one file, an option
# holding its value in the next word, a run given no path, and one behind
# another word of its command.
_UNREAD = (
    "poetry run python -m pytest tests",
    f"{_ALL} -k layout",
    f"{_ALL} --deselect=tests/git/test_imports.py::GitImportTest",
    f"{_ALL} --ignore-glob=tests/g*",
    f"{_ALL} --ignore=tests/repository/test_ci_workflow.py",
    f"{_ALL} --ignore tests/git",
    f"{_ALL}/repository/test_ci_workflow.py",
    "poetry run python -m tests.support.parallel",
    f"echo {_ALL}",
)


def _directories(arguments: list[str]) -> set[Path]:
    """Each directory with a module in or under it that a run given `arguments` collects from."""
    named: list[Path] = []
    ignored: list[Path] = []
    for argument in arguments:
        if argument.startswith(_REPORTING):
            continue
        path = _REPO_ROOT / argument.removeprefix(_IGNORE)
        if not path.is_dir():
            raise ValueError(f"A test run takes an argument this reader does not read: {argument}")
        (ignored if argument.startswith(_IGNORE) else named).append(path)
    return {
        directory for directory in module_directories(TESTS_ROOT)
        if any(map(directory.is_relative_to, named))
        and not any(map(directory.is_relative_to, ignored))
    }


def _run_directories(job: str) -> set[Path]:
    """Each directory the test runs of `job` collect from, none where it runs no test."""
    collected: set[Path] = set()
    for command in run_commands(job):
        if not _TESTING.search(command):
            continue
        run = _TEST_RUN.fullmatch(command)
        if run is None:
            raise ValueError(f"A command runs tests in a form this reader does not read: {command}")
        collected |= _directories(run[1].split())
    return collected


def _job(steps: str) -> str:
    """The block of a job taking `steps`, read as the workflow's own jobs are."""
    return jobs(f"jobs:\n  {_MATRIX_JOB}:\n    steps:\n{steps}")[_MATRIX_JOB]


class CiTestJobsTest(unittest.TestCase):
    def test_every_test_directory_runs_in_one_job(self) -> None:
        own = set(module_directories(_REPOSITORY_TESTS))
        testing = {
            job: directories
            for job, block in jobs(workflow_text(_WORKFLOW)).items()
            if job != _DASHBOARD_JOB and (directories := _run_directories(block))
        }
        self.assertEqual(testing, {
            _REPOSITORY_JOB: own,
            _MATRIX_JOB: set(module_directories(TESTS_ROOT)) - own,
        })

    def test_no_testing_job_is_skipped(self) -> None:
        ci_jobs = jobs(workflow_text(_WORKFLOW))
        for job in (_REPOSITORY_JOB, _MATRIX_JOB, _DASHBOARD_JOB):
            with self.subTest(job=job):
                self.assertNotRegex(ci_jobs[job], _SKIP)

    def test_the_repository_tests_run_once(self) -> None:
        job = jobs(workflow_text(_WORKFLOW))[_REPOSITORY_JOB]
        # The job's last step, so the blank line before the next job is its last line.
        step = tuple(filter(None, step_lines(job, _REPOSITORY_STEP_NAME)))
        self.assertEqual(step, _REPOSITORY_STEP)
        self.assertNotRegex(job, _REPEAT)


class DashboardJobTest(unittest.TestCase):
    """The job that runs the tests needing the optional group, and what its step lets skip."""

    def setUp(self) -> None:
        self.job = jobs(workflow_text(_WORKFLOW))[_DASHBOARD_JOB]

    def test_it_runs_the_paths_needing_the_group_once(self) -> None:
        tested = [command for command in run_commands(self.job) if _TESTING.search(command)]
        self.assertEqual(tested, [_DASHBOARD_RUN])
        self.assertNotRegex(self.job, _REPEAT)

    def test_only_a_missing_browser_may_skip(self) -> None:
        """The step's own script, over a stand-in for the run, ends as GitHub would end it."""
        cases = (
            ((_PASSED,), 0, True),
            ((_NO_BROWSER, _PASSED), 0, True),
            ((_NO_BROWSER, _NO_PLOTLY, _PASSED), 0, False),
            ((_NO_PANDAS, _PASSED), 0, False),
            ((_NO_BROWSER, _PASSED), 1, False),
        )
        for printed, status, passes in cases:
            with self.subTest(printed=printed, status=status):
                self.assertIs(self._step_passes(printed, status), passes)

    def _step_passes(self, printed: tuple[str, ...], status: int) -> bool:
        """Whether the step passes where the tests print `printed` and exit with `status`."""
        lines = step_lines(self.job, _DASHBOARD_STEP_NAME)
        opening = len(_DASHBOARD_STEP)
        self.assertEqual(tuple(lines[:opening]), _DASHBOARD_STEP)
        script = textwrap.dedent("\n".join(lines[opening:]))
        with TemporaryDirectory() as scratch:
            ended = subprocess.run(
                _BASH,
                input=f"RUNNER_TEMP={scratch}\npoetry() {{\nprintf '%s\\n' {shlex.join(printed)}\n"
                f"return {status}\n}}\n{script}",
                capture_output=True,
                text=True,
                check=False,
            )
        return ended.returncode == 0


class TestCommandReadingTest(unittest.TestCase):
    """What the reader above counts as a directory a job runs."""

    def test_an_ignored_directory_is_left_out(self) -> None:
        on_disk = set(module_directories(TESTS_ROOT))
        git = set(module_directories(_GIT_TESTS))
        cases = (
            (f"      - run: {_ALL} --cov=orchestrator\n", on_disk),
            (f"      - run: {_ALL} --ignore=tests/git\n", on_disk - git),
            (f"      - run: {_ALL}/git\n", git),
            (f"      - name: {_ALL}\n        run: 'true'  # {_ALL}\n", set()),
        )
        for steps, directories in cases:
            with self.subTest(steps=steps):
                self.assertEqual(_run_directories(_job(steps)), directories)

    def test_an_unread_run_is_refused(self) -> None:
        for command in _UNREAD:
            with self.subTest(command=command), self.assertRaises(ValueError):
                _run_directories(_job(f"      - run: {command}\n"))
