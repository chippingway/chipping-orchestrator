# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Disposable analytics syncs, the stand-in Docker CLI their checks ask, and the runs over them.

A sync is a temporary root laid out as the runbook lays out a host: a stand-in
for the operator's home holding the settings file and the database's password
file under `~/.config/chipping-orchestrator/`, and the external state
directory whose logs leaf holds the orchestrator's logs directory, with its
analytics JSONL file, beside the sync's output. The sync's Compose file and
launcher are copied out of `docker/` into a checkout stand-in beside that
home, so the checkout the launcher keeps its output out of is the stand-in,
and no path lands in this checkout.

Each sync gets a Compose project and a database network name of its own, and
every Compose call runs with the session's Docker settings and nothing else,
so a setting the session exports cannot override the settings file.
Rendering needs the Compose CLI alone; so does the check, whose questions to
the daemon a stand-in Docker CLI answers.
"""
from __future__ import annotations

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
COMPOSE_FILE = DOCKER_DIR / "analytics-sync.yml"
LAUNCHER = DOCKER_DIR / "analytics-sync.sh"
ENV_EXAMPLE = DOCKER_DIR / "analytics-sync.env.example"
SERVICE = "sync"
COMPOSE_SKIP = "The Docker Compose CLI is required to render the analytics sync"
FLOCK_SKIP = "flock is required to run the analytics sync's launcher"
ENCODING = "utf-8"
TIMEOUT = 300
# The password the password file holds, which no rendering, report, or output
# may show.
PASSWORD = "sync-rehearsal-password-3f81"
DB_HOST = "analytics-db"
DB_NAME = "orchestrator_analytics"
DB_USER = "orchestrator"
PASSFILE_TARGET = "/run/secrets/analytics-db-pgpass"
# What the stand-in reports for the database's one container, its ID and its
# answer to the check's template.
DB_CONTAINER = "orchestrator-analytics-db"
DB_ANSWER = f"/{DB_CONTAINER}|{DB_HOST} {DB_CONTAINER} |5432/tcp "
BUSY = 75
# The image the settings name, which no host has.
ABSENT_IMAGE = "chipping-orchestrator-test:absent"
# The line libpq matches the service's connection against.
_PASSFILE_LINE = f"{DB_HOST}:5432:{DB_NAME}:{DB_USER}:{PASSWORD}\n"
_OWNER_ONLY = 0o600
_EXECUTABLE = 0o755
_SHORT = 12
_DOCKER = "docker"
_STATE = ".local/state/chipping-orchestrator"
_CONFIG = ".config/chipping-orchestrator"
# A Docker CLI that answers what the check asks the daemon from FAKE_*
# settings: the network's containers, what each answers to and the status the
# inspection exits with, and the image;
# records in FAKE_RECORD each one-off container Compose is asked to run,
# printing FAKE_SYNC_OUTPUT and exiting with FAKE_SYNC_STATUS in place of
# running it; and hands everything else to the real CLI.
_FAKE_DOCKER = r"""#!/bin/sh
case "$1 $2" in
    "network inspect")
        [ -z "$FAKE_NETWORK_MISSING" ] || exit 1
        for id in ${FAKE_CONTAINERS-db}; do echo "$id"; done
        exit 0 ;;
    "container inspect")
        printf '%s\n' "$FAKE_ANSWERS" | tr ';' '\n'
        exit "${FAKE_INSPECT_STATUS:-0}" ;;
    "image inspect")
        [ -z "$FAKE_IMAGE_MISSING" ] || exit 1
        echo "sha256:fake-image"; exit 0 ;;
esac
for argument; do
    [ "$argument" = run ] || continue
    printf '%s\n' "$*" >> "$FAKE_RECORD"
    [ -z "$FAKE_SYNC_OUTPUT" ] || printf '%s\n' "$FAKE_SYNC_OUTPUT"
    exit "${FAKE_SYNC_STATUS:-0}"
done
exec REAL "$@"
"""


@dataclass(frozen=True)
class Sync:
    """One disposable sync under a temporary root."""

    root: Path
    checkout: Path
    home: Path
    logs: Path
    settings_file: Path
    passfile: Path
    output: Path
    # What keeps this sync's Compose project and network apart from another's.
    token: str

    @classmethod
    def create(cls, case: unittest.TestCase) -> Sync:
        """A new sync whose root `case` removes."""
        # Resolved, as the launcher resolves the checkout it is copied into.
        root = Path(case.enterContext(TemporaryDirectory())).resolve()
        home = root / "operator"
        config, state_logs = home / _CONFIG, home / _STATE / "logs"
        sync = cls(
            root=root,
            checkout=root / "checkout",
            home=home,
            logs=state_logs / "agent",
            settings_file=config / "analytics-sync.env",
            passfile=config / "analytics-db.pgpass",
            output=state_logs / "analytics-sync.log",
            token=uuid.uuid4().hex[:_SHORT],
        )
        sync.plant()
        sync.write()
        return sync

    @property
    def defaults(self) -> dict[str, str]:
        """The settings the file holds before a case overrides any."""
        return {
            "COMPOSE_PROJECT_NAME": f"chipping-orchestrator-sync-test-{self.token}",
            "SYNC_IMAGE": ABSENT_IMAGE,
            "LOG_DIR": str(self.logs),
            "ANALYTICS_DB_NETWORK": f"chipping-sync-test-{self.token}",
            "ANALYTICS_DB_PASSFILE": str(self.passfile),
            "SYNC_OUTPUT": str(self.output),
        }

    def plant(self) -> None:
        """Lay the root out: the logs directory, the password file, and the copied sync files."""
        for directory in (self.logs, self.settings_file.parent, self.checkout / _DOCKER):
            directory.mkdir(parents=True, exist_ok=True)
        self.passfile.write_text(_PASSFILE_LINE, encoding=ENCODING)
        self.passfile.chmod(_OWNER_ONLY)
        for source in (COMPOSE_FILE, LAUNCHER):
            shutil.copy2(source, self.checkout / _DOCKER / source.name)

    def write(self, **overrides: str | None) -> Path:
        """Write the settings, `overrides` over the defaults, a None dropping one; returns the file."""
        lines = []
        for name, setting in (self.defaults | overrides).items():
            if setting is not None:
                lines.append(f"{name}={setting}\n")
        self.settings_file.write_text("".join(lines), encoding=ENCODING)
        return self.settings_file

    def compose(self, *arguments: str, **environment: str) -> subprocess.CompletedProcess[str]:
        """Run Compose on this sync's copy of the service with `environment` set."""
        command = (
            analytics.DOCKER, "compose", "--env-file", str(self.settings_file),
            "-f", str(self.checkout / _DOCKER / COMPOSE_FILE.name), *arguments,
        )
        return subprocess.run(
            command, capture_output=True, text=True, check=False, timeout=TIMEOUT,
            env=analytics.scrubbed(**environment),
        )

    def script(self, *arguments: str, **environment: str) -> subprocess.CompletedProcess[str]:
        """Run this sync's copy of the launcher on its settings file with `environment` set."""
        return subprocess.run(
            (str(self.checkout / _DOCKER / LAUNCHER.name), *arguments),
            capture_output=True, text=True, check=False, timeout=TIMEOUT, stdin=subprocess.DEVNULL,
            env=analytics.scrubbed(SYNC_ENV=str(self.settings_file), **environment),
        )


def require_compose() -> None:
    """Skip unless the Compose CLI answers."""
    if not analytics.docker_answers("compose", "version"):
        raise unittest.SkipTest(COMPOSE_SKIP)


def fake_docker(enter: Callable) -> str:
    """A PATH that finds the stand-in Docker CLI, in a directory `enter` removes, ahead of the session's.

    `enter` is a case's `enterContext`.
    """
    directory = Path(enter(TemporaryDirectory()))
    fake = directory / _DOCKER
    fake.write_text(_FAKE_DOCKER.replace("REAL", str(analytics.DOCKER)), encoding=ENCODING)
    fake.chmod(_EXECUTABLE)
    return f"{directory}{os.pathsep}{os.environ['PATH']}"
