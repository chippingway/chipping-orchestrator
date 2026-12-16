# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What the root `Dockerfile` declares, and the context it is built from.

The declarations are held as text: the base image pinned by digest to a
Python CI tests; the builder's Poetry and export plugin at the versions CI and
the release procedure pin, installed from hashed requirements; the hashed
export installed into the dedicated environment ahead of the wheel, which
joins it without resolving anything; each agent CLI pinned to one release with
a digest for both architectures it is published for; and both images run by a
non-root account, from stages that carry no build tooling: the runtime image
through the installed console script, the agent image through the entry point
that starts the console script once the CLIs it runs are signed in.

`Dockerfile.dockerignore` is held as text too: past the top-level files, it
lets the package in one level at a time, leaving out every name at a level
that does not end in `.py` and then letting that level's tracked directories
back in by name, so its patterns are exactly the ones the tracked tree calls
for. What it lets through is asked of Docker itself where a daemon with
BuildKit answers: a planted copy of the tracked tree whose root `Dockerfile`
copies its whole context out is built, so the ignore file beside it applies,
and exactly the allowlisted tracked files arrive. A context that walked into
the unreadable data directory fails the build instead. `test_image_builds.py`
builds the images themselves.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

from tests.repository import image_test_support as support

_DOCKERFILE = "Dockerfile"
_CI = ".github/workflows/ci.yml"
_SCAN = ".github/workflows/vulnerability-scan.yml"
_BUILDER_REQUIREMENTS = "docker/poetry-requirements.txt"
_EXPORT = "/usr/local/share/chipping-orchestrator/requirements.txt"
_ENTRYPOINT = 'ENTRYPOINT ["/opt/chipping-orchestrator/bin/chipping-orchestrator"]'
_AGENT_ENTRYPOINT = 'ENTRYPOINT ["/usr/local/lib/chipping-orchestrator/entrypoint.sh"]'
_ROOT_REFUSAL = "must not be 0"
_ACCOUNT = "USER ${AGENT_UID}:${AGENT_GID}"
_PYTHON_BASE = "${PYTHON_IMAGE}"
_BASE_STAGE = "base"
_AGENT_STAGE = "agent"
_RUNTIME_STAGE = "runtime"
_WHEEL = "source=/dist/wheel,target=/tmp/wheel"
_LAST_TOOL = "COPY --from=antigravity /opt/antigravity/ /opt/antigravity/"
_ENVIRONMENT = "COPY --from=dependencies /opt/chipping-orchestrator/ /opt/chipping-orchestrator/"
# Each image's final command, by its target.
_COMMANDS = ((_RUNTIME_STAGE, 'CMD ["--help"]'), (_AGENT_STAGE, 'CMD ["run"]'))
# What the builder reads, as `Dockerfile.dockerignore` lets it back in.
_AGENT_FILES = ("docker/claude-managed-settings.json", "docker/codex-managed-config.toml", "docker/entrypoint.sh")
_START_CHECKS = "docker/start_checks.py"
_CONTEXT_FILES = (
    *_AGENT_FILES, _BUILDER_REQUIREMENTS, _START_CHECKS, "LICENSE", "README.md", "poetry.lock", "poetry.toml",
    "pyproject.toml",
)
_CONTEXT_DIRECTORY = "orchestrator/"
_IGNORE_FILE = "Dockerfile.dockerignore"
_PACKAGED = re.compile(_CONTEXT_DIRECTORY)
_TOP_LEVEL = (
    "*",
    *(f"!{agent_file}" for agent_file in _AGENT_FILES),
    f"!{_BUILDER_REQUIREMENTS}",
    f"!{_START_CHECKS}",
    "!LICENSE",
    "!README.md",
    "!poetry.lock",
    "!poetry.toml",
    "!pyproject.toml",
    "!orchestrator",
)
# Every name that does not end in `.py`, as patterns that cannot tell a
# directory from a file.
_NON_MODULES = ("*[^y]", "*[^p]y", "*[^.]py", "y", "py")
# Hidden names, then whatever sits in a directory named like a module, then
# the templates the package ships.
_HIDDEN_AND_TEMPLATES = (
    "orchestrator/**/.*",
    "orchestrator/**/*.py/*",
    "!orchestrator/service/.env.example",
    "!orchestrator/service/.env.example.advanced",
)
# The tooling the builder installs, which the workflows pin too.
_TOOLS = frozenset(("poetry", "poetry-plugin-export"))
_TOOLING_INSTALL = "--require-hashes -r /opt/poetry-requirements.txt"
# Each CLI's release argument, its digest arguments' prefix and pattern, and the
# stage that fetches it with the matching checksum tool.
_CLI_RELEASES = ("CODEX_VERSION", "CLAUDE_CODE_VERSION", "ANTIGRAVITY_VERSION")
_SHA256 = "^[0-9a-f]{64}$"
_CLI_DIGESTS = (
    ("CODEX_SHA256", _SHA256),
    ("CLAUDE_CODE_SHA256", _SHA256),
    ("ANTIGRAVITY_SHA512", "^[0-9a-f]{128}$"),
)
_CLI_STAGES = (("codex", "sha256sum"), ("claude-code", "sha256sum"), ("antigravity", "sha512sum"))
_ARCHITECTURES = ("AMD64", "ARM64")
_RELEASE = r"^\d+\.\d+\.\d+$"

# Each stage's instructions by name.
_Stages = dict[str, list[str]]

_COMMENT = re.compile(r"(?m)^[ \t]*#.*\n")
_CONTINUATION = re.compile(r"\\\n\s*")
_STAGE = re.compile(r"^FROM \S+ AS (?P<name>\S+)$")
_PINNED = re.compile(r"(?P<name>[\w.-]+)==(?P<version>[^\s;]+)(?: ;(?:(?! --).)+)?(?: --hash=sha256:[0-9a-f]{64})+")
_PINNED_PYTHON = re.compile(r"python:(?P<python>3\.\d+)-slim-\w+@sha256:[0-9a-f]{64}")
_TESTED_PYTHONS = re.compile(r"python-version: \[([^]]+)\]")
_WORKFLOW_TOOL = re.compile(r'"(poetry|poetry-plugin-export)==([^"]+)"')
# Copying the whole context, or `.git`, or the development wrapper into a stage.
_WHOLE_CONTEXT = re.compile(r"(?m)^(?:COPY \. |ADD )|(?:^| )\.git(?: |$)|run\.sh")


def _read(relative: str) -> str:
    return (support.ROOT / relative).read_text(encoding=support.ENCODING)


def _stages() -> _Stages:
    """Each stage's instructions by name, its `FROM` first and continuations joined; the global ones under ``""``."""
    uncommented = _CONTINUATION.sub(" ", _COMMENT.sub("", _read(_DOCKERFILE)))
    stages: _Stages = {"": []}
    current = stages[""]
    for line in filter(None, map(str.strip, uncommented.splitlines())):
        stage = _STAGE.match(line)
        if stage:
            current = stages.setdefault(stage.group("name"), [])
        current.append(" ".join(line.split()))
    return stages


def _argument(name: str) -> str:
    """The default the `Dockerfile` gives a global build argument."""
    declared = f"ARG {name}="
    preamble = _stages()[""]
    return next(line.removeprefix(declared) for line in preamble if line.startswith(declared))


def _lineage(stages: _Stages, name: str) -> list[str]:
    """The stages a stage is built on, nearest first, down to an image no stage names."""
    bases = [name]
    while bases[-1] in stages:
        declaration = stages[bases[-1]][0]
        bases.append(declaration.split()[1])
    return bases[1:]


class ImageDeclarationTest(unittest.TestCase):
    def test_images_build_on_the_pinned_python_alone(self) -> None:
        stages = _stages()
        self.assertEqual(list(stages)[-1], _AGENT_STAGE, "the default target is the last stage")
        self.assertEqual(_lineage(stages, _RUNTIME_STAGE), ["dependencies", _BASE_STAGE, _PYTHON_BASE])
        self.assertEqual(_lineage(stages, _AGENT_STAGE), [_BASE_STAGE, _PYTHON_BASE])
        base = _PINNED_PYTHON.fullmatch(_argument("PYTHON_IMAGE"))
        self.assertIsNotNone(base, "the base image is pinned by digest")
        tested = _TESTED_PYTHONS.search(_read(_CI)).group(1)
        self.assertIn(f'"{base.group("python")}"', tested, "the base Python is one CI tests")

    def test_builder_tooling_follows_workflow_pins(self) -> None:
        entries = _CONTINUATION.sub(" ", _read(_BUILDER_REQUIREMENTS)).splitlines()
        pins = [_PINNED.fullmatch(" ".join(entry.split())) for entry in entries]
        self.assertTrue(all(pins), "every builder requirement is pinned with its hashes")
        workflows = set(_WORKFLOW_TOOL.findall(_read(_CI) + _read(_SCAN)))
        self.assertEqual({name for name, _ in workflows}, _TOOLS)
        self.assertLessEqual(workflows, {pin.groups() for pin in pins}, "the builder installs the pinned tools")

    def test_export_installs_before_the_wheel(self) -> None:
        stages = _stages()
        builder = stages["builder"]
        self.assertIn(f"COPY {_BUILDER_REQUIREMENTS} /opt/poetry-requirements.txt", builder)
        self.assertIn(_TOOLING_INSTALL, " ".join(builder))
        exported = [line for line in builder if "poetry export" in line]
        self.assertEqual(len(exported), 1)
        self.assertIn("export --only main", exported[0])
        self.assertNotIn("--without-hashes", exported[0])
        install = next(line for line in stages["dependencies"] if "pip install" in line)
        self.assertIn(f"--require-hashes --only-binary :all: -r {_EXPORT}", install)
        self.assertEqual(" ".join(stages[_RUNTIME_STAGE]).count(_WHEEL), 1)

    def test_agent_installs_the_wheel_above_the_tools(self) -> None:
        stages = _stages()
        wheel = next(line for line in stages[_RUNTIME_STAGE] if _WHEEL in line)
        self.assertIn("--no-deps --no-index /tmp/wheel/*.whl", wheel)
        agent = stages[_AGENT_STAGE]
        self.assertIn(wheel, agent, "both images install the wheel the same way")
        environment = agent.index(_ENVIRONMENT)
        self.assertLess(agent.index(_LAST_TOOL), environment, "the tools sit below the environment")
        self.assertLess(environment, agent.index(wheel))

    def test_each_cli_pinned_for_both_architectures(self) -> None:
        for release in _CLI_RELEASES:
            self.assertRegex(_argument(release), _RELEASE)
        for digest, pattern in _CLI_DIGESTS:
            for architecture in _ARCHITECTURES:
                pinned = _argument(f"{digest}_{architecture}")
                self.assertRegex(pinned, pattern)
        self.assertRegex(_argument("ANTIGRAVITY_BUILD"), r"^\d+$")

    def test_each_cli_download_is_checked(self) -> None:
        stages = _stages()
        for stage, checksum in _CLI_STAGES:
            with self.subTest(stage=stage):
                fetch = " ".join(stages[stage])
                self.assertIn(f"{checksum} --check --strict", fetch)
                self.assertIn('*) echo "', fetch, "any other architecture stops the build")

    def test_images_run_the_script_unprivileged(self) -> None:
        stages = _stages()
        self.assertNotIn("0", {_argument("AGENT_UID"), _argument("AGENT_GID")})
        self.assertIn(_ENTRYPOINT, stages[_BASE_STAGE])
        self.assertIn(_AGENT_ENTRYPOINT, stages[_AGENT_STAGE])
        self.assertIn(_ROOT_REFUSAL, " ".join(stages[_BASE_STAGE]))
        for target, command in _COMMANDS:
            with self.subTest(target=target):
                self.assertIn(command, stages[target])
                users = [line for line in stages[target] if line.startswith("USER ")]
                self.assertEqual(users[-1], _ACCOUNT)
        everything = [line for instructions in stages.values() for line in instructions]
        self.assertIsNone(_WHOLE_CONTEXT.search("\n".join(everything)), "no stage copies more than it names")


class ImageContextTest(unittest.TestCase):
    def test_allowlist_enters_tracked_directories(self) -> None:
        packaged = [PurePosixPath(relative) for relative in filter(_PACKAGED.match, support.tracked())]
        directories = {parent for path in packaged for parent in path.parents[:-1]}
        depths = sorted({len(path.parts) for path in packaged})
        levels = [pattern for depth in depths for pattern in self._level(depth, directories)]
        self.assertEqual(self._ignore_patterns(), [*_TOP_LEVEL, *levels, *_HIDDEN_AND_TEMPLATES])

    @unittest.skipUnless(support.DOCKER, support.CONTEXT_SKIP)
    def test_context_carries_the_build_alone(self) -> None:
        if not support.docker_builds():
            self.skipTest(support.CONTEXT_SKIP)
        checkout = support.planted_checkout(self.enterContext, self.addCleanup)
        received = Path(self.enterContext(TemporaryDirectory())) / "received"
        # Replacing the copied `Dockerfile` keeps the ignore file beside it in force.
        (checkout / _DOCKERFILE).write_text("FROM scratch\nCOPY . /\n", encoding=support.ENCODING)
        built = support.build(checkout, "--quiet", "--output", f"type=local,dest={received}")
        self.assertEqual(built.returncode, 0, built.stderr[-support.TAIL_CHARACTERS:])
        arrived = sorted(
            path.relative_to(received).as_posix() for path in received.rglob("*") if path.is_file()
        )
        expected = [
            relative for relative in support.tracked()
            if relative in _CONTEXT_FILES or relative.startswith(_CONTEXT_DIRECTORY)
        ]
        self.assertEqual(arrived, sorted(expected))

    def _level(self, depth: int, directories: set[PurePosixPath]) -> list[str]:
        """One level of the package: every name that is no module left out, then its tracked directories let in."""
        prefix = _CONTEXT_DIRECTORY + "*/" * (depth - 2)
        inside = [directory for directory in directories if len(directory.parts) == depth]
        entered = sorted(f"!{directory}" for directory in inside)
        return [*(prefix + name for name in _NON_MODULES), *entered]

    def _ignore_patterns(self) -> list[str]:
        lines = _read(_IGNORE_FILE).splitlines()
        return [line for line in lines if line and not line.startswith("#")]


if __name__ == "__main__":
    unittest.main()
