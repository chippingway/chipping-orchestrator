# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One interpreter per probed target, reused by every guard that asks for it.

The tree-wide sweep asks whether each module under `orchestrator/` imports in
an interpreter nothing else has populated, and whether it asked for an optional
dependency there, and the package guards ask what some of those imports
planted, a few of them more than once. A question asked about a target already
recorded is read back rather than launching another interpreter, and none of
the guards observes that: drop the memo and every one of them still passes, at
one launch per repeated question. This is where it is observed instead,
together with the recorded fields the guards divide between them -- the return
code and traceback, the refused imports, the planted set -- and with the
side-by-side launch the tree-wide sweep fills the memo through.
"""
from __future__ import annotations

import subprocess
import unittest
from unittest.mock import patch
from uuid import uuid4

from tests.support import import_probes as _probes

# A module beneath the package under test, for the planted set to hold.
_OWNER = "orchestrator.probed_owner"

# A planted set spanning what the projection has to divide: the root package,
# a module beneath it, a third-party root, and a name that merely starts with
# the package's letters -- a sibling of `orchestrator` rather than a part of
# it, and what a prefix test written as a bare string match would swallow.
_PLANTED = ("json", "orchestrator", _OWNER, "orchestratorish", "sys")

_UNDER_TEST = frozenset(("orchestrator", _OWNER))

_PLANTED_LINE = " ".join(_PLANTED)

# What the probe script reports on the launched stdout: the refused imports on
# a line of their own, empty where there was none, then the planted set.
_STDOUT = f"\n{_PLANTED_LINE}\n"

_REFUSED = ("plotly.express", "streamlit")

_REFUSED_LINE = " ".join(_REFUSED)

_TRACEBACK = "Traceback (most recent call last):\nModuleNotFoundError: nope\n"


class _Launcher:
    """Answer every launch with one canned result, and record the scripts."""

    def __init__(
        self, returncode: int = 0, stdout: str = "", stderr: str = "",
    ) -> None:
        self._returncode = returncode
        self._stdout = stdout
        self._stderr = stderr
        self.scripts: list[str] = []

    def __call__(self, args, **kwargs) -> subprocess.CompletedProcess[str]:
        self.scripts.append(args[-1])
        return subprocess.CompletedProcess(
            args=args,
            returncode=self._returncode,
            stdout=self._stdout,
            stderr=self._stderr,
        )


def _launching(launcher: _Launcher):
    """Answer the producer's own `subprocess.run` with `launcher`."""
    return patch.object(_probes.subprocess, "run", launcher)


def _imports(script: str) -> list[str]:
    """The import statements one probe script is built out of."""
    return [
        line.strip() for line in script.splitlines()
        if line.strip().startswith(("import ", "from "))
    ]


class _ProbeCase(unittest.TestCase):
    """Give each run of a case targets nothing else asks for.

    The memo is the process-wide one, so a canned recording outlives the run
    that took it. No module answers on a case's own id, and the suffix tells
    one run of the case from the next, so none is read back as some real
    owner's, as another case's, or as an earlier run's -- while clearing the
    memo instead would cost every guard collected after this module the
    interpreters the sweep already spent.
    """

    def setUp(self) -> None:
        self.target = f"{self.id()}_{uuid4().hex}"
        self.targets = (self.target, f"{self.target}_sibling")


class ProbeReuseTest(_ProbeCase):
    """A target is launched once, and every other target on its own."""

    def test_an_identical_target_is_launched_once(self) -> None:
        launcher = _Launcher(stdout=_STDOUT)
        with _launching(launcher):
            first = _probes.probe_import(self.target)
            second = _probes.probe_import(self.target)
        self.assertEqual(len(launcher.scripts), 1)
        self.assertIs(first, second)

    def test_each_target_is_launched_on_its_own(self) -> None:
        # One target per script as well as per launch: a batch would answer
        # for a module in an interpreter the targets ahead of it had already
        # populated, which is the state the recording exists to rule out. Its
        # own imports are the two every interpreter starts with, since any
        # other would be there for a target that forgot to import it.
        launcher = _Launcher()
        with _launching(launcher):
            for target in self.targets:
                _probes.probe_import(target)
        self.assertEqual(len(launcher.scripts), len(self.targets))
        for target, script in zip(self.targets, launcher.scripts, strict=True):
            with self.subTest(target=target):
                self.assertEqual(
                    _imports(script),
                    ["import os", "import sys", f"import {target}"],
                )


class ProbeRecordingTest(_ProbeCase):
    """The recording carries what the interpreter reported, failure included."""

    def test_a_successful_run_is_recorded_whole(self) -> None:
        launcher = _Launcher(stdout=_STDOUT)
        with _launching(launcher):
            probe = _probes.probe_import(self.target)
        self.assertEqual(
            probe,
            _probes.ImportProbe(
                returncode=0, stderr="", refused=(), modules=frozenset(_PLANTED),
            ),
        )
        self.assertEqual(probe.orchestrator_modules, _UNDER_TEST)

    def test_a_swallowed_refusal_is_recorded(self) -> None:
        # An import that swallowed the refusal succeeded, so the attempt is
        # recorded beside the planted set rather than among its names.
        launcher = _Launcher(stdout=f"{_REFUSED_LINE}{_STDOUT}")
        with _launching(launcher):
            probe = _probes.probe_import(self.target)
        self.assertEqual(
            probe,
            _probes.ImportProbe(
                returncode=0, stderr="", refused=_REFUSED, modules=frozenset(_PLANTED),
            ),
        )

    def test_a_failed_import_is_recorded_not_raised(self) -> None:
        # The return code and the traceback belong to the guard that asks
        # whether the module imports standalone: raising here would report the
        # failure against whichever guard happened to name the target first.
        # A refusal that failed the import is still reported, and nothing is
        # reported as planted.
        launcher = _Launcher(
            returncode=1, stdout=f"{_REFUSED_LINE}\n", stderr=_TRACEBACK,
        )
        with _launching(launcher):
            probe = _probes.probe_import(self.target)
        self.assertEqual(
            probe,
            _probes.ImportProbe(
                returncode=1, stderr=_TRACEBACK, refused=_REFUSED, modules=frozenset(),
            ),
        )


class SideBySideTest(_ProbeCase):
    """A sweep answers every target once, under its own name, through the memo."""

    def test_each_target_is_answered_once_recorded(self) -> None:
        # The answers are keyed in the order the targets were named, and each
        # is the memo's own recording: a guard asking after the same target
        # afterwards reads it back rather than launching a second interpreter.
        launcher = _Launcher(stdout=_STDOUT)
        with _launching(launcher):
            probes = _probes.side_by_side(_probes.probe_import, self.targets)
            recorded = _probes.probe_import(self.target)
        self.assertEqual(tuple(probes), self.targets)
        self.assertEqual(len(launcher.scripts), len(self.targets))
        self.assertIs(probes[self.target], recorded)
