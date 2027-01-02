# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The fuzz toolchain workflow's steps, run here as a hosted runner runs them.

GitHub runs the workflow and nothing in the tree does, so a check that wants a
step's behavior hands its script to bash in a directory of its own, with the
tools it calls replaced by stand-ins that record what they were asked.
"""
from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

from tests.repository import clusterfuzzlite_workflow_test_support as workflows

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = "fuzz-toolchain.yml"
DOCKERFILE = ".clusterfuzzlite/Dockerfile"
REQUIREMENTS = ".clusterfuzzlite/poetry-requirements.txt"
_ENCODING = "utf-8"


class Recipe(NamedTuple):
    """The tag a recipe's image is published under, and what its Dockerfile's `toolchain` stage stands on."""

    tag: str
    stage: str


def job(name: str) -> str:
    return workflows.jobs(workflows.workflow_text(WORKFLOW))[name]


def run_step(job_name: str, step: str, workspace: Path, **variables: str) -> subprocess.CompletedProcess[str]:
    """One step's script, run in `workspace` with its `tools/` ahead of the host's own."""
    steps = job(job_name)
    script = workflows.script(workflows.step(steps, step))
    host_tools = os.environ["PATH"]
    variables.update(PATH=f"{workspace}/tools:{host_tools}", HOME=str(workspace))
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script],
        cwd=workspace,
        env=variables,
        capture_output=True,
        text=True,
        check=False,
    )


def stand_in(workspace: Path, tool: str, text: str) -> None:
    """Put `text` in `workspace`'s `tools/` as the executable `tool`."""
    path = workspace / "tools" / tool
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding=_ENCODING)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def name_recipe(dockerfile: str, requirements: str) -> Recipe:
    """The recipe in `dockerfile` and `requirements`, as the workflow's own step names it."""
    with TemporaryDirectory() as scratch:
        workspace = Path(scratch)
        (workspace / DOCKERFILE).parent.mkdir()
        (workspace / DOCKERFILE).write_text(dockerfile, encoding=_ENCODING)
        (workspace / REQUIREMENTS).write_text(requirements, encoding=_ENCODING)
        outputs = workspace / "outputs"
        run_step("toolchain", "Name the recipe", workspace, GITHUB_OUTPUT=str(outputs)).check_returncode()
        lines = outputs.read_text(encoding=_ENCODING).splitlines()
    return Recipe(**dict(line.split("=", 1) for line in lines))
