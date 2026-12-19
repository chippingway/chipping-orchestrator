# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Disposable deployments of the agent service, and the Docker runs over them.

A deployment is a temporary root laid out as the runbook lays out a host: a
stand-in for the operator's home holding an SSH key, the settings file under
`~/.config/chipping-orchestrator/`, and the external state directory with its
logs leaf beside a database directory and backups; a sibling checkout under
`~/git`; and a dedicated project directory outside that home. Every file
outside the project directory and the logs leaf holds `SENTINEL`, which no
container may read. The deployment files are copied out of `docker/` into the
root, so a path Compose resolves relative to them lands there and never in
this checkout.

Each deployment gets a Compose project, a bridge, subnets, and a home volume
name of its own, so no check reaches an operator's deployment, and every
Compose call runs with the session's Docker settings and nothing else, so a
setting the session exports cannot override the settings file.

Rendering needs the Compose CLI alone. Starting the service needs a daemon and
the agent image, which building downloads, so those checks run only with
`IMAGE_BUILD_TESTS=1`, as the image checks do.
"""
from __future__ import annotations

import ipaddress
import os
import shutil
import subprocess
import unittest
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.repository import analytics_db_test_support as analytics, image_test_support as images

DOCKER_DIR = images.ROOT / "docker"
ENV_EXAMPLE = DOCKER_DIR / "deployment.env.example"
POLICY = DOCKER_DIR / "outbound-policy.nft"
PROBES = DOCKER_DIR / "reachability.py"
PLAN_EXAMPLE = DOCKER_DIR / "reachability.plan.example"
SERVICE = "agent"
SENTINEL = "deployment-sentinel-5d71c0"
COMPOSE_SKIP = "The Docker Compose CLI is required to render the agent service"
TIMEOUT = 300
ENCODING = "utf-8"
AGENT_IDS = images.AGENT_IDS
HOME_TARGET = "/home/agent"
# The agent image with what the fixtures add: a C toolchain for the compiled
# project, and nftables and iproute2 for the network fixture's router.
FIXTURE_DOCKERFILE = """ARG AGENT_IMAGE
FROM ${AGENT_IMAGE}
USER root
RUN apt-get update && apt-get install -y --no-install-recommends gcc iproute2 libc6-dev make nftables \\
    && rm -rf /var/lib/apt/lists/*
USER agent
"""

_DOCKER = "docker"
_EXECUTABLE = 0o755
# A Docker CLI that answers what the check asks the daemon from FAKE_*
# settings; with FAKE_RECORD set, records in that file each one-off container,
# Compose's included, and each start it is asked for, and the Compose file a
# start reads from its input, in place of running them; and hands everything
# else to the real CLI.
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
    "image inspect")
        [ -z "$FAKE_IMAGE_MISSING" ] || exit 1
        echo "sha256:fake-image fake-revision"; exit 0 ;;
esac
if [ -n "$FAKE_RECORD" ]; then
    [ "$1" != run ] || { printf '%s\n' "$*" >> "$FAKE_RECORD"; exit 0; }
    for argument; do
        [ "$argument" = up ] || [ "$argument" = run ] || continue
        printf '%s\n' "$*" >> "$FAKE_RECORD"
        case " $* " in *" -f - "*) cat >> "$FAKE_RECORD" ;; esac
        exit 0
    done
fi
exec REAL "$@"
"""
_SESSION_DOCKER_CONFIG = str(Path.home() / ".docker")
_COPIED = ("compose.yml", "deployment.sh", "reachability.py")
# The repository a deployment polls, its clone and the worktree root under the
# project directory, and its token file, outside every mount, under the
# operator's home stand-in.
REPOSITORY = "acme/api"
CLONE = "api"
WORKTREES = "wt-orchestrator"
TOKEN_FILE = ".config/acme/api/token"
FAKE_TOKEN = "synthetic-token-acme"
_STATE = ".local/state/chipping-orchestrator"
# Files outside the two mounted directories, under the operator's home
# stand-in, that the container must never read.
_OUTSIDE = (
    ".ssh/id_ed25519",
    f"{_STATE}/postgres/PG_VERSION",
    f"{_STATE}/backups/analytics.dump",
    "git/sibling/.env",
)
# Subnets for a deployment's bridge: an IPv4 /24 of the benchmarking range,
# which no real network routes, and a /64 of a random unique-local prefix.
_BENCHMARKING = ipaddress.ip_network("198.18.0.0/15")
_UNIQUE_LOCAL = int(ipaddress.ip_address("fd00::"))
_GLOBAL_ID_BYTES = 5
_GLOBAL_ID_SHIFT = 80
_SUBNET_PREFIX = 24
_LINK_PREFIX = 64
_SHORT = 12
_BRIDGE_TOKEN = 8


def _unique_subnets(token: uuid.UUID) -> tuple[str, str]:
    """An IPv4 /24 of the benchmarking range and a unique-local IPv6 /64, picked by `token`."""
    subnets = list(_BENCHMARKING.subnets(new_prefix=_SUBNET_PREFIX))
    ipv4 = subnets[token.int % len(subnets)]
    global_id = int.from_bytes(token.bytes[:_GLOBAL_ID_BYTES]) << _GLOBAL_ID_SHIFT
    ipv6 = ipaddress.IPv6Network((_UNIQUE_LOCAL | global_id, _LINK_PREFIX))
    return str(ipv4), str(ipv6)


def _unique_settings(project: Path, logs: Path, home: Path) -> dict[str, str]:
    """Settings naming a project, a home volume, a bridge, and subnets of their own, polling as `_polling_settings`."""
    token = uuid.uuid4()
    short = token.hex[:_SHORT]
    bridge = token.hex[:_BRIDGE_TOKEN]
    ipv4, ipv6 = _unique_subnets(token)
    return {
        "COMPOSE_PROJECT_NAME": f"chipping-orchestrator-test-{short}",
        "AGENT_IMAGE": "chipping-orchestrator-test:absent",
        "AGENT_HOME_VOLUME": f"chipping-orchestrator-test-home-{token.hex}",
        "PROJECT_DIR": str(project),
        "LOG_DIR": str(logs),
        "AGENT_BRIDGE": f"orct{bridge}",
        "AGENT_SUBNET": ipv4,
        "AGENT_SUBNET_V6": ipv6,
        **_polling_settings(project, home),
    }


def _polling_settings(project: Path, home: Path) -> dict[str, str]:
    """Settings polling one repository, its clone and the worktree root under `project`, its token file in `home`."""
    clone = project / CLONE
    return {
        "REPOS": f"{REPOSITORY}|{clone}|main",
        "WORKTREES_DIR": str(project / WORKTREES),
        "ALLOWED_ISSUE_AUTHORS": "operator-login",
        "GITHUB_TOKEN_FILES": f"{REPOSITORY}={home}/{TOKEN_FILE}",
    }


@dataclass(frozen=True)
class Deployment:
    """One disposable deployment under a temporary root."""

    root: Path
    home: Path
    project: Path
    logs: Path
    settings_file: Path
    defaults: dict[str, str]

    @classmethod
    def create(cls, case: unittest.TestCase, *, started: bool = False) -> Deployment:
        """A new deployment; one `started` is taken down, and its volume removed, with `case`."""
        root = Path(case.enterContext(TemporaryDirectory()))
        home = root / "operator"
        project, logs = root / "projects", home / _STATE / "logs"
        deployment = cls(
            root, home, project, logs, home / ".config" / "chipping-orchestrator" / "deployment.env",
            _unique_settings(project, logs, home),
        )
        deployment.plant()
        deployment.write()
        if started:
            case.addCleanup(images.docker, "volume", "rm", "--force", deployment.defaults["AGENT_HOME_VOLUME"])
            case.addCleanup(deployment.compose, "down", "--remove-orphans")
        return deployment

    def plant(self) -> None:
        """Lay the root out, the sentinels, the clone, the token file, and the copied deployment files included."""
        token = self.home / TOKEN_FILE
        polled = (self.project / CLONE, self.project / WORKTREES, token.parent)
        for directory in (*polled, self.logs, self.settings_file.parent, self.root / _DOCKER):
            directory.mkdir(parents=True, exist_ok=True)
        token.write_text(f"{FAKE_TOKEN}\n", encoding=ENCODING)
        for relative in _OUTSIDE:
            (self.home / relative).parent.mkdir(parents=True, exist_ok=True)
            (self.home / relative).write_text(f"{SENTINEL}\n", encoding=ENCODING)
        for name in _COPIED:
            shutil.copy2(DOCKER_DIR / name, self.root / _DOCKER / name)

    def write(self, **overrides: str | None) -> Path:
        """Write the settings, `overrides` over the defaults, a None dropping one; returns the file."""
        lines = [f"# {SENTINEL}"]
        for name, setting in {**self.defaults, **overrides}.items():
            if setting is not None:
                lines.append(f"{name}={setting}")
        lines.append("")
        self.settings_file.write_text("\n".join(lines), encoding=ENCODING)
        return self.settings_file

    def compose(
        self, *arguments: str, files: tuple[Path, ...] = (), **environment: str,
    ) -> subprocess.CompletedProcess[str]:
        """Run Compose on this deployment's copy of the service, with `files` layered over it and `environment` set."""
        command = [analytics.DOCKER, "compose", "--env-file", str(self.settings_file)]
        for layer in (self.root / _DOCKER / "compose.yml", *files):
            command.extend(("-f", str(layer)))
        return subprocess.run(
            (*command, *arguments), capture_output=True, text=True, check=False, timeout=TIMEOUT,
            env=analytics.scrubbed(**environment),
        )

    def provision(self, image: str, **settings: str) -> None:
        """Settle on `image` and `settings`; provision the home volume with docker/bootstrap.sh, as the runbook does."""
        self.defaults.update(AGENT_IMAGE=image, **settings)
        self.write()
        volume = self.defaults["AGENT_HOME_VOLUME"]
        provisioned = subprocess.run(
            (str(DOCKER_DIR / "bootstrap.sh"), "volume"), capture_output=True, text=True, check=False,
            timeout=TIMEOUT, env=analytics.scrubbed(AGENT_IMAGE=image, AGENT_HOME_VOLUME=volume),
        )
        if provisioned.returncode:
            raise AssertionError(provisioned.stderr)

    def one_off(self, *arguments: str, files: tuple[Path, ...] = ()) -> subprocess.CompletedProcess[str]:
        """Run a one-off container of the service, removed on exit, with `files` layered over it."""
        return self.compose("run", "--rm", "--no-deps", "-T", *arguments, files=files)

    def script(self, *arguments: str, **environment: str) -> subprocess.CompletedProcess[str]:
        """Run this deployment's copy of `docker/deployment.sh` on its settings file."""
        settings = {"DEPLOYMENT_ENV": str(self.settings_file), **environment}
        if "HOME" in environment:
            # The Docker CLI finds its contexts and plugins under the session's home.
            settings.setdefault("DOCKER_CONFIG", os.environ.get("DOCKER_CONFIG") or _SESSION_DOCKER_CONFIG)
        command = (str(self.root / _DOCKER / "deployment.sh"), *arguments)
        scrubbed = analytics.scrubbed(**settings)
        return subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=TIMEOUT, env=scrubbed,
            stdin=subprocess.DEVNULL,
        )


def fake_docker(enter: Callable) -> str:
    """A PATH that finds a stand-in Docker CLI, in a directory `enter` removes, ahead of the session's.

    `enter` is a case's `enterContext`. The stand-in answers the check's
    questions of the daemon itself and hands every Compose rendering to the
    real CLI, so the script's checks need the Compose CLI alone.
    """
    directory = Path(enter(TemporaryDirectory()))
    fake = directory / _DOCKER
    fake.write_text(_FAKE_DOCKER.replace("REAL", str(analytics.DOCKER)), encoding=ENCODING)
    fake.chmod(_EXECUTABLE)
    return f"{directory}{os.pathsep}{os.environ['PATH']}"


def built_images(enter: Callable, cleanup: Callable) -> tuple[str, str]:
    """The agent image, built from a planted checkout, and the fixture image over it, removed by `cleanup`.

    `enter` and `cleanup` are a case's class-level `enterClassContext` and
    `addClassCleanup`. Without `IMAGE_BUILD_TESTS=1` and a daemon that builds,
    the case is skipped with that reason.
    """
    if os.environ.get(images.OPT_IN) != "1" or not images.docker_builds():
        raise unittest.SkipTest(images.BUILD_SKIP)
    agent = images.build_image(images.planted_checkout(enter, cleanup), cleanup)
    context = Path(enter(TemporaryDirectory()))
    (context / "Dockerfile").write_text(FIXTURE_DOCKERFILE, encoding=ENCODING)
    return agent, images.build_image(context, cleanup, "--build-arg", f"AGENT_IMAGE={agent}")
