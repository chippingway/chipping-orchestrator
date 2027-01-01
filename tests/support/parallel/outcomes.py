# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What each pytest process of a parallel run reports, written down as it happens.

The module is the pytest plugin a process is started with (`--outcomes`), and
the reader the runner takes the file back with. Each outcome is a line of its
own, on disk before the next test starts, so a process killed mid-run still
leaves every failure it reached and the last test it started. Its log has
neither: pytest names what failed only once it has finished.

An outcome is counted in the category pytest's own closing line counts it in,
which pytest's `pytest_report_teststatus` hook decides.
"""
from __future__ import annotations

import json
from collections.abc import Generator, Iterator
from dataclasses import astuple, dataclass
from pathlib import Path

import pytest

COLLECTED = "collected"
STARTED = "started"
FAILED = "failed"
ERROR = "error"
SKIPPED = "skipped"
# Written once, when pytest's loop over the tests returns, which it does not where
# collecting failed or something stopped the run.
COMPLETED = "completed"

_ENCODING = "utf-8"
_OPTION = "--outcomes"
# What pytest opens a skip's reason with, and its short summary leaves out.
_SKIP_PREFIX = "Skipped: "


@dataclass(frozen=True)
class Outcome:
    """One thing a process reported: its category, the node id it is about, and what pytest says of it."""

    category: str
    test: str
    said: str = ""


def recording_options(path: Path) -> tuple[str, ...]:
    """The pytest options that write a process's outcomes to `path`."""
    return "-p", __name__, f"{_OPTION}={path}"


def read(path: Path) -> Iterator[Outcome]:
    """Each outcome a process wrote to `path`, none where it never got to writing.

    A process killed mid-write leaves a line with no end, which says nothing.
    """
    written = path.read_text(encoding=_ENCODING) if path.exists() else ""
    for line in written.splitlines(keepends=True):
        if line.endswith("\n"):
            yield Outcome(*json.loads(line))


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(_OPTION, metavar="PATH", help="write each outcome to PATH as it happens")


def pytest_configure(config: pytest.Config) -> None:
    path = config.getoption(_OPTION)
    if path:
        config.pluginmanager.register(_Recorder(config, Path(path)))


class _Recorder:
    """The hooks that write each outcome down."""

    def __init__(self, config: pytest.Config, path: Path) -> None:
        self._config = config
        self._written = path

    @pytest.hookimpl(wrapper=True)
    def pytest_runtestloop(self, session: pytest.Session) -> Generator[None, object, object]:
        for test in session.items:
            self._write(Outcome(COLLECTED, test.nodeid))
        looped = yield
        self._write(Outcome(COMPLETED, session.nodeid))
        return looped

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if not report.passed:
            self._write_report(report)

    def pytest_runtest_logstart(self, nodeid: str) -> None:
        self._write(Outcome(STARTED, nodeid))

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        self._write_report(report)

    def _write_report(self, report: pytest.CollectReport | pytest.TestReport) -> None:
        status = self._config.hook.pytest_report_teststatus(report=report, config=self._config)
        category = status[0]
        # One pytest leaves empty, such as a passed setup's, is counted nowhere.
        if category:
            self._write(Outcome(category, report.nodeid, _said(report.longrepr)))

    def _write(self, outcome: Outcome) -> None:
        with self._written.open("a", encoding=_ENCODING) as written:
            written.write(f"{json.dumps(astuple(outcome))}\n")


def _said(longrepr: object) -> str:
    """The line pytest's short summary gives a report: where a skip stands and why, or the error raised."""
    if isinstance(longrepr, tuple):
        path, line, reason = longrepr
        said = f"{path}:{line}: {reason.removeprefix(_SKIP_PREFIX)}"
    else:
        crash = getattr(longrepr, "reprcrash", None)
        said = longrepr if isinstance(longrepr, str) else getattr(crash, "message", "")
    return said.partition("\n")[0]
