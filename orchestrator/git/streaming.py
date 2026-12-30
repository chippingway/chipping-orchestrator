# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Hardened git execution for an answer this process may not hold whole.

The request goes in on stdin and stdout is handed to a consumer a chunk at a
time, never assembled. The argv prefix and the environment are read off
`commands` rather than copied; why, and what the other hardened forms are for,
is in `docs/architecture.md#hardened-local-git-gitcommands_git_hardened`.
"""
from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Callable, Mapping
from functools import partial
from pathlib import Path

from orchestrator.git import commands

# How much of a streamed answer is held at once. Large enough that reading a
# whole contribution's content is not a syscall per line, small enough that the
# size of what is being read decides nothing about this process's memory.
_CHUNK = 65536


def _git_hardened_streamed(
    *args: str,
    cwd: Path,
    stdin_bytes: bytes,
    consume: Callable[[bytes], object],
    env_extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """`commands._git_hardened_bytes` for output too big to hold, in pieces.

    stdout is passed to `consume` a chunk at a time, so what this holds of it
    is one chunk however much an agent committed.

    Both of the child's other streams are files rather than pipes: stderr for
    the reason in the section the module docstring links, and stdin so git reads its
    whole request without this process having to interleave writing that with
    reading the answer.

    The result is a `CompletedProcess` carrying the exit status and what git
    wrote to stderr, as bytes, with no `stdout`.
    """
    argv = [*commands._HARDENED_GIT_PREFIX, *args]
    with tempfile.TemporaryFile() as asked, tempfile.TemporaryFile() as said:
        asked.write(stdin_bytes)
        asked.seek(0)
        with subprocess.Popen(
            argv,
            cwd=str(cwd),
            stdin=asked,
            stdout=subprocess.PIPE,
            stderr=said,
            env=commands._hardened_env(env_extra),
        ) as streaming:
            _drain(streaming.stdout, consume)
            status = streaming.wait()
        said.seek(0)
        return subprocess.CompletedProcess(
            args=argv, returncode=status, stderr=said.read(),
        )


def _drain(stream, consume: Callable[[bytes], object]) -> None:
    """Hand a child's output to `consume` a chunk at a time, to exhaustion.

    The chunk bounds what is held, not what is read.
    """
    for chunk in iter(partial(stream.read, _CHUNK), b""):
        consume(chunk)
