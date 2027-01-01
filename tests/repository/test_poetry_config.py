# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Poetry's committed lock, environment policy, and workflow installation contract.

Atheris, which only the parser fuzz targets under `fuzz/` import, is locked in
the optional `fuzz` group alone, so a default sync -- every workflow's, and the
one a checkout or the restart wrapper runs -- leaves it out, and no published
distribution declares it. Its releases ship wheels and no source, so the lock
names the wheel each interpreter the distribution supports installs.

A workflow may install Poetry in more than one job, and each such job resolves
the lock on its own runner, so the pin and the order of the steps before the
first install from the lock are held job by job, not once per file.
"""
import re
import subprocess
import textwrap
import tomllib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name
from packaging.version import Version

from tests.repository.workflow_jobs_test_support import jobs, run_commands, workflow_text

_ROOT = Path(__file__).resolve().parents[2]
_ENCODING = "utf-8"
_MANIFEST_NAME = "pyproject.toml"
_COOLDOWN_DAYS = 14
_AUDIT_WORKFLOW = "vulnerability-scan.yml"
# Every install of Poetry within one command, whatever installs it -- pipx,
# pip, uv, or a `poetry run pip` -- the first word after `install`, bare or
# quoted, that names the package, whatever comes between -- options, values, a
# `${{ matrix.* }}` expression with or without quotes -- and whatever it names
# after the package, in any case, as package names are; only `==` and a
# version is a pin.
_INSTALL = r"\binstall\b[^\n]*?\s[\"']?(?i:poetry)(?![\w-])([^\"'\s]*)"
_POETRY_INSTALL = re.compile(_INSTALL)
# The install every job that runs Poetry starts with.
_PIPX_INSTALL = f"pipx {_INSTALL}"
_POETRY_PIN = re.compile(r"==(\d+(?:\.\d+)+)")
# A job that names Poetry in any command it runs, however it installs it.
_RUNS_POETRY = re.compile(r"\bpoetry\b", re.IGNORECASE)
_SELECT = re.escape('poetry env use "$(command -v python)"')
_CHECK = re.escape("poetry check --lock")
# A job's first sync, install, or export from the lock: any command naming
# `poetry` and, after it, one of those words, whatever comes before -- an
# environment assignment, `sudo`, `bash -c` -- or between -- options, values,
# a `${{ }}` expression -- so it is placed at the start of the first such one.
_FIRST_READ = r"[^\n]*?\bpoetry\b[^\n]*?\s(?:sync|install|export)\b"
_NAME = "name"
_FUZZ_GROUP = "fuzz"
_ATHERIS = "atheris"
_CLASSIFIER_PREFIX = "Programming Language :: Python :: "
# Each workflow, and what every job of it that runs Poetry runs in this
# order: the install, the checks before anything reads the lock, the job's
# first read of it, and the read the workflow installs or audits from.
_INSTALL_ORDERS = (
    ("ci.yml", (
        _PIPX_INSTALL, _SELECT, _CHECK, _FIRST_READ,
        re.escape("poetry sync --no-interaction"),
    )),
    ("docs.yml", (
        _PIPX_INSTALL, _SELECT, _CHECK, _FIRST_READ,
        re.escape("poetry sync --with docs --no-interaction"),
    )),
    (_AUDIT_WORKFLOW, (
        _PIPX_INSTALL, _CHECK, _FIRST_READ,
        re.escape("poetry export --all-groups --without-hashes -f requirements.txt"),
    )),
)
# Each job that ends on a sync of its own in place of its workflow's, with that
# sync: the one job of `ci.yml` whose tests need the optional `dashboard` group.
_DASHBOARD_JOB = "dashboard"
_OWN_SYNCS = (
    (_DASHBOARD_JOB, re.escape("poetry sync --with dashboard --no-interaction")),
)
# A workflow whose first job, `lint`, installs Poetry in order; the reading
# test below varies only the steps of the `ci` job that follows it.
_INSTALL_STEP = '      - run: pipx install "poetry==2.5.1"\n'
_SELECT_STEP = '      - run: poetry env use "$(command -v python)"\n'
_CHECK_STEP = "      - run: poetry check --lock\n"
_SYNC_STEP = "      - run: poetry sync --no-interaction\n"
_IN_ORDER = f"{_INSTALL_STEP}{_SELECT_STEP}{_CHECK_STEP}{_SYNC_STEP}"
_SYNC_FIRST = f"{_INSTALL_STEP}{_SELECT_STEP}{_SYNC_STEP}{_CHECK_STEP}"
_PINNED_INSTALL = 'install "poetry==2.5.1"'
_OTHER_PIN = _IN_ORDER.replace("2.5.1", "2.4.0")
_FORCED_PIN = _IN_ORDER.replace(_PINNED_INSTALL, 'install --force "poetry==2.4.0"')
_VALUED_PIN = _IN_ORDER.replace(_PINNED_INSTALL, "install --python python3.12 poetry==2.4.0")
_MATRIX_PIN = _IN_ORDER.replace(
    _PINNED_INSTALL, 'install --python "python${{ matrix.python-version }}" "poetry==2.4.0"',
)
_BARE_MATRIX_PIN = _IN_ORDER.replace(
    _PINNED_INSTALL, 'install --python python${{ matrix.python-version }} "poetry==2.4.0"',
)
_EARLY_SYNC = _IN_ORDER.replace(_CHECK_STEP, f"      - run: poetry sync --no-root\n{_CHECK_STEP}")
_GLOBAL_FLAG_SYNC = _IN_ORDER.replace(
    _CHECK_STEP, f"      - run: poetry --no-interaction sync --no-root\n{_CHECK_STEP}",
)
_NAMED_CHECK = _IN_ORDER.replace(
    _CHECK_STEP, "      - name: poetry check --lock\n        run: |\n          poetry sync --no-root\n"
    "          poetry check --lock\n",
)
_PRINTED_CHECK = _IN_ORDER.replace(_CHECK_STEP, "      - run: echo poetry check --lock\n")
_QUOTED_SYNC = _IN_ORDER.replace(_CHECK_STEP, f"      - run: 'poetry sync --no-root'\n{_CHECK_STEP}")
_COMMENTED_SYNC = _IN_ORDER.replace(
    _CHECK_STEP, f"      - run: 'poetry sync --no-root'  # install dependencies\n{_CHECK_STEP}",
)
_PIP_INSTALL = _IN_ORDER.replace(_INSTALL_STEP, '      - run: pip install "poetry==2.4.0"\n')
_EXTRA_PIP_INSTALL = f'{_IN_ORDER}      - run: pip install "poetry==2.4.0"\n'
_ENV_SYNC = _IN_ORDER.replace(_CHECK_STEP, f"      - run: POETRY_NO_INTERACTION=1 poetry sync\n{_CHECK_STEP}")
_EXPRESSION_READ = "      - run: poetry -C ${{ env.PROJECT_DIR || github.workspace }} sync --no-root\n"
_EXPRESSION_SYNC = _IN_ORDER.replace(_CHECK_STEP, f"{_EXPRESSION_READ}{_CHECK_STEP}")
_CAPITAL_PIN = f'{_IN_ORDER}      - run: pipx install --force "Poetry==2.4.0"\n'
# A sync after a `#` the shell reads inside quotes, which comments nothing out,
# and a lock check after a ` #` that ends a plain `run:` value in YAML, which
# never reaches the shell.
_QUOTED_HASH_SYNC = _IN_ORDER.replace(
    _CHECK_STEP,
    f'      - run: |\n          echo "Run #$GITHUB_RUN_NUMBER" && poetry sync --no-root\n{_CHECK_STEP}',
)
_YAML_COMMENTED_CHECK = _IN_ORDER.replace(_CHECK_STEP, '      - run: echo "Check #1" && poetry check --lock\n')
# A lock check that, ahead of an early sync, sits only in the words `echo`
# prints, after a quoted `&&` and on a quoted line of its own.
_QUOTED_CHECK = _IN_ORDER.replace(
    _CHECK_STEP,
    '      - run: |\n          echo "poetry --version && poetry check --lock"\n          echo "Next:\n'
    '          poetry check --lock"\n          poetry sync --no-root\n          poetry check --lock\n',
)
_FOLDED_PIN = _IN_ORDER.replace(
    _INSTALL_STEP, "      - run: >-\n          pipx install --force\n          poetry==2.4.0\n",
)
_FLOW_PIN = f"{_IN_ORDER}      - {{run: 'pipx install --force poetry==2.4.0'}}\n"
_OTHER_PINS = (
    _OTHER_PIN, _FORCED_PIN, _VALUED_PIN, _MATRIX_PIN, _BARE_MATRIX_PIN, _FOLDED_PIN, _PIP_INSTALL,
    _EXTRA_PIP_INSTALL, _CAPITAL_PIN, _FLOW_PIN,
)
_MISORDERED = (
    _SYNC_FIRST, _EARLY_SYNC, _GLOBAL_FLAG_SYNC, _NAMED_CHECK, _PRINTED_CHECK, _QUOTED_SYNC,
    _COMMENTED_SYNC, _PIP_INSTALL, _ENV_SYNC, _EXPRESSION_SYNC, _QUOTED_HASH_SYNC, _YAML_COMMENTED_CHECK,
    _QUOTED_CHECK,
)
_FIRST_JOB = f"jobs:\n  lint:\n    steps:\n{_IN_ORDER}  ci:\n    steps:\n"
# The second job's steps listed flush with its `steps:` key, or an early sync
# written as a flow mapping: layouts the reader refuses rather than read as
# running nothing.
_FLUSH_STEPS = _IN_ORDER.replace("      - ", "    - ")
_FLOW_SYNC = _IN_ORDER.replace(_CHECK_STEP, f"      - {{run: poetry sync --no-root}}\n{_CHECK_STEP}")
# The same workflow with a comment after the second job's id.
_COMMENTED_JOB = _FIRST_JOB.replace("  ci:\n", "  ci:  # the matrix\n")
# The same workflow with the job that takes a sync of its own in place of the
# second, and the steps that install the group it needs.
_GROUP_JOB = _FIRST_JOB.replace("  ci:\n", f"  {_DASHBOARD_JOB}:\n")
_GROUP_IN_ORDER = _IN_ORDER.replace("poetry sync", "poetry sync --with dashboard")
_GROUP_SYNC_FIRST = _SYNC_FIRST.replace("poetry sync", "poetry sync --with dashboard")


def _toml(name: str) -> dict:
    return tomllib.loads((_ROOT / name).read_text(encoding=_ENCODING))


def _poetry_table() -> dict:
    return _toml(_MANIFEST_NAME)["tool"]["poetry"]


def _workflow_version(workflow: str) -> Version:
    """The one version every Poetry install in `workflow` pins, however many jobs install it.

    Installs are read from the commands each job's `run:` keys hand their
    shell, so a folded or quoted `run:` value counts as the command it is.
    """
    specifiers = {
        specifier
        for block in jobs(workflow).values()
        for specifier in _POETRY_INSTALL.findall("\n".join(run_commands(block)))
    }
    pins = [_POETRY_PIN.fullmatch(found) for found in specifiers]
    if len(pins) == 1 and pins[0]:
        return Version(pins[0].group(1))
    raise ValueError("Every Poetry install in a workflow must name the same `==` pin")


def _misordered_jobs(workflow: str, steps: tuple[str, ...]) -> list[str]:
    """Each job that runs Poetry and misses one of `steps`, or matches one ahead of the step before it.

    Only the commands the job's `run:` keys hand their shell are read, one a
    line, and a step is placed where its pattern first starts one of them --
    where the text before that match ends, the whole text where nothing
    matches. A step's name or a command `echo` prints places no required step,
    while the first read is placed by any command that names one, so a read
    with any flags, or behind anything else in its command, ahead of the lock
    check misorders the job even when the expected sync follows the check. A
    job naming Poetry in any command is held to `steps`, so one installing it
    other than by the pinned `pipx install` misses the first. A
    job in `_OWN_SYNCS` is held to its own sync in place of the last of `steps`.
    """
    misordered = []
    for job, block in jobs(workflow).items():
        commands = "\n".join(run_commands(block))
        positions = [
            len(re.split(rf"(?m)^(?:{step})", commands, maxsplit=1)[0])
            for step in (
                *steps[:-1],
                dict(_OWN_SYNCS).get(job, steps[-1]),
            )
        ]
        if _RUNS_POETRY.search(commands) and (
            len(commands) in positions or positions != sorted(positions)
        ):
            misordered.append(job)
    return misordered


class PoetryLockTest(unittest.TestCase):
    def test_lock_uses_implicit_pypi(self) -> None:
        packages = _toml("poetry.lock")["package"]
        names = [canonicalize_name(package[_NAME]) for package in packages]
        self.assertTrue(names)
        self.assertEqual(len(names), len(set(names)), "Locked package names must be unique")
        self.assertNotIn("chipping-orchestrator", names)
        self.assertEqual([package[_NAME] for package in packages if "source" in package], [])
        self.assertNotIn("source", _poetry_table())

    def test_runtime_ranges_cover_locked_versions(self) -> None:
        packages = _toml("poetry.lock")["package"]
        for declared in _toml(_MANIFEST_NAME)["project"]["dependencies"]:
            dependency = Requirement(declared)
            with self.subTest(dependency=dependency.name):
                locked = [
                    Version(package["version"]) for package in packages
                    if canonicalize_name(package[_NAME]) == canonicalize_name(dependency.name)
                ]
                self.assertTrue(locked)
                floors = [Version(bound.version) for bound in dependency.specifier if bound.operator == ">="]
                self.assertEqual(len(floors), 1)
                self.assertTrue(any(bound.operator == "<" for bound in dependency.specifier))
                self.assertTrue(all(version in dependency.specifier for version in locked))

    def test_atheris_only_in_the_fuzz_group(self) -> None:
        manifest = _toml(_MANIFEST_NAME)
        declared = {"runtime": manifest["project"]["dependencies"], **manifest["dependency-groups"]}
        declaring = [
            group for group, requirements in declared.items()
            if any(canonicalize_name(Requirement(requirement).name) == _ATHERIS for requirement in requirements)
        ]
        self.assertEqual(declaring, [_FUZZ_GROUP])

    def test_atheris_locks_every_supported_wheel(self) -> None:
        manifest = _toml(_MANIFEST_NAME)
        atheris = self._locked_atheris()
        self.assertEqual(atheris["groups"], [_FUZZ_GROUP])
        self.assertIn(Version(atheris["version"]), next(
            Requirement(requirement).specifier for requirement in manifest["dependency-groups"][_FUZZ_GROUP]
            if canonicalize_name(Requirement(requirement).name) == _ATHERIS
        ))
        wheels = " ".join(locked_file["file"] for locked_file in atheris["files"])
        for classifier in manifest["project"]["classifiers"]:
            interpreter = classifier.removeprefix(_CLASSIFIER_PREFIX).replace(".", "")
            with self.subTest(interpreter=interpreter):
                self.assertIn(f"-cp{interpreter}-cp{interpreter}-manylinux", wheels)

    def _locked_atheris(self) -> dict:
        """The one locked Atheris, which no other locked package depends on."""
        packages = _toml("poetry.lock")["package"]
        dependents = [
            package[_NAME] for package in packages
            if _ATHERIS in package.get("dependencies", {})
        ]
        self.assertEqual(dependents, [])
        locked = [package for package in packages if canonicalize_name(package[_NAME]) == _ATHERIS]
        self.assertEqual(len(locked), 1)
        return locked[0]


class PoetryEnvironmentTest(unittest.TestCase):
    def test_checkout_and_cooldown_policy(self) -> None:
        configuration = _toml("poetry.toml")
        self.assertIs(configuration["virtualenvs"]["in-project"], True)
        self.assertEqual(configuration["solver"]["min-release-age"], _COOLDOWN_DAYS)
        groups = _poetry_table()["group"]
        for name in ("docs", "dashboard", _FUZZ_GROUP):
            with self.subTest(group=name):
                self.assertIs(groups[name]["optional"], True)
        self.assertFalse(groups.get("dev", {}).get("optional", False))


class PoetryWorkflowTest(unittest.TestCase):
    def test_workflows_check_before_sync_or_export(self) -> None:
        requirement = SpecifierSet(_poetry_table()["requires-poetry"])
        for name, steps in _INSTALL_ORDERS:
            workflow = workflow_text(name)
            with self.subTest(workflow=name):
                self.assertIn(_workflow_version(workflow), requirement)
                self.assertRegex("".join(jobs(workflow).values()), _POETRY_INSTALL, "no job installs Poetry")
                self.assertEqual(_misordered_jobs(workflow, steps), [])

    def test_every_installing_job_answers_for_itself(self) -> None:
        """A second job installing Poetry is held to the pin and the order on its own.

        The first job installs at the pin and in order, so a check that read
        only a file's first install, or each step's first appearance in the
        file, would pass every broken workflow below. Several jobs installing
        at the one pin, each in order, are what `ci.yml` declares.
        """
        steps = _INSTALL_ORDERS[0][1]
        self.assertEqual(_workflow_version(f"{_FIRST_JOB}{_IN_ORDER}"), Version("2.5.1"))
        self.assertEqual(_misordered_jobs(f"{_FIRST_JOB}{_IN_ORDER}", steps), [])
        for pinned in _OTHER_PINS:
            with self.subTest(second_job=pinned), self.assertRaises(ValueError):
                _workflow_version(f"{_FIRST_JOB}{pinned}")
        for ordered in _MISORDERED:
            with self.subTest(second_job=ordered):
                self.assertEqual(_misordered_jobs(f"{_FIRST_JOB}{ordered}", steps), ["ci"])
        self.assertEqual(_misordered_jobs(f"{_COMMENTED_JOB}{_EARLY_SYNC}", steps), ["ci"])
        for unread in (_FLUSH_STEPS, _FLOW_SYNC):
            with self.subTest(second_job=unread), self.assertRaises(ValueError):
                _misordered_jobs(f"{_FIRST_JOB}{unread}", steps)

    def test_the_dashboard_job_takes_its_own_sync(self) -> None:
        """The job is held to the order every other is, with its own sync in place of theirs.

        A sync is matched from the start of its command, so options written
        after it, `--with dashboard` among them, are not read.
        """
        cases = (
            (f"{_GROUP_JOB}{_GROUP_IN_ORDER}", []),
            (f"{_GROUP_JOB}{_GROUP_SYNC_FIRST}", [_DASHBOARD_JOB]),
            (f"{_GROUP_JOB}{_IN_ORDER}", [_DASHBOARD_JOB]),
            (f"{_FIRST_JOB}{_GROUP_IN_ORDER}", ["ci"]),
        )
        for workflow, misordered in cases:
            with self.subTest(workflow=workflow):
                self.assertEqual(_misordered_jobs(workflow, _INSTALL_ORDERS[0][1]), misordered)

    def test_audit_reads_all_pins(self) -> None:
        workflow = workflow_text(_AUDIT_WORKFLOW)
        self.assertRegex(workflow, r'pipx inject poetry "poetry-plugin-export==\d+(?:\.\d+)+"')
        commands = (
            'pipx inject poetry "poetry-plugin-export==',
            "poetry export --all-groups --without-hashes -f requirements.txt",
            'pipx run "pip-audit>=2.9,<3"',
        )
        order = [workflow.index(command) for command in commands]
        self.assertEqual(order, sorted(order))
        self.assertIn("sed 's/ ;.*//'", workflow)
        self.assertIn("--no-deps --disable-pip --strict", workflow)

    def test_audit_export_requires_valid_output(self) -> None:
        export_step = re.search(
            r"      - name: Export every pin in poetry\.lock\n"
            r"        shell: bash\n"
            r"        run: \|\n(?P<script>(?:          .*\n)+)",
            workflow_text(_AUDIT_WORKFLOW),
        )
        self.assertIsNotNone(export_step)
        for export_script, succeeds in (
            ("return 9", False),
            (r"printf 'example==1.0\n'; return 9", False),
            ("return 0", False),
            (r'printf "example==1.0 ; python_version >= \"3.12\"\n"', True),
        ):
            with self.subTest(export_script=export_script), TemporaryDirectory() as directory:
                completed = subprocess.run(
                    ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail"],
                    input=f"poetry() {{\n{export_script}\n}}\n{textwrap.dedent(export_step.group('script'))}",
                    cwd=directory,
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                self.assertEqual(completed.returncode == 0, succeeds)
                if succeeds:
                    self.assertEqual(
                        (Path(directory) / "pinned-requirements.txt").read_text(encoding=_ENCODING),
                        "example==1.0\n",
                    )
