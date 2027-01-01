# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The interpreter a workflow job running on one Python names.

The matrix in `ci.yml` proves the range of interpreters, its floor included,
so a job that runs on one interpreter takes the newest the matrix tests: its
last entry. The matrix is read from the workflow, so moving its last entry
fails every job still naming the one before. Only a job's `strategy:` section
can name several interpreters for it: a version named anywhere else in the job
has to be the newest, whatever else the job names.

Nothing in the tree runs these files -- GitHub does -- so a job added or left
on another interpreter would otherwise stay there unnoticed.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

from tests.repository.workflow_jobs_test_support import jobs, workflow_text

_WORKFLOW_DIR = Path(__file__).resolve().parents[2] / ".github" / "workflows"
# Both spellings GitHub accepts for a workflow file.
_WORKFLOW_SUFFIXES = (".yml", ".yaml")
_MATRIX_WORKFLOW = "ci.yml"
_MATRIX_JOB = "ci"

_SETUP = "actions/setup-python@"
# What a `python-version` key holds, its own comment left out. The key opens its
# line or sits inside an inline mapping; the same words in a quoted string, such
# as a step's name, are no key.
_VERSION_KEY = re.compile(
    r"^ *(?:- +)*(?:(?:[\w-]+:[ \t]*)?[{\[][^#\n]*?)?"
    + r"[\"']?\bpython-version[\"']?:[ \t]*(.*?)(?:[ \t]+#.*)?$",
    re.MULTILINE,
)
# A job's `strategy:` section, up to the job's next key.
_STRATEGY = re.compile(r"^ {4}strategy:.*(?:\n(?: {5,}.*| *$))*", re.MULTILINE)
# A list of versions on its key's line, and the one form a version is read in.
_VERSION_LIST = re.compile(r"\[([^\[\]{}]*)\]")
_VERSION = re.compile(r"[\w.-]+")
# The input of a job the matrix runs, which names no version of its own.
_MATRIX_INPUT = "${{ matrix.python-version }}"

_NEWEST = "3.14"
_SETUP_STEP = "      - uses: actions/setup-python@v1\n"
_INPUT = "        with:\n          python-version: "
_NAMING_STEP = f"{_SETUP_STEP}{_INPUT}"
_INLINE_STEP = f'{_SETUP_STEP}        with: {{python-version: "3.12", check-latest: true}}\n'
_WITH = f"    steps:\n{_NAMING_STEP}"
_TITLED_STEP = '      - name: "Set python-version: {0}"\n        uses: actions/setup-python@v1\n'
_SCRIPT = "      - run: |\n          cat > config.yml <<EOF\n          python-version: 3.14\n          EOF\n"
_MATRIX = "    strategy:\n      matrix:\n        python-version: "
_INCLUDED = "    strategy:\n      matrix:\n        include:\n          - python-version: 3.12\n"
_INCLUDED_NEWEST = "          - python-version: 3.14\n"
_JOBS = (
    ("the newest", f'{_WITH}"3.14"\n', True),
    ("the newest, commented", f"{_WITH}'3.14'  # the newest\n", True),
    ("a matrix of several", f'{_MATRIX}["3.12", "3.14"]\n{_WITH}{_MATRIX_INPUT}\n', True),
    ("a matrix of several included", f"{_INCLUDED}{_INCLUDED_NEWEST}{_WITH}{_MATRIX_INPUT}\n", True),
    ("the newest, its step naming the floor", f'    steps:\n{_TITLED_STEP.format("3.12")}{_INPUT}"3.14"\n', True),
    ("no interpreter", "    steps:\n      - run: make\n", True),
    ("the floor", f'{_WITH}"3.12"\n', False),
    ("the floor, unquoted", f"{_WITH}3.12\n", False),
    ("the floor, twice", f'{_WITH}"3.12"\n{_NAMING_STEP}"3.12"\n', False),
    ("the floor beside a comment", f'{_WITH}"3.12"  # python-version: "3.14"\n', False),
    ("the floor beside an inline option", f"    steps:\n{_INLINE_STEP}", False),
    ("the floor, in two layouts", f'{_WITH}"3.12"\n{_INLINE_STEP}', False),
    ("the floor, its step naming the newest", f'    steps:\n{_TITLED_STEP.format("3.14")}{_INPUT}"3.12"\n', False),
    ("the floor, a script naming the newest", f'{_WITH}"3.12"\n{_SCRIPT}', False),
    ("the floor beside a matrix", f'{_MATRIX}["3.12", "3.14"]\n{_WITH}"3.12"\n', False),
    ("a matrix of one included", f"{_INCLUDED}{_WITH}{_MATRIX_INPUT}\n", False),
    ("a matrix of one", f'{_MATRIX}["3.12"]\n{_WITH}{_MATRIX_INPUT}\n', False),
    ("a matrix of one and a comma", f'{_MATRIX}["3.12", ]\n{_WITH}{_MATRIX_INPUT}\n', False),
    ("a version read from elsewhere", f"{_WITH}${{{{ env.PYTHON }}}}\n", False),
    ("a setup naming no version", f"    steps:\n{_SETUP_STEP}", False),
)


def _named_versions(text: str) -> tuple[str, ...]:
    """Each version the `python-version` keys in `text` name, once, a list's in its order.

    The matrix's own input names none. Only a list of its own on the key's line
    is split at its commas. A value in any other form -- another expression, a
    list spread over lines, a key inside an inline mapping -- stands as
    written, which is no version.
    """
    named: list[str] = []
    for written in _VERSION_KEY.findall(text):
        listed = _VERSION_LIST.fullmatch(written)
        named.extend(listed[1].split(",") if listed else [written])
    versions = (version.strip("\"' \t") for version in named)
    return tuple(dict.fromkeys(version for version in versions if version != _MATRIX_INPUT))


def _follows_the_rule(job: str, newest: str) -> bool:
    """Whether every interpreter `job` names outside a matrix of several is `newest`.

    A matrix naming one version, or any in a form not read as a version, is
    held to `newest` too, and a job that sets Python up naming none breaks the
    rule. A script's line spelled as the key counts as one, and hides no other
    version the job names.
    """
    matrix = _named_versions("\n".join(_STRATEGY.findall(job)))
    read = all(map(_VERSION.fullmatch, matrix))
    several = read and len(matrix) > 1
    held = set(_named_versions(_STRATEGY.sub("", job)))
    if not several:
        held.update(matrix)
    if held:
        return held == {newest}
    return several or _SETUP not in job


def _off_newest(workflow: str, newest: str) -> list[str]:
    """Each job of `workflow` that runs on one interpreter and does not name `newest` for it."""
    return [
        job for job, block in jobs(workflow).items()
        if not _follows_the_rule(block, newest)
    ]


class SingleInterpreterJobTest(unittest.TestCase):
    def test_one_interpreter_is_the_newest_tested(self) -> None:
        matrix = _named_versions(jobs(workflow_text(_MATRIX_WORKFLOW))[_MATRIX_JOB])
        workflows = [
            path.name for path in sorted(_WORKFLOW_DIR.iterdir())
            if path.suffix in _WORKFLOW_SUFFIXES
        ]
        self.assertIn(_MATRIX_WORKFLOW, workflows)
        for name in workflows:
            with self.subTest(workflow=name):
                self.assertEqual(_off_newest(workflow_text(name), matrix[-1]), [])

    def test_one_other_interpreter_is_refused(self) -> None:
        for description, job, allowed in _JOBS:
            with self.subTest(job=description):
                refused = _off_newest(f"jobs:\n  build:\n{job}", _NEWEST)
                self.assertEqual(refused, [] if allowed else ["build"])
