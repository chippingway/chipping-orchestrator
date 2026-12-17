# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The agent service's Compose file as Compose renders it, and the host-side check of its settings.

Rendered from a disposable deployment's settings, the service runs as the
image's account under an init, restarts unless stopped, waits out the
orchestrator's shutdown grace, and has a read-only root, no capability, no
new privileges, Docker's default seccomp profile, and private IPC and cgroup
namespaces. It renders no key beyond those: none joining a host namespace,
and no device, published port, or added capability. It mounts the external home volume,
which Compose never deletes, and the project directory and logs leaf at their
own paths, neither created when missing, and nothing else; the one other
writable filesystem it configures is a bounded, executable /tmp. It joins one bridge with a fixed
interface name, fixed subnets, and no traffic between its containers. Every
setting reaches the field it names, the settings example lists every setting
the file reads with the file's own default, and a deployment missing the
project directory, the logs leaf, or the home volume renders nothing.

The check in docker/deployment.sh passes a disposable deployment, reporting
the space on each writable location, the home volume's own storage among
them, and refuses, naming what is wrong, settings that would hand the
container more of the host: a relative, unnormalized, or missing directory, a
project directory and logs leaf that overlap each other, the container's
home, the host's root, or the external state directory anywhere but its logs
leaf, and either of them holding the host's home, the settings file, Docker's
data root, or the home volume's storage, as well as a home volume that does
not exist. What it
asks the daemon is answered by a stand-in Docker CLI, so these checks need
the Compose CLI alone.
"""
from __future__ import annotations

import functools
import json
import operator
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import MappingProxyType

from tests.repository import analytics_db_test_support as analytics, deployment_test_support as support

_CONFIG = "config"
_RENDER = (_CONFIG, "--format", "json")
_VOLUMES = "volumes"
_SOURCE = "source"
_TARGET = "target"
_NAME = "name"
_PROJECT_DIR = "PROJECT_DIR"
_LOG_DIR = "LOG_DIR"
_HOME_VOLUME = "AGENT_HOME_VOLUME"
_COMPOSE_PROJECT = "COMPOSE_PROJECT_NAME"
_REQUIRED = (_PROJECT_DIR, _LOG_DIR, _HOME_VOLUME)
_AGENT = ("services", support.SERVICE)
_NETWORK = ("networks", "agent")
_SUBNETS = (*_NETWORK, "ipam", _CONFIG)
_BRIDGE_NAME = (*_NETWORK, "driver_opts", "com.docker.network.bridge.name")
_HOME_VOLUME_NAME = (_VOLUMES, "agent-home", _NAME)
# Every key the service renders, so that one handing the container more of
# the host has to be added here to pass.
_SERVICE_KEYS = (
    "cap_drop", "cgroup", "command", "cpus", "entrypoint", "environment", "image", "init", "ipc", "logging",
    "mem_limit", "memswap_limit", "networks", "pids_limit", "pull_policy", "read_only", "restart", "security_opt",
    "stop_grace_period", "stop_signal", "tmpfs", "user", _VOLUMES, "working_dir",
)
_CONTAINED = (
    ("user", "agent"),
    ("init", True),
    ("restart", "unless-stopped"),
    ("stop_signal", "SIGTERM"),
    ("read_only", True),
    ("cap_drop", ["ALL"]),
    ("security_opt", ["no-new-privileges:true", "seccomp=builtin"]),
    ("ipc", "private"),
    ("cgroup", "private"),
    ("pull_policy", "never"),
    ("tmpfs", ["/tmp:size=2g,mode=1777,exec"]),
    ("environment", {"TMPDIR": "/tmp", "XDG_CACHE_HOME": "/home/agent/.cache"}),
    ("networks", {"agent": None}),
)
_ICC = ("com.docker.network.bridge.enable_icc", "false")
_EXTERNAL = ("external", True)
_HOME_MOUNT = MappingProxyType({"type": "volume", _SOURCE: "agent-home", _TARGET: support.HOME_TARGET})
_SWIFT = "{root}/swift"
_SWIFT_LOGS = "{root}/swift-logs"
_SWIFT_CACHE = "{root}/swift/.cache"
# 3 GiB, in the bytes Compose renders it as.
_MEMORY = "3g"
_MEMORY_BYTES = "3221225472"
# A setting changed from its default, where it lands in the rendering, and
# what it renders as there. `{root}` is the deployment's root.
_SETTINGS_REACH = (
    ("AGENT_IMAGE", "example/agent:swift", (*_AGENT, "image"), "example/agent:swift"),
    ("AGENT_CPUS", "2.5", (*_AGENT, "cpus"), 2.5),
    ("AGENT_MEMORY", _MEMORY, (*_AGENT, "mem_limit"), _MEMORY_BYTES),
    ("AGENT_MEMORY", _MEMORY, (*_AGENT, "memswap_limit"), _MEMORY_BYTES),
    ("AGENT_PIDS", "512", (*_AGENT, "pids_limit"), 512),
    ("TMP_SIZE", "512m", (*_AGENT, "tmpfs", 0), "/tmp:size=512m,mode=1777,exec"),
    ("CACHE_DIR", _SWIFT_CACHE, (*_AGENT, "environment", "XDG_CACHE_HOME"), _SWIFT_CACHE),
    ("STOP_GRACE_PERIOD", "90s", (*_AGENT, "stop_grace_period"), "1m30s"),
    ("LOG_MAX_SIZE", "5m", (*_AGENT, "logging", "options", "max-size"), "5m"),
    ("LOG_MAX_FILES", "3", (*_AGENT, "logging", "options", "max-file"), "3"),
    (_PROJECT_DIR, _SWIFT, (*_AGENT, "working_dir"), _SWIFT),
    (_PROJECT_DIR, _SWIFT, (*_AGENT, _VOLUMES, 1, _TARGET), _SWIFT),
    (_LOG_DIR, _SWIFT_LOGS, (*_AGENT, _VOLUMES, 2, _SOURCE), _SWIFT_LOGS),
    (_LOG_DIR, _SWIFT_LOGS, (*_AGENT, _VOLUMES, 2, _TARGET), _SWIFT_LOGS),
    (_HOME_VOLUME, "swift-home", _HOME_VOLUME_NAME, "swift-home"),
    (_COMPOSE_PROJECT, "swift-target", (_NAME,), "swift-target"),
    ("AGENT_BRIDGE", "orch-swift0", _BRIDGE_NAME, "orch-swift0"),
    ("AGENT_IPV6", "true", (*_NETWORK, "enable_ipv6"), True),
    ("AGENT_SUBNET", "198.18.200.0/24", (*_SUBNETS, 0, "subnet"), "198.18.200.0/24"),
    ("AGENT_SUBNET_V6", "fd12:3456:789a::/64", (*_SUBNETS, 1, "subnet"), "fd12:3456:789a::/64"),
)
# A Docker CLI that answers what the check asks the daemon from FAKE_*
# settings and hands everything else to the real CLI.
_FAKE_DOCKER = """#!/bin/sh
case "$1 $2" in
    "info --format") echo "${FAKE_DOCKER_ROOT:-/var/lib/docker}"; exit 0 ;;
    "volume inspect")
        [ -z "$FAKE_VOLUME_MISSING" ] || exit 1
        case "$4" in
            *Mountpoint*) echo "${FAKE_VOLUME_MOUNTPOINT:-/var/lib/docker/volumes/home/_data}" ;;
            *Driver*) echo "${FAKE_VOLUME_DRIVER:-local}" ;;
            *) echo "$FAKE_VOLUME_DEVICE" ;;
        esac
        exit 0 ;;
esac
exec REAL "$@"
"""
_EXECUTABLE = 0o755
_REFUSED = 1
_USAGE = 2
_USAGE_LINE = "usage: deployment.sh check"
_PASSES = "deployment: {settings} passes the check."
_REPORTED = ("deployment: PROJECT_DIR {project}: ", "deployment: LOG_DIR {logs}: ")
_STORAGE = "{root}/storage"
_DEVICE = "FAKE_VOLUME_DEVICE"
# Where the daemon says the home volume keeps its files, and the report's line
# on it, with `{volume}` the volume.
_VOLUME_REPORTS = (
    ({"FAKE_DOCKER_ROOT": _STORAGE}, "deployment: the home volume {volume}, in Docker's data root, {root}/storage: "),
    ({_DEVICE: _STORAGE}, "deployment: the home volume {volume}, bound to {root}/storage: "),
    (
        {_DEVICE: "/dev/vg0/home", "FAKE_VOLUME_DRIVER": "local"},
        "deployment: the home volume {volume}, driver local, device /dev/vg0/home, is on storage the check",
    ),
    ({"FAKE_VOLUME_DRIVER": "nfs"}, "deployment: the home volume {volume}, driver nfs, device none, is on storage"),
)
_STATE_DIR = "{home}/.local/state/chipping-orchestrator"
# Settings and daemon answers the check is given, with `{root}`, `{home}`,
# `{project}`, and `{logs}` the deployment's, and what its refusal says.
_REFUSALS = (
    ({_PROJECT_DIR: "projects"}, {}, ('PROJECT_DIR is "projects", not an absolute path.',)),
    ({_PROJECT_DIR: "{project}/"}, {}, ("not a normalized path",)),
    ({_PROJECT_DIR: "{root}/missing"}, {}, ("{root}/missing is not an existing directory",)),
    ({_LOG_DIR: "{project}/logs"}, {}, ("PROJECT_DIR {project} and LOG_DIR {project}/logs overlap.",)),
    ({_PROJECT_DIR: "{root}"}, {}, ("holds the host home, {home}.", "holds the settings file")),
    ({_LOG_DIR: "{home}/.config/chipping-orchestrator"}, {}, ("LOG_DIR {home}/.config/chipping-orchestrator holds",)),
    ({_LOG_DIR: _STATE_DIR}, {}, ("LOG_DIR {home}/.local/state/chipping-orchestrator overlaps",)),
    ({_PROJECT_DIR: f"{_STATE_DIR}/postgres"}, {}, ("holds the analytics database and backups beside its logs leaf.",)),
    ({_PROJECT_DIR: "/"}, {}, ("is the host's root directory.", "overlaps /home/agent, the container's home.")),
    ({}, {"FAKE_DOCKER_ROOT": "{project}/docker"}, ("holds Docker's data root, {project}/docker.",)),
    ({}, {"FAKE_VOLUME_MOUNTPOINT": "{project}/volumes/home/_data"}, ("holds the home volume",)),
    ({}, {_DEVICE: "{logs}/home"}, ("holds the storage of the home volume",)),
    ({}, {_DEVICE: "{home}"}, ("the home volume's storage {home} holds the host home, {home}.",)),
    ({}, {_DEVICE: "{root}"}, ("the home volume's storage {root} holds PROJECT_DIR {project}.",)),
    ({}, {_DEVICE: "{root}/link/.."}, ("the home volume's storage is {root}/link/.., not a normalized path",)),
    ({}, {"FAKE_VOLUME_MISSING": "1"}, ("does not exist; provision it with docker/bootstrap.sh volume.",)),
)
_ABSENT = "absent.env"
# What the script is asked, with `{absent}` a missing file, and its status and refusal.
_INVOCATIONS = (
    ((), {}, _USAGE, _USAGE_LINE),
    (("probe",), {}, _USAGE, _USAGE_LINE),
    (("probe", "{absent}"), {}, _REFUSED, "the plan {absent} is not a readable file."),
    (("check",), {"DEPLOYMENT_ENV": "{absent}"}, _REFUSED, "{absent} is not a readable settings file."),
)


def _at(rendered: dict, path: tuple) -> object:
    return functools.reduce(operator.getitem, path, rendered)


def _example() -> dict[str, str]:
    """The settings example's assignments."""
    assigned = {}
    for line in support.ENV_EXAMPLE.read_text(encoding=support.ENCODING).splitlines():
        name, equals, setting = line.partition("=")
        if equals and not name.startswith("#"):
            assigned[name] = setting
    return assigned


def _bind(path: str) -> dict:
    """A bind of `path` at its own path, which Compose does not create."""
    return {"type": "bind", _SOURCE: path, _TARGET: path, "bind": {"create_host_path": False}}


def _defaults(declared: dict) -> dict[str, str]:
    """The defaults of the settings `config --variables` declares optional."""
    defaults = {}
    for name, entry in declared.items():
        if not entry["Required"]:
            defaults[name] = entry["DefaultValue"]
    return defaults


@unittest.skipUnless(analytics.DOCKER, support.COMPOSE_SKIP)
class _ComposeCase(unittest.TestCase):
    def setUp(self) -> None:
        if not analytics.docker_answers("compose", "version"):
            self.skipTest(support.COMPOSE_SKIP)
        self.deployment = support.Deployment.create(self)

    def render(self, **overrides: str | None) -> dict:
        self.deployment.write(**overrides)
        rendered = self.deployment.compose(*_RENDER)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        return json.loads(rendered.stdout)

    def fill(self, template: str) -> str:
        """`template` with the deployment's paths in it."""
        deployment = self.deployment
        return template.format(
            root=deployment.root, home=deployment.home, project=deployment.project, logs=deployment.logs,
            settings=deployment.settings_file, absent=deployment.root / _ABSENT,
            volume=deployment.defaults[_HOME_VOLUME],
        )

    def directories(self) -> tuple[str, str]:
        """The deployment's project directory and logs leaf."""
        return str(self.deployment.project), str(self.deployment.logs)

    def filled(self, templates: dict[str, str]) -> dict[str, str]:
        """Each of `templates` with the deployment's paths in it."""
        return {name: self.fill(template) for name, template in templates.items()}

    def render_changed(self) -> dict:
        """Render with every setting of `_SETTINGS_REACH` changed, its directories made."""
        changed = {name: self.fill(setting) for name, setting, _, _ in _SETTINGS_REACH}
        Path(changed[_PROJECT_DIR]).mkdir()
        Path(changed[_LOG_DIR]).mkdir()
        return self.render(**changed)


class AgentServiceRenderTest(_ComposeCase):
    def test_default_render_is_contained(self) -> None:
        rendered = self.render()
        parts = self.service_parts(rendered) + self.deployment_parts(rendered)
        for part, observed, expected in parts:
            with self.subTest(part=part):
                self.assertEqual(observed, expected)

    def service_parts(self, rendered: dict) -> list[tuple[str, object, object]]:
        """Each part of the rendered service the checks hold: its name, what rendered, and what it should be."""
        service = _at(rendered, _AGENT)
        controls = [(key, service.get(key)) for key, _ in _CONTAINED]
        mounts = [_HOME_MOUNT, *map(_bind, self.directories())]
        return [
            ("service keys", sorted(service), sorted(_SERVICE_KEYS)),
            ("controls", controls, list(_CONTAINED)),
            ("mounts", service[_VOLUMES], mounts),
            ("working directory", service["working_dir"], self.directories()[0]),
        ]

    def deployment_parts(self, rendered: dict) -> list[tuple[str, object, object]]:
        """The same for the names and the bridge the deployment's settings give it."""
        defaults = self.deployment.defaults
        network = _at(rendered, _NETWORK)
        home = dict(((_NAME, defaults[_HOME_VOLUME]), _EXTERNAL))
        options = dict(((_BRIDGE_NAME[-1], defaults["AGENT_BRIDGE"]), _ICC))
        subnets = [subnet["subnet"] for subnet in network["ipam"][_CONFIG]]
        return [
            ("project name", rendered[_NAME], defaults[_COMPOSE_PROJECT]),
            ("home volume", rendered[_VOLUMES]["agent-home"], home),
            ("bridge", (network["driver"], network["enable_ipv6"]), ("bridge", False)),
            ("bridge options", network["driver_opts"], options),
            ("subnets", subnets, [defaults["AGENT_SUBNET"], defaults["AGENT_SUBNET_V6"]]),
        ]

    def test_every_setting_reaches_the_service(self) -> None:
        rendered = self.render_changed()
        for name, _, path, expected in _SETTINGS_REACH:
            with self.subTest(setting=name, path=path):
                wanted = self.fill(expected) if isinstance(expected, str) else expected
                self.assertEqual(_at(rendered, path), wanted)

    def test_example_lists_each_setting_and_default(self) -> None:
        listed = self.deployment.compose(_CONFIG, "--variables", "--format", "json")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        declared = json.loads(listed.stdout)
        example = _example()
        self.assertEqual(sorted(example), sorted((*declared, _COMPOSE_PROJECT)))
        defaults = _defaults(declared)
        self.assertEqual({name: example[name] for name in defaults}, defaults)
        required = set(declared).difference(defaults)
        self.assertEqual(sorted(required), sorted(_REQUIRED))

    def test_example_renders(self) -> None:
        compose_file = str(support.DOCKER_DIR / "compose.yml")
        command = (analytics.DOCKER, "compose", "--env-file", str(support.ENV_EXAMPLE), "-f", compose_file)
        rendered = subprocess.run(
            (*command, _CONFIG, "--quiet"), capture_output=True, text=True, check=False,
            timeout=support.TIMEOUT, env=analytics.scrubbed(),
        )
        self.assertEqual(rendered.returncode, 0, rendered.stderr)

    def test_missing_required_setting_renders_nothing(self) -> None:
        for name in _REQUIRED:
            with self.subTest(setting=name):
                self.deployment.write(**{name: None})
                rendered = self.deployment.compose(*_RENDER)
                self.assertNotEqual(rendered.returncode, 0)
                self.assertIn(name, rendered.stderr)


class DeploymentCheckTest(_ComposeCase):
    def setUp(self) -> None:
        super().setUp()
        directory = Path(self.enterContext(TemporaryDirectory()))
        fake = directory / "docker"
        script = _FAKE_DOCKER.replace("REAL", str(analytics.DOCKER))
        fake.write_text(script, encoding=support.ENCODING)
        fake.chmod(_EXECUTABLE)
        self.path = f"{directory}{os.pathsep}{os.environ['PATH']}"

    def run_script(self, *arguments: str, **settings: str) -> subprocess.CompletedProcess[str]:
        """Run the script as the operator whose home the deployment's stand-in is, `settings` filled in."""
        given = self.filled(settings)
        given.setdefault("HOME", str(self.deployment.home))
        filled = map(self.fill, arguments)
        return self.deployment.script(*filled, PATH=self.path, **given)

    def test_disposable_deployment_passes(self) -> None:
        (self.deployment.root / "storage").mkdir()
        for answers, volume_line in _VOLUME_REPORTS:
            with self.subTest(answers=answers):
                checked = self.run_script("check", **answers)
                self.assertEqual(checked.returncode, 0, checked.stderr)
                last = checked.stdout.splitlines()[-1]
                self.assertEqual(last, self.fill(_PASSES))
                for reported in (*_REPORTED, volume_line):
                    self.assertIn(self.fill(reported), checked.stdout)

    def test_settings_widening_the_mounts_are_refused(self) -> None:
        (self.deployment.project / "logs").mkdir()
        (self.deployment.root / "link").symlink_to(self.deployment.settings_file.parent, target_is_directory=True)
        for settings, answers, phrases in _REFUSALS:
            with self.subTest(settings=settings, answers=answers):
                self.deployment.write(**self.filled(settings))
                checked = self.run_script("check", **answers)
                self.assertEqual(checked.returncode, _REFUSED, checked.stdout)
                unsaid = [phrase for phrase in map(self.fill, phrases) if phrase not in checked.stderr]
                self.assertEqual(unsaid, [], checked.stderr)

    def test_unusable_invocations_are_refused(self) -> None:
        for arguments, settings, status, said in _INVOCATIONS:
            with self.subTest(arguments=arguments):
                ran = self.run_script(*arguments, **settings)
                self.assertEqual(ran.returncode, status, ran.stderr)
                self.assertIn(self.fill(said), ran.stderr)


if __name__ == "__main__":
    unittest.main()
