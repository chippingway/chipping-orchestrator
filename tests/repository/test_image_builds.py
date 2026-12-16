# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The images the root `Dockerfile` builds from a planted copy of the tracked tree.

Each build passes no secret and runs with the session's Docker settings
alone, for an account with the session's own IDs. The agent image runs as
that account with Git, bash, ripgrep, and CA certificates. Each CLI, run
through the image's own executable on a read-only root with an empty home
mounted, reports the release its label records, and the help of each command
line the backends build with no extra arguments lists every option name that
line passes; options an agent setting adds are not covered, nor are option
values. The home then holds only files the account owns. Nothing planted
reaches either image, in any file, the build history, or the configuration,
and the agent image carries no `.git`, lock, or manifest. The runtime
environment holds exactly the export's pins for its platform, each the
version the lock records, plus the package, and no Poetry, optional group, or
agent CLI; its default command prints the package's help. A change of version
alone rebuilds the wheel's layer and reuses every other. A UID the base image
already gives an account stops the build, and a GID it already assigns is
shared, leaving the account `agent` with its own home. The installed package
is no source checkout, so the polling loop gets no HEAD to probe upstream
merges against. An image derived from the agent image as the operations guide
documents finds its Poetry with an empty home mounted.

Building downloads the base image, the locked packages, and the three CLI
releases, so these checks run only when `IMAGE_BUILD_TESTS=1` asks for them,
and skip with that reason otherwise. None of them logs a CLI in.
"""
from __future__ import annotations

import json
import os
import re
import tomllib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from packaging.markers import Marker

from orchestrator.agents import models as _models
from orchestrator.agents.backends import agy as _agy, claude as _claude, codex as _codex
from tests.repository import image_test_support as support

_PROJECT = "pyproject.toml"
_PACKAGE = "chipping-orchestrator"
_EXPORT = "/usr/local/share/chipping-orchestrator/requirements.txt"
_PYTHON_RUN = ("/opt/chipping-orchestrator/bin/python", "-I", "-c")
_SHELL = ("sh", "-c")
_LABELS_FORMAT = "{{json .Config.Labels}}"
_LAYERS_FORMAT = "{{json .RootFS.Layers}}"
_TARGET = "--target"
_TARGETS = ("runtime", "agent")
# The account both images run as.
_ACCOUNT = "agent"
_GUIDE = "docs/configuration/operations.md"
_BUILDER_REQUIREMENTS = "docker/poetry-requirements.txt"
_DERIVED_REQUIREMENTS = "poetry-requirements.txt"
_DERIVED_PROBE = "id -un; command -v poetry; poetry --version"
_DERIVED_OUTPUT = (_ACCOUNT, "/usr/local/bin/poetry", "Poetry (version 2.5.1)")
_ACCOUNT_PROBE = """
id -u
id -g
id -un
echo "$HOME"
command -v git
command -v rg
command -v bash
test -s /etc/ssl/certs/ca-certificates.crt
"""
_ACCOUNT_OUTPUT = (_ACCOUNT, "/home/agent", "/usr/bin/git", "/usr/bin/rg", "/usr/bin/bash")
_AGENT_TOOLS = "for tool in git rg codex claude agy; do command -v $tool; done"
_PACKAGE_HELP = (("--help",), ("run", "--help"))
_RUNTIME_USAGE = "usage: chipping-orchestrator"
# Every planted file holds the marker; the kernel's trees are no image content.
_MARKER_SEARCH = (
    "grep", "-rlsF", "--exclude-dir=proc", "--exclude-dir=sys", "--exclude-dir=dev", support.MARKER, "/",
)
_FOREIGN_SEARCH = (
    "find", "/", "-xdev", "(", "-name", ".git", "-o", "-name", "poetry.lock", "-o", "-name", _PROJECT, ")", "-print",
)
_NOT_FOUND = 1
# The label each CLI's release is recorded under.
_LABEL = "io.github.chippingway.chipping-orchestrator.{0}.version"
_CLI_NAMES = ("codex", "claude-code", "antigravity")
_CODEX, _CLAUDE, _AGY = (_LABEL.format(cli) for cli in _CLI_NAMES)
_PROMPT = "prompt"
_SCRATCH = Path("/tmp")
_LAST_MESSAGE = _SCRATCH / "last-message"
_FRESH = _models.AgentRunOptions(timeout=60)
_RESUMED = _models.AgentRunOptions(resume_session_id="session", timeout=60)
# The arguments of every command line the orchestrator gives an agent CLI,
# fresh and resumed, with the label its CLI's release is recorded under and
# the CLI's executable in the image, which stands in for the one the host's
# settings put first.
_BACKEND_COMMANDS = (
    (_CLAUDE, "claude", _claude.claude_command(_PROMPT, _FRESH)[1:]),
    (_CLAUDE, "claude", _claude.claude_command(_PROMPT, _RESUMED)[1:]),
    (_CODEX, "codex", _codex.codex_command(_PROMPT, _SCRATCH, _LAST_MESSAGE, _FRESH)[1:]),
    (_CODEX, "codex", _codex.codex_command(_PROMPT, _SCRATCH, _LAST_MESSAGE, _RESUMED)[1:]),
    (_AGY, "agy", _agy.agy_command(_PROMPT, _RESUMED)[1:]),
)
_FLAG = re.compile(r"(?<![\w-])--?[A-Za-z][\w-]*")
# What `venv` seeds an environment with, beside the package and its locked dependencies.
_SEEDED = frozenset(("pip",))
_TOOLING = frozenset(("poetry", "poetry-core", "poetry-plugin-export"))
_BUILD_ARG = "--build-arg"
# A UID and GID the base image gives `www-data`, and a GID it gives `users`.
_TAKEN_IDS = (_BUILD_ARG, "AGENT_UID=33", _BUILD_ARG, "AGENT_GID=33")
_TAKEN_UID = "AGENT_UID 33 already belongs to www-data in the base image"
_SHARED_GID = (_BUILD_ARG, "AGENT_GID=100")
_SHARED_IDENTITY = ("100", _ACCOUNT, "users", "/home/agent")
_IDENTITY_PROBE = """
id -u
id -g
id -un
id -gn
echo "$HOME"
"""
_VERSION_FILES = (_PROJECT, "orchestrator/__init__.py")
_PINNED = re.compile(
    r"(?P<name>[\w.-]+)==(?P<version>[^\s;]+)(?: ; (?P<marker>(?:(?! --).)+))?(?: --hash=sha256:[0-9a-f]{64})+",
)
_ANY_PLATFORM = "python_version >= '3'"
_CONTINUATION = re.compile(r"\s*\\\n\s*")
_REQUIREMENT_NAME = re.compile(r"^[\w.-]+")
_SEPARATORS = re.compile(r"[-_.]+")
_POETRY_IMAGE = re.compile(r"#### Poetry for this repository\n.*?```dockerfile\n(.*?)```", re.DOTALL)
_MARKER_ENVIRONMENT = """
import json
from pip._vendor.packaging.markers import default_environment
print(json.dumps(default_environment()))
"""
_DISTRIBUTIONS = """
import importlib.metadata, json
print(json.dumps({found.metadata["Name"]: found.version for found in importlib.metadata.distributions()}))
"""
_SELF_UPDATE_PROBE = """
set -e
git init -q -b main /tmp/target
git -C /tmp/target -c user.name=probe -c user.email=probe@example.invalid commit -q --allow-empty -m probe
git -C /tmp/target remote add origin https://github.com/acme/api.git
REPOS='acme/api|/tmp/target|main' /opt/chipping-orchestrator/bin/python -I -c '
import json
from orchestrator.runtime import self_update
from orchestrator.service import paths
print(json.dumps([paths.is_source_checkout(paths.PACKAGE_ROOT), self_update.own_head_sha()]))
'
"""


def _builds_requested() -> None:
    """Skip unless image builds were asked for and a daemon with BuildKit answers."""
    if os.environ.get(support.OPT_IN) != "1" or not support.docker_builds():
        raise unittest.SkipTest(support.BUILD_SKIP)


def _version() -> str:
    manifest = tomllib.loads((support.ROOT / _PROJECT).read_text(encoding=support.ENCODING))
    return manifest["project"]["version"]


def _canonical(name: str) -> str:
    """A distribution's name as the packaging specifications normalize it."""
    return _SEPARATORS.sub("-", name).lower()


def _empty_home(case: unittest.TestCase) -> Path:
    """An empty directory to mount as the account's home, owned by the account."""
    home = Path(case.enterContext(TemporaryDirectory()))
    if not os.getuid():
        os.chown(home, *support.AGENT_IDS)
    return home


class AgentImageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _builds_requested()
        checkout = support.planted_checkout(cls.enterClassContext, cls.addClassCleanup)
        cls.image = support.build_image(checkout, cls.addClassCleanup)
        inspected = support.docker("image", "inspect", "--format", _LABELS_FORMAT, cls.image)
        cls.labels = json.loads(inspected.stdout)

    def test_account_and_tools(self) -> None:
        ran = support.run(self.image, *_SHELL, _ACCOUNT_PROBE, home=_empty_home(self))
        self.assertEqual(ran.returncode, 0, ran.stderr)
        expected = (*map(str, support.AGENT_IDS), *_ACCOUNT_OUTPUT)
        self.assertEqual(tuple(ran.stdout.split()), expected)

    def test_cli_versions_and_flags(self) -> None:
        home = _empty_home(self)
        for label, name, arguments in _BACKEND_COMMANDS:
            with self.subTest(cli=name, arguments=arguments):
                self._check_cli(label, [name, *arguments], home)
        owners = {path.lstat().st_uid for path in home.rglob("*")}
        self.assertLessEqual(owners, {support.AGENT_IDS[0]}, "the account owns what it wrote in its home")

    def test_nothing_planted_reaches_the_image(self) -> None:
        found = support.run(self.image, *_MARKER_SEARCH, root=True)
        self.assertEqual((found.returncode, found.stdout), (_NOT_FOUND, ""), found.stderr)
        foreign = support.run(self.image, *_FOREIGN_SEARCH, root=True)
        self.assertEqual(foreign.stdout, "")
        history = support.docker("history", "--no-trunc", self.image).stdout
        configuration = support.docker("image", "inspect", self.image).stdout
        self.assertNotIn(support.MARKER, history + configuration)

    def test_package_runs_without_a_checkout(self) -> None:
        home = _empty_home(self)
        probed = support.run(self.image, *_SHELL, _SELF_UPDATE_PROBE, home=home)
        self.assertEqual(probed.returncode, 0, probed.stderr)
        self.assertEqual(json.loads(probed.stdout), [False, None], "the loop has no HEAD to probe merges against")
        version = support.run(self.image, _PACKAGE, "--version", home=home)
        self.assertEqual(version.stdout.strip(), f"{_PACKAGE} {_version()}")
        for arguments in _PACKAGE_HELP:
            helped = support.run(self.image, _PACKAGE, *arguments, home=home)
            self.assertEqual(helped.returncode, 0, helped.stderr)

    def test_derived_tool_runs_with_an_empty_home(self) -> None:
        guide = (support.ROOT / _GUIDE).read_text(encoding=support.ENCODING)
        documented = _POETRY_IMAGE.search(guide).group(1)
        context = Path(self.enterContext(TemporaryDirectory()))
        (context / "Dockerfile").write_text(documented, encoding=support.ENCODING)
        (context / _DERIVED_REQUIREMENTS).write_bytes((support.ROOT / _BUILDER_REQUIREMENTS).read_bytes())
        derived = support.build_image(context, self.addCleanup, _BUILD_ARG, f"AGENT_IMAGE={self.image}")
        ran = support.run(derived, *_SHELL, _DERIVED_PROBE, home=_empty_home(self))
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(tuple(ran.stdout.splitlines()), _DERIVED_OUTPUT)

    def _check_cli(self, label: str, command: list[str], home: Path) -> None:
        """The CLI reports the release `label` records, and its help lists every option `command` passes."""
        options = [token for token in command if token.startswith("-")]
        reported = support.run(self.image, command[0], "--version", home=home)
        self.assertIn(self.labels[label], reported.stdout.split())
        subcommand = command[:command.index(options[0])]
        helped = support.run(self.image, *subcommand, "--help", home=home)
        self.assertEqual(helped.returncode, 0, helped.stderr)
        printed = helped.stdout + helped.stderr
        self.assertLessEqual(set(options), set(_FLAG.findall(printed)))


class RuntimeImageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _builds_requested()
        checkout = support.planted_checkout(cls.enterClassContext, cls.addClassCleanup)
        cls.image = support.build_image(checkout, cls.addClassCleanup, _TARGET, "runtime")

    def test_installs_match_export_and_lock(self) -> None:
        installed = self._installed()
        pins = self._pins()
        self.assertEqual(installed.pop(_PACKAGE), _version())
        self.assertEqual(installed.keys() ^ pins.keys(), _SEEDED, "the environment holds the pins alone")
        self.assertEqual({name: installed[name] for name in pins}, pins)
        locked = self._locked()
        self.assertEqual({name: locked[name] for name in pins}, pins, "the export pins what the lock records")

    def test_runtime_lacks_tooling_and_agents(self) -> None:
        unwanted = self._grouped() | _TOOLING
        self.assertFalse(unwanted & self._installed().keys())
        tools = support.run(self.image, *_SHELL, _AGENT_TOOLS)
        self.assertEqual(tools.stdout, "")
        found = support.run(self.image, *_MARKER_SEARCH, root=True)
        self.assertEqual((found.returncode, found.stdout), (_NOT_FOUND, ""), found.stderr)
        default = support.docker("run", "--rm", "--read-only", self.image)
        self.assertEqual(default.returncode, 0, default.stderr)
        self.assertTrue(default.stdout.startswith(_RUNTIME_USAGE), default.stdout)

    def _installed(self) -> dict[str, str]:
        printed = support.run(self.image, *_PYTHON_RUN, _DISTRIBUTIONS).stdout
        listed = json.loads(printed)
        return {_canonical(name): version for name, version in listed.items()}

    def _pins(self) -> dict[str, str]:
        """The export's pins whose markers this image's interpreter and platform satisfy."""
        export = support.run(self.image, "cat", _EXPORT).stdout
        printed = support.run(self.image, *_PYTHON_RUN, _MARKER_ENVIRONMENT).stdout
        environment = json.loads(printed)
        pins = map(_PINNED.fullmatch, _CONTINUATION.sub(" ", export).splitlines())
        return {
            _canonical(pin["name"]): pin["version"]
            for pin in pins
            if pin and Marker(pin["marker"] or _ANY_PLATFORM).evaluate(environment)
        }

    def _locked(self) -> dict[str, str]:
        lock = tomllib.loads((support.ROOT / "poetry.lock").read_text(encoding=support.ENCODING))
        return {_canonical(package["name"]): package["version"] for package in lock["package"]}

    def _grouped(self) -> set[str]:
        """Every package an optional or development dependency group of the manifest names."""
        manifest = tomllib.loads((support.ROOT / _PROJECT).read_text(encoding=support.ENCODING))
        return {
            _canonical(_REQUIREMENT_NAME.match(requirement).group())
            for requirements in manifest["dependency-groups"].values() for requirement in requirements
        }


class VariantBuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        _builds_requested()

    def test_version_bump_rebuilds_the_wheel_alone(self) -> None:
        released = support.planted_checkout(self.enterContext, self.addCleanup)
        bumped = support.planted_checkout(self.enterContext, self.addCleanup)
        self._bump(bumped)
        for target in _TARGETS:
            with self.subTest(target=target):
                before = self._layers(released, target)
                after = self._layers(bumped, target)
                # Every layer below the wheel's is reused.
                self.assertEqual(before[:-1], after[:-1])
                self.assertNotEqual(before[-1], after[-1])

    def test_account_ids_resolve_to_the_agent(self) -> None:
        checkout = support.planted_checkout(self.enterContext, self.addCleanup)
        with self.assertRaisesRegex(AssertionError, _TAKEN_UID):
            support.build_image(checkout, self.addCleanup, _TARGET, "base", *_TAKEN_IDS)
        shared = support.build_image(checkout, self.addCleanup, _TARGET, "runtime", *_SHARED_GID)
        ran = support.run(shared, *_SHELL, _IDENTITY_PROBE)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        expected = [str(support.AGENT_IDS[0]), *_SHARED_IDENTITY]
        self.assertEqual(ran.stdout.split(), expected, "the account keeps its name and home")

    def _bump(self, checkout: Path) -> None:
        """Move the version, as a release does, and change nothing else."""
        current = f'"{_version()}"'
        following = f'"{_version()}.post1"'
        for relative in _VERSION_FILES:
            path = checkout / relative
            moved = path.read_text(encoding=support.ENCODING).replace(current, following)
            path.write_text(moved, encoding=support.ENCODING)

    def _layers(self, checkout: Path, target: str) -> list[str]:
        image = support.build_image(checkout, self.addCleanup, _TARGET, target)
        inspected = support.docker("image", "inspect", "--format", _LAYERS_FORMAT, image)
        return json.loads(inspected.stdout)


if __name__ == "__main__":
    unittest.main()
