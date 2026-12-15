# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Disposable copies of `analytics-db/` and the Docker runs over them.

Every check works on a copy of the tracked Compose file, schema, environment
example, and migration script under a temporary directory, never on the
checkout's own `analytics-db/` or the operator's service: each Compose project
gets an override naming a container of its own, publishing at most one
loopback port chosen here, and never restarting. Compose and the script run
with a scrubbed environment, so a session's own `POSTGRES_*` settings cannot
reach them. A data directory the database initialized belongs to the
container's `postgres` user, so it is emptied through a container of the same
image. The image is never pulled: without it locally, or without an answering
daemon, the checks that start a container skip.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import uuid
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

ANALYTICS_DB = Path(__file__).resolve().parents[2] / "analytics-db"
DOCKER = shutil.which("docker")
IMAGE = "postgres:16"
PASSWORD = "storage-rehearsal-password"
TIMEOUT = 180
COMPOSE_SKIP = "Docker Compose CLI is required to render the analytics service"
DAEMON_SKIP = f"a Docker daemon with {IMAGE} already pulled is required to start the analytics service"

_COPIED = ("compose.yml", ".env.example", "init", "storage-migration.sh")
_SCRATCH = "/scratch"
_PROBE_TIMEOUT = 30
_NAME_DIGITS = 12
_LOOPBACK = "127.0.0.1"
# What the Docker CLI needs from the session to reach its daemon.
_DOCKER_SETTINGS = ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "DOCKER_CERT_PATH")
# Empties the mounted directory, then hands the directory itself back: the
# image's entrypoint takes it for its `postgres` user as well as what it wrote.
_EMPTY = 'find "$1" -mindepth 1 -delete && chown "$2" "$1"'


def docker_answers(*probe: str) -> bool:
    """Whether the Docker CLI answers `probe`, in time and without an error."""
    if DOCKER is None:
        return False
    try:
        answer = subprocess.run(
            (DOCKER, *probe), capture_output=True, check=False, timeout=_PROBE_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return False
    return answer.returncode == 0


def scrubbed(**settings: str) -> dict[str, str]:
    """The session's Docker settings and `settings`, and nothing else."""
    kept = {name: os.environ[name] for name in _DOCKER_SETTINGS if name in os.environ}
    return {**kept, **settings}


def copy_analytics_db(checkout: Path) -> Path:
    """Copy the tracked service files into `checkout/analytics-db` and return it."""
    copy = checkout / "analytics-db"
    copy.mkdir(parents=True)
    for name in _COPIED:
        source = ANALYTICS_DB / name
        if source.is_dir():
            shutil.copytree(source, copy / name)
        else:
            shutil.copy2(source, copy / name)
    return copy


def free_ports(count: int) -> tuple[int, ...]:
    """`count` distinct loopback ports nothing listens on right now."""
    with ExitStack() as held:
        probes = [held.enter_context(socket.socket()) for _ in range(count)]
        for bound in probes:
            bound.bind((_LOOPBACK, 0))
        return tuple(listener.getsockname()[1] for listener in probes)


def empty_through_container(directory: Path) -> None:
    """Remove what a database container wrote under `directory`, and hand the directory back."""
    owner = f"{os.getuid()}:{os.getgid()}"
    subprocess.run(
        (
            DOCKER, "run", "--rm", "--pull", "never", "--network", "none",
            "--mount", f"type=bind,source={directory},target={_SCRATCH}",
            IMAGE, "sh", "-c", _EMPTY, "empty", _SCRATCH, owner,
        ),
        capture_output=True, check=True, timeout=TIMEOUT,
    )


@dataclass(frozen=True)
class ComposeProject:
    """One Compose project over a copied `analytics-db/`, under a name of its own."""

    analytics_db: Path
    name: str

    @classmethod
    def create(cls, analytics_db: Path, port: int | None = None) -> ComposeProject:
        """Write the override that keeps this project off the operator's names and ports."""
        token = uuid.uuid4().hex[:_NAME_DIGITS]
        project = cls(analytics_db, f"chipping-storage-test-{token}")
        published = f'!override ["{_LOOPBACK}:{port}:5432"]' if port else "!reset []"
        project.override.write_text(
            "services:\n"
            "  analytics-db:\n"
            f"    container_name: {project.name}\n"
            '    restart: "no"\n'
            f"    ports: {published}\n",
            encoding="utf-8",
        )
        return project

    @property
    def override(self) -> Path:
        return self.analytics_db.parent / f"{self.name}.override.yml"

    def compose(self, data_dir: str, *arguments: str, **settings: str) -> subprocess.CompletedProcess[str]:
        """Run `docker compose` on this project with `data_dir` as its data directory."""
        files = (
            "-f", str(self.analytics_db / "compose.yml"),
            "-f", str(self.override),
        )
        return subprocess.run(
            (DOCKER, "compose", "--env-file", os.devnull, "-p", self.name, *files, *arguments),
            capture_output=True, text=True, check=False, timeout=TIMEOUT,
            env=scrubbed(POSTGRES_DATA_DIR=data_dir, POSTGRES_PASSWORD=PASSWORD, **settings),
        )

    def down(self) -> None:
        self.compose(os.devnull, "down")


def run_script(analytics_db: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run the copied migration script with `arguments`."""
    return subprocess.run(
        (str(analytics_db / "storage-migration.sh"), *arguments),
        capture_output=True, text=True, check=False, timeout=TIMEOUT, env=scrubbed(),
    )
