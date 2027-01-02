# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Fetching one issue branch, and reading the heads the checkout and the remote then stand on.

A fetch or a resolve that failed is kept apart from one that answered with no
commit. What a caller does where a head could not be read is the caller's own.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import branch_transport, commands


@dataclass(frozen=True)
class _HeadReading:
    """One head, or why git would not name it.

    `sha` is the commit, None where the fetch or the resolve behind the reading
    failed, and "" where neither did and no commit was named. `error` is what the
    failed command reported, stripped, which may itself be empty. `fetched` is
    False only where that command was the fetch.
    """

    sha: str | None
    error: str = ""
    fetched: bool = True


def _tracking_ref(spec: _config_models.RepoSpec, branch: str) -> str:
    """The ref in the checkout's store that the fetch of `branch` updates."""
    return f"refs/remotes/{spec.remote_name}/{branch}"


def _checkout_head_past_the_fetch(
    spec: _config_models.RepoSpec, worktree: Path, branch: str,
) -> _HeadReading:
    """Fetch `branch` into its tracking ref, and read the head of the checkout behind it.

    A fetch that failed answers for the reading (`_HeadReading.fetched`), with no
    head read over it. The refspec is spelled out, so a single-branch clone updates
    the tracking ref rather than `FETCH_HEAD` alone.
    """
    fetched = branch_transport._authed_fetch(
        spec, f"+refs/heads/{branch}:{_tracking_ref(spec, branch)}", cwd=worktree,
    )
    if fetched.returncode != 0:
        return _HeadReading(sha=None, error=_reported(fetched), fetched=False)
    return _resolved(worktree, "--verify", "HEAD")


def _fetched_remote_head(
    spec: _config_models.RepoSpec, worktree: Path, branch: str,
) -> _HeadReading:
    """The commit `branch`'s tracking ref names, which is the remote's head as of the last fetch that landed."""
    return _resolved(worktree, _tracking_ref(spec, branch))


def _resolved(worktree: Path, *revision: str) -> _HeadReading:
    """What `rev-parse` answers in `worktree` for `revision`, its flags included."""
    resolved = commands._git_hardened("rev-parse", *revision, cwd=worktree)
    if resolved.returncode != 0:
        return _HeadReading(sha=None, error=_reported(resolved))
    return _HeadReading(sha=(resolved.stdout or "").strip())


def _reported(failed: subprocess.CompletedProcess) -> str:
    """What a command that failed wrote to stderr, stripped."""
    return (failed.stderr or "").strip()
