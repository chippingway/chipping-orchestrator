# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Synthetic build contexts for the root `Dockerfile`, and the Docker runs over them.

A context is a copy of the tracked tree planted with what a working checkout
carries beside it -- `.env` files and tokens, `.git`, virtual environments,
caches, build output, logs, backups, worktrees, agent state, a built wheel,
and an `analytics-db/data/` nobody may read -- every planted file holding `MARKER`,
which no tracked file contains. Every Docker call runs with the session's
Docker settings and nothing else, so no token the session exports can reach a
build or a container.

Sending a context needs a daemon with BuildKit. Building the images also
downloads the base image, the locked Python packages, and three agent CLI
releases, so those checks run only when `IMAGE_BUILD_TESTS=1` asks for them,
and skip with that reason otherwise.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
DOCKER = shutil.which("docker")
ENCODING = "utf-8"
MARKER = "planted-sentinel-7c2e94"
OPT_IN = "IMAGE_BUILD_TESTS"
CONTEXT_SKIP = "A Docker daemon with BuildKit is required to send the image's build context"
BUILD_SKIP = f"Building the images downloads releases: set {OPT_IN}=1, with a Docker daemon with BuildKit"
# How much of a failed command's output a failure quotes.
TAIL_CHARACTERS = 4000
# A cold build downloads every release; a warm one reuses the cache.
BUILD_TIMEOUT_SECONDS = 1800
# The account the images are built for: the session's own IDs, so a home it
# mounts stays its own, unless it runs as root, which the images refuse.
_DEFAULT_ID = 1000
AGENT_IDS = (os.getuid() or _DEFAULT_ID, os.getgid() or _DEFAULT_ID)
_ACCOUNT = (
    "--build-arg",
    f"AGENT_UID={AGENT_IDS[0]}",
    "--build-arg",
    f"AGENT_GID={AGENT_IDS[1]}",
)
_TEST_REPOSITORY = "chipping-orchestrator-test"
# A container on a read-only root, with a scratch directory to write in.
_READ_ONLY = ("--rm", "--read-only", "--tmpfs", "/tmp")

_PROBE_TIMEOUT_SECONDS = 60
_PROBES = (("version", "--format", "{{.Server.Version}}"), ("buildx", "version"))
# What the Docker CLI needs from the session to reach its daemon.
_DOCKER_SETTINGS = ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CONFIG", "DOCKER_CERT_PATH")
# What a working checkout carries beside its tracked files, inside the package
# directory as well as around it, none of which may reach the daemon.
_PLANTED = (
    ".env",
    ".env.local",
    "orchestrator/.env",
    "orchestrator/service/.env",
    "token",
    "orchestrator/service/token.txt",
    "orchestrator/service/token",
    ".git/config",
    ".venv/bin/python",
    "orchestrator/.venv/lib/site.py",
    "orchestrator/service/signing.pem",
    "orchestrator/cli.py.orig",
    "orchestrator/__pycache__/cli.cpython-312.pyc",
    "orchestrator/.pytest_cache/v/cache/nodeids",
    "orchestrator/runtime/notes.log",
    "orchestrator/build/lib/stale.py",
    "orchestrator/agents/dist/stale.py",
    "orchestrator/agents/scratch.py/inner.py",
    "orchestrator/workflow/stages/implementing/scratch.py/token",
    "orchestrator/workflow/stages/implementing/scratch.py/token.bak",
    "logs/orchestrator.log",
    "backups/analytics.dump",
    "dist/chipping_orchestrator-0.0.0-py3-none-any.whl",
    "wt-orchestrator/acme__api/issue-1/README.md",
    ".claude/settings.local.json",
    ".codex/auth.json",
)
_RUNTIME_DATA = "analytics-db/data"
_OWNER_ONLY = 0o700
_NO_ACCESS = 0


def docker(*arguments: str, timeout: int = BUILD_TIMEOUT_SECONDS) -> subprocess.CompletedProcess[str]:
    """Run the Docker CLI with the session's Docker settings alone."""
    kept = {name: os.environ[name] for name in _DOCKER_SETTINGS if name in os.environ}
    return subprocess.run(
        (DOCKER, *arguments), capture_output=True, text=True, check=False, timeout=timeout, env=kept,
    )


def docker_builds() -> bool:
    """Whether a daemon answers and the client builds with BuildKit, in time and without an error."""
    if DOCKER is None:
        return False
    try:
        answers = [docker(*probe, timeout=_PROBE_TIMEOUT_SECONDS) for probe in _PROBES]
    except subprocess.TimeoutExpired:
        return False
    return not any(answer.returncode for answer in answers)


def tracked() -> list[str]:
    """The files the index tracks, read without walking the working tree."""
    listed = subprocess.run(
        ("git", "ls-files", "-z", "--cached"),
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=_PROBE_TIMEOUT_SECONDS,
    ).stdout.split("\0")
    return [relative for relative in listed if relative and (ROOT / relative).is_file()]


def planted_checkout(enter: Callable, cleanup: Callable) -> Path:
    """A planted copy of the tracked tree in a directory `enter` opens; returns its root.

    `enter` and `cleanup` are a case's `enterContext` and `addCleanup`, or
    their class-level forms. The unreadable data directory is opened again
    before the copy is removed, so the removal can delete it.
    """
    checkout = Path(enter(TemporaryDirectory())) / "checkout"
    for relative in tracked():
        (checkout / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / relative, checkout / relative)
    for planted in (*_PLANTED, f"{_RUNTIME_DATA}/PG_VERSION"):
        (checkout / planted).parent.mkdir(parents=True, exist_ok=True)
        (checkout / planted).write_text(f"GITHUB_TOKEN={MARKER}\n", encoding=ENCODING)
    (checkout / _RUNTIME_DATA).chmod(_NO_ACCESS)
    cleanup((checkout / _RUNTIME_DATA).chmod, _OWNER_ONLY)
    return checkout


def build(context: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Build the `Dockerfile` at the root of `context`, passing no secret."""
    return docker("build", *arguments, str(context))


def build_image(context: Path, cleanup: Callable, *arguments: str) -> str:
    """Build `context` for the session's account under a tag of its own, removed by `cleanup`; returns the tag."""
    unique = uuid.uuid4().hex
    tag = f"{_TEST_REPOSITORY}:{unique}"
    built = build(context, "--tag", tag, *_ACCOUNT, *arguments)
    if built.returncode:
        raise AssertionError(built.stderr[-TAIL_CHARACTERS:])
    cleanup(docker, "image", "rm", "--force", tag)
    return tag


def run(
    image: str,
    *command: str,
    home: Path | None = None,
    root: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run `command` in `image` on a read-only root, with `home` as the account's home if given."""
    mounts = ("--volume", f"{home}:/home/agent") if home else ()
    user = ("--user", "0:0") if root else ()
    options = (*_READ_ONLY, *mounts, *user, "--entrypoint", command[0])
    return docker("run", *options, image, *command[1:])
