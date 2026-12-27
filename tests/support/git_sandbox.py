# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A bare remote on disk, the clone that seeds it, and a transport pointed at it.

Every git command here runs through `tests.support.git.run_git`, so the
repositories a test builds read none of the operator's configuration and
commit under one pinned identity.

The transport stands in for the token-bearing hops `branch_transport` makes.
Each method keeps the signature of the seam it is installed on; what changes
is that the remote is a bare repository on disk rather than a host a token
opens. It fetches and pushes through the remote the spec names, so a fetch
moves that remote's tracking refs the way a real one does: a fixture that
must leave a tracking ref where it is fetches from the remote by its path.
"""
from __future__ import annotations

import subprocess
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from orchestrator.git import ref_transport
from tests.support.git import run_git

BASE_BRANCH = "main"

# What the base branch's one commit carries unless a fixture names its own.
SEED_FILES = MappingProxyType({"README.md": "hello\n"})

_QUIET = "--quiet"


def seeded_remote(
    root: Path,
    *,
    clone: str = "work",
    seeded: Mapping[str, str] = SEED_FILES,
) -> tuple[Path, Path]:
    """Make `root/remote.git` and its clone `root/<clone>`; return both paths.

    The bare remote starts on `BASE_BRANCH`, and the clone commits `seeded`
    (path to text) as `initial` and pushes it there, so the remote's base
    branch and the clone's tracking ref both stand on that one commit.
    """
    remote = root / "remote.git"
    checkout = root / clone
    run_git("init", _QUIET, "--bare", "-b", BASE_BRANCH, str(remote), cwd=root)
    run_git("clone", _QUIET, str(remote), str(checkout), cwd=root)
    for relative_path, text in seeded.items():
        (checkout / relative_path).write_text(text)
    run_git("add", "-A", cwd=checkout)
    run_git("commit", _QUIET, "-m", "initial", cwd=checkout)
    run_git("push", _QUIET, "origin", BASE_BRANCH, cwd=checkout)
    return remote, checkout


def _answered(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    """Run git through `run_git` and answer as a transport seam does.

    A refusal is an answer rather than a failure: its exit status, stdout,
    and stderr come back as the process result the seam returns. An answer
    git accepted carries its stdout and no stderr.
    """
    command = ["git", *args]
    try:
        printed = run_git(*args, cwd=cwd)
    except subprocess.CalledProcessError as refused:
        return subprocess.CompletedProcess(command, refused.returncode, refused.stdout, refused.stderr)
    return subprocess.CompletedProcess(command, 0, printed, "")


class LocalTransport:
    """The token-bearing fetches, reads, and leased push, run on disk.

    Every push is recorded: `leases` holds each lease asked for, in order,
    and `branch`, `force_with_lease`, and `revision` what the last push
    asked, with an absent lease or revision as `""`.
    """

    def __init__(self) -> None:
        self.leases: list[str] = []
        self.branch = ""
        self.force_with_lease = ""
        self.revision = ""

    def fetch(self, spec, branch) -> subprocess.CompletedProcess:
        """`_authed_target_fetch`: fetch one branch into the spec's clone."""
        return _answered(
            "fetch", _QUIET, spec.remote_name, branch, cwd=spec.target_root,
        )

    def fetch_refspec(self, spec, refspec, *, cwd) -> subprocess.CompletedProcess:
        """`_authed_fetch`: fetch one refspec into the checkout at `cwd`."""
        return _answered("fetch", _QUIET, spec.remote_name, refspec, cwd=cwd)

    def tip(self, spec, worktree, branch) -> str:
        """`_remote_branch_tip`: what the remote says `branch` is at, else `""`.

        The third answer the real read gives -- `None` for a read that could
        not be taken -- is left to the test that wants one to patch in.
        """
        listed = run_git(
            "ls-remote", spec.remote_name, f"refs/heads/{branch}",
            cwd=spec.target_root,
        )
        first_line = listed.split("\n")[0].strip()
        return first_line.split()[0] if first_line else ""

    def read(self, spec, worktree, branch) -> ref_transport._RefRead:
        """`_remote_branch_read`: the same answer, in the record that owner returns."""
        return ref_transport._RefRead(sha=self.tip(spec, worktree, branch))

    def push(
        self, spec, worktree, branch, *, force_with_lease=None, revision=None,
    ) -> bool:
        """`_push_branch`: force `revision` (else HEAD) onto `branch`, leased.

        The lease is git's own `--force-with-lease`, so a remote that moved
        off `force_with_lease` refuses the push and this answers `False`.
        """
        self.branch = branch
        self.force_with_lease = force_with_lease or ""
        self.revision = revision or ""
        self.leases.append(self.force_with_lease)
        source = revision or "HEAD"
        pushed = _answered(
            "push",
            f"--force-with-lease=refs/heads/{branch}:{self.force_with_lease}",
            spec.remote_name,
            f"{source}:refs/heads/{branch}",
            cwd=worktree,
        )
        return pushed.returncode == 0
