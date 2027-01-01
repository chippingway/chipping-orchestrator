# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the CI workflow declares beyond the commands it runs.

Five of its decisions are invisible to every other check here, and each one
changes what a green run means.

The concurrency block decides which run survives. A pull request is grouped by
its ref and cancelled in progress, so a second push drops the run its own
earlier push started instead of leaving it racing the head that replaced it.
Every other run is grouped by its run id, which is what makes a push to `main`
uncancellable: `cancel-in-progress: false` protects a run that has started,
but GitHub holds one pending run per group and cancels the one a newcomer
replaces, so a shared group would still let a third push evict a queued `main`
run. A run there is the record of what the merged commit does, and a group
nothing else can enter is what keeps it.

The interpreter matrix decides what "the tests passed" covers. It names the
versions a run proves rather than the ones the distribution admits --
`requires-python` sets a floor and no ceiling -- so the floor is the one end
held against the manifest below. Which test directories its legs run, and
which the `repository` job runs once, is held in `test_ci_test_jobs`.

The `lint` job decides whether a run lints at all. Ruff's and WPS's verdicts
are facts about the tree rather than the interpreter, so one job runs both,
once per run, on the newest interpreter the matrix tests, and no matrix leg
repeats them; an edit that drops them from every job would leave CI green over
a lint failure, and nothing but this file reads which job runs them.

The coverage core decides what the pytest step costs. Below 3.14 coverage.py
traces with its C tracer unless told otherwise, so every leg names the
`sys.monitoring` core in the step's own environment, with no condition that
could leave one leg on the default.

The packaging steps decide whether the distribution works at all. The steps
above them reach the console script through an editable install of the source
tree, which says nothing about what the build backend packaged, so a wheel
that ships no package, an entry point naming a module it does not carry, a
runtime dependency only the lockfile supplies, or a `.env` template left out of
the package data stays green until someone installs the distribution.

Nothing in the tree runs this file -- GitHub does -- so each decision is held
as the text GitHub has to receive.
"""
from __future__ import annotations

import re
import tomllib
import unittest
from pathlib import Path

from tests.repository.workflow_jobs_test_support import jobs, run_commands, step_lines

_REPO_ROOT = Path(__file__).resolve().parents[2]
_CI_WORKFLOW = _REPO_ROOT / ".github" / "workflows" / "ci.yml"
_MANIFEST = _REPO_ROOT / "pyproject.toml"
_ENCODING = "utf-8"

# Every interpreter the workflow installs, tests, and smoke-tests the wheel
# under, in matrix order. The first is the floor `requires-python` declares;
# the last is the newest one a run covers, and the one the `lint` job runs on.
_PYTHON_VERSIONS = ("3.12", "3.13", "3.14")
_NEWEST = _PYTHON_VERSIONS[-1]

# The ref keys a pull request's lane; the run id gives every other run a lane
# of its own, which no later run can be queued into and evict it from.
_CONCURRENCY_BLOCK = "\n".join((
    "concurrency:",
    "  group: ${{ github.workflow }}-"
    + "${{ github.event_name == 'pull_request' && github.ref || github.run_id }}",
    "  cancel-in-progress: ${{ github.event_name == 'pull_request' }}",
))

_LINT_JOB = "lint"
_MATRIX_JOB = "ci"
# The newest tested interpreter as the lint job's setup step names it, on a line
# of its own rather than in a comment.
_LINT_INTERPRETER = re.compile(rf'^ +python-version: "{_NEWEST}"$', re.MULTILINE)
# The two lint commands, over the paths and selection the develop skill lints
# locally, each a whole command, as a job runs it on a `run:` line or in a block.
_LINT_COMMANDS = (
    "poetry run ruff check orchestrator tests fuzz .github/scripts",
    "poetry run flake8 orchestrator tests fuzz .github/scripts --select=WPS",
)
_RUFF = _LINT_COMMANDS[0]
# One job's steps, each a way a command does or does not reach the shell: a
# `run:` line, a `run: |` block, a `run: >-` block folding one command over two
# lines or into the words `echo` prints, a quoted command with a comment after
# it, a command after `&&`, a shell comment, the words `echo` prints, a step's
# name, an input, a command behind an environment assignment or inside `bash -c`,
# a `>-` block whose first line is a shell comment the command folds into.
_RUN_LINE = f"    steps:\n      - run: {_RUFF}\n"
_RUN_BLOCK = f"    steps:\n      - name: Lint\n        run: |\n          true\n          {_RUFF}\n"
_RUFF_OVER_TWO_LINES = _RUFF.replace(" fuzz ", "\n          fuzz ")
_FOLDED = f"    steps:\n      - run: >-\n          {_RUFF_OVER_TWO_LINES}\n"
_FOLDED_ECHO = f"    steps:\n      - run: >-\n          echo Checking style\n          {_RUFF}\n"
_QUOTED_COMMENTED = f"    steps:\n      - run: '{_RUFF}'  # check style\n"
_CHAINED = f"    steps:\n      - run: true && {_RUFF}\n"
_ECHOED = f"    steps:\n      - run: echo {_RUFF}\n"
_COMMENTED = f"    steps:\n      - run: echo skipped # {_RUFF}\n"
_NAMED = f"    steps:\n      - name: {_RUFF}\n        run: true\n"
_INPUT = f"    steps:\n      - uses: owner/action@v1\n        with:\n          args: {_RUFF}\n"
_ENV_PREFIXED = f"    steps:\n      - run: POETRY_NO_INTERACTION=1 {_RUFF}\n"
_SHELL_WRAPPED = f"    steps:\n      - run: bash -c '{_RUFF}'\n"
_FOLDED_COMMENT = f"    steps:\n      - run: >-\n          # Check style\n          {_RUFF}\n"
# Two lint steps the shell can end without running a linter or failing: Ruff
# with WPS run only when it fails, and Ruff with its failure forgiven.
_EITHER = f"    steps:\n      - run: {_RUFF} || {_LINT_COMMANDS[1]}\n"
_FORGIVEN = f"    steps:\n      - run: {_RUFF} || true\n"
# A lint step listed flush with its `steps:` key, one listed deeper than six
# spaces, one written as a flow mapping, and one under a quoted key: valid
# YAML, in layouts the reader refuses.
_FLUSH_STEPS = f"    steps:\n    - run: {_RUFF}\n"
_DEEP_STEPS = f"    steps:\n        - run: {_RUFF}\n"
_FLOW_STEP = f"    steps:\n      - {{run: '{_RUFF}'}}\n"
_QUOTED_KEY = f'    steps:\n      - name: Lint\n        "run": {_RUFF}\n'
# Each job above stands as the one job of a workflow, read as the real one is.
_JOBS_HEAD = f"jobs:\n  {_LINT_JOB}:\n"
# A second job running Ruff ahead of `lint`, under a quoted id: valid YAML the
# reader refuses rather than lose the job before the first id it splits at.
_QUOTED_JOB = f'jobs:\n  "extra":\n{_RUN_LINE}  {_LINT_JOB}:\n{_RUN_LINE}'
# Either linter, however a command runs it, over whatever paths: only the
# `lint` job may name one in a command it runs.
_LINTER = re.compile(r"\b(?:ruff|flake8)\b")
# A step whose `run:` key's own line holds the command and nothing else, so no
# other command on that line can skip it or forgive its failure. Only that line
# is read: a plain scalar continued on the lines below it is not.
_WHOLE_RUN = "^(?: {{8}}| {{6}}- )run: {0}$"
_WHOLE_RUNS = tuple(
    re.compile(_WHOLE_RUN.format(re.escape(command)), re.MULTILINE)
    for command in _LINT_COMMANDS
)
# A key that would run a job more than once a run, skip it or one of its steps,
# let it pass over a failing one, or hand a script to a shell of its choosing.
_REPEAT_OR_SKIP = re.compile(r"^ +(?:- )?(?:strategy|if|continue-on-error|shell):", re.MULTILINE)
# The pytest step, line for line: the core is a literal of the step's own
# environment, so no leg can read another value or skip the setting.
_PYTEST_STEP_NAME = "Tests (pytest)"
_PYTEST_STEP = (
    f"name: {_PYTEST_STEP_NAME}",
    "        env:",
    "          COVERAGE_CORE: sysmon",
    "        run: poetry run python -m pytest tests --ignore=tests/repository"
    + " --cov=orchestrator --cov-report=term-missing",
)

_BUILD_COMMAND = "run: poetry build"
# Both `.env` templates read back out of the installed package, which fails on
# an artifact that left either one behind.
_TEMPLATE_READ = (
    "  'from orchestrator.service import templates as t; "
    "print(*map(len, map(t.template_text, t.TEMPLATES)))'"
)
# The invocation that proves the built wheel: an environment holding that
# wheel and the dependencies it declares and nothing else -- no project, no
# lockfile, no dev group -- running the console script and reading the
# templates out of it.
_WHEEL_SMOKE = (
    'python -m venv "$RUNNER_TEMP/wheel-env"',
    '"$RUNNER_TEMP/wheel-env/bin/python" -m pip install dist/*.whl',
    'cd "$RUNNER_TEMP"',
    '"$RUNNER_TEMP/wheel-env/bin/chipping-orchestrator" --help',
    '"$RUNNER_TEMP/wheel-env/bin/python" -c \\',
    _TEMPLATE_READ,
)
_SDIST_SMOKE = (
    'python -m venv "$RUNNER_TEMP/sdist-env"',
    '"$RUNNER_TEMP/sdist-env/bin/python" -m pip install dist/*.tar.gz',
    'cd "$RUNNER_TEMP"',
    '"$RUNNER_TEMP/sdist-env/bin/chipping-orchestrator" --help',
    '"$RUNNER_TEMP/sdist-env/bin/python" -c \\',
    _TEMPLATE_READ,
)

# The pages that state the tested versions in prose.
_DOCUMENTING_PAGES = (
    Path("README.md"),
    Path("docs") / "configuration.md",
    Path("docs") / "configuration" / "operations.md",
    Path("docs") / "security.md",
)


def _workflow() -> str:
    return _CI_WORKFLOW.read_text(encoding=_ENCODING)


def _matrix_line() -> str:
    """The matrix entry as the workflow has to spell it out."""
    versions = ", ".join(f'"{version}"' for version in _PYTHON_VERSIONS)
    return f"        python-version: [{versions}]"


class CiConcurrencyTest(unittest.TestCase):
    def test_only_a_pull_request_run_is_superseded(self) -> None:
        self.assertIn(_CONCURRENCY_BLOCK, _workflow())


class CiPythonMatrixTest(unittest.TestCase):
    def test_the_matrix_names_every_tested_version(self) -> None:
        self.assertIn(_matrix_line(), _workflow())

    def test_the_matrix_starts_at_the_declared_floor(self) -> None:
        """The oldest version installable is the oldest version run.

        `requires-python` is what an installer reads, so its floor and the
        first matrix entry are the same statement made twice; a floor raised
        past the leg that checks it would leave the range open at the bottom.
        """
        manifest = tomllib.loads(_MANIFEST.read_text(encoding=_ENCODING))
        self.assertEqual(
            manifest["project"]["requires-python"],
            f">={_PYTHON_VERSIONS[0]}",
        )

    def test_python_classifiers_match_the_matrix(self) -> None:
        manifest = tomllib.loads(_MANIFEST.read_text(encoding=_ENCODING))
        classifiers = [
            classifier for classifier in manifest["project"]["classifiers"]
            if classifier.startswith("Programming Language :: Python :: 3.")
        ]
        self.assertEqual(
            classifiers,
            [f"Programming Language :: Python :: {version}" for version in _PYTHON_VERSIONS],
        )

    def test_every_leg_traces_with_sysmon(self) -> None:
        matrix_job = jobs(_workflow())[_MATRIX_JOB]
        self.assertEqual(tuple(step_lines(matrix_job, _PYTEST_STEP_NAME)), _PYTEST_STEP)


class CiLintJobTest(unittest.TestCase):
    def test_one_job_lints_once_on_the_newest(self) -> None:
        ci_jobs = jobs(_workflow())
        linting = [
            job for job in ci_jobs
            if _LINTER.search("\n".join(run_commands(ci_jobs[job])))
        ]
        self.assertEqual(linting, [_LINT_JOB])
        for command, whole_run in zip(_LINT_COMMANDS, _WHOLE_RUNS, strict=True):
            with self.subTest(command=command):
                self.assertEqual(run_commands(ci_jobs[_LINT_JOB]).count(command), 1)
                self.assertRegex(ci_jobs[_LINT_JOB], whole_run)
        self.assertRegex(ci_jobs[_LINT_JOB], _LINT_INTERPRETER)
        self.assertNotRegex(ci_jobs[_LINT_JOB], _REPEAT_OR_SKIP)

    def test_only_what_a_step_runs_counts(self) -> None:
        cases = (
            (_RUN_LINE, True),
            (_RUN_BLOCK, True),
            (_FOLDED, True),
            (_FOLDED_ECHO, False),
            (_QUOTED_COMMENTED, True),
            (_CHAINED, True),
            (_COMMENTED, False),
            (_ECHOED, False),
            (_NAMED, False),
            (_INPUT, False),
            (_FOLDED_COMMENT, False),
        )
        for job, runs in cases:
            commands = run_commands(jobs(f"{_JOBS_HEAD}{job}")[_LINT_JOB])
            with self.subTest(job=job):
                self.assertIs(_RUFF in commands, runs)

    def test_a_lint_step_runs_its_command_alone(self) -> None:
        """Only a step whose `run:` is the command alone runs it whatever else its script does."""
        cases = (
            (_RUN_LINE, True),
            (_EITHER, False),
            (_FORGIVEN, False),
            (_CHAINED, False),
            (_RUN_BLOCK, False),
        )
        for job, alone in cases:
            block = jobs(f"{_JOBS_HEAD}{job}")[_LINT_JOB]
            with self.subTest(job=job):
                self.assertIs(bool(_WHOLE_RUNS[0].search(block)), alone)

    def test_an_unread_layout_is_refused(self) -> None:
        """Jobs or steps the reader would not find are refused, so no job reads as running nothing."""
        for steps in (_FLUSH_STEPS, _DEEP_STEPS, _FLOW_STEP, _QUOTED_KEY):
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                jobs(f"{_JOBS_HEAD}{steps}")
        with self.assertRaises(ValueError):
            jobs(_QUOTED_JOB)

    def test_any_command_naming_a_linter_counts(self) -> None:
        """A linter behind any other word of a command still counts; a name, an input, or a comment does not."""
        cases = (
            (_ENV_PREFIXED, True),
            (_SHELL_WRAPPED, True),
            (_ECHOED, True),
            (_COMMENTED, False),
            (_NAMED, False),
            (_INPUT, False),
        )
        for job, names in cases:
            block = jobs(f"{_JOBS_HEAD}{job}")[_LINT_JOB]
            commands = "\n".join(run_commands(block))
            with self.subTest(job=job):
                self.assertIs(bool(_LINTER.search(commands)), names)


class CiDistributionSmokeTest(unittest.TestCase):
    def test_the_run_launches_both_distributions(self) -> None:
        workflow = _workflow()
        self.assertIn(_BUILD_COMMAND, workflow)
        for commands in (_WHEEL_SMOKE, _SDIST_SMOKE):
            with self.subTest(artifact=commands[0]):
                script = "\n".join(f"          {command}" for command in commands)
                self.assertIn(script, workflow)
                self.assertLess(workflow.index(_BUILD_COMMAND), workflow.index(script))


class DocumentedPythonVersionsTest(unittest.TestCase):
    def test_pages_name_every_tested_version(self) -> None:
        """Prose naming a narrower range describes a gate that does not exist.

        The operator pages are where a maintainer reads which interpreters a
        merge was proven on, and nothing else would notice them drifting from
        the matrix.
        """
        for page in _DOCUMENTING_PAGES:
            prose = (_REPO_ROOT / page).read_text(encoding=_ENCODING)
            for version in _PYTHON_VERSIONS:
                with self.subTest(page=page.name, version=version):
                    self.assertIn(version, prose)
