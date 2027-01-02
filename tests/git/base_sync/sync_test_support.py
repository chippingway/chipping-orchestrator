# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Git doubles and the collaborator patch table the base-sync tests share."""

from __future__ import annotations

import contextlib
import subprocess
from types import MappingProxyType
from unittest.mock import MagicMock, patch

from orchestrator.git import branch_transport, commands
from orchestrator.git.base_sync import pre_pr
from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.publication import probes as publication_probes
from orchestrator.git.verification import status as _worktree_status
from orchestrator.git.worktrees import evidence, models as _worktree_models, paths
from orchestrator.workflow.engine import base_refresh


def _git_result(
    *,
    returncode: int = 0,
    stdout: str = "",
    stderr: str = "",
) -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(
        args=["git"],
        returncode=returncode,
        stdout=stdout,
        stderr=stderr,
    )


# How the refresh asks git for the lag, told apart from the `--left-right`
# comparison that opens with the same command.
_COMMIT_COUNT = ("rev-list", "--count")

# How a checkout's own head is asked for, by every owner that reads one.
_CHECKOUT_HEAD = ("rev-parse", "--verify", "HEAD")

# Keyword alias -> the one module attribute the alias replaces. Every base-sync
# owner reads its collaborators off the owning module, so each alias has a
# single home and patching an aggregate hub would intercept nothing.
_BASE_SYNC_TARGETS = MappingProxyType(
    {
        "dirty": (_worktree_status, "_worktree_dirty_files"),
        "rebase": (pre_pr, "_rebase_base_into_worktree"),
        "push": (branch_transport, "_push_branch"),
        "proved": (_measurement_commits, "_prove_candidate_commit"),
        "git": (commands, "_git"),
        "hardened": (commands, "_git_hardened"),
        "fetch": (branch_transport, "_authed_fetch"),
        "ahead_behind": (publication_probes, "_branch_divergence"),
        "remote_read": (branch_transport, "_remote_branch_read"),
        "target_fetch": (branch_transport, "_authed_target_fetch"),
        "worktrees_root": (paths, "_repo_worktrees_root"),
        "sync": (base_refresh, "_sync_worktree_with_base"),
        "identity": (evidence, "_checkout_identity"),
    }
)


class _LaggingGit:
    """The hardened runner with `lag` answering a commit count and `hardened` every other command.

    With no `hardened`, every other command reaches the runner already installed.
    """

    def __init__(self, lag, hardened=None) -> None:
        self._lag = lag
        self._hardened = hardened or commands._git_hardened

    def __call__(self, *command, **options):
        runner = self._lag if command[:2] == _COMMIT_COUNT else self._hardened
        return runner(*command, **options)


class _HeadGit:
    """The hardened runner with `head` naming the commit a checkout stands on and `hardened` every other command.

    `head` is asked with the checkout. With no `hardened`, every other command
    reaches the runner already installed.
    """

    def __init__(self, head, hardened=None) -> None:
        self._head = head
        self._hardened = hardened or commands._git_hardened

    def __call__(self, *command, **options):
        if command == _CHECKOUT_HEAD:
            return _git_result(stdout=self._head(options["cwd"]))
        return self._hardened(*command, **options)


@contextlib.contextmanager
def _patch_base_sync(**mocks):
    """Patch the base-sync collaborators named by keyword alias for the
    block. Aliases resolve to the module that reads them via
    `_BASE_SYNC_TARGETS`; each value is the object installed in its place.
    Only the named collaborators are patched, save the checkout's ownership
    read, which answers CONFIRMED unless a case names `identity`: the
    checkout these cases sync is no real worktree at a layout path and the
    git under it is faked, so its answer is stated rather than read.

    `lag` and `head_sha` name a command rather than an attribute: the count of
    commits the checkout is behind its base, and the commit it stands on, each
    read through the hardened runner every other command keeps."""
    mocks.setdefault("identity", MagicMock(return_value=_worktree_models.ProbeAnswer.CONFIRMED))
    for alias, runner in (("lag", _LaggingGit), ("head_sha", _HeadGit)):
        if alias in mocks:
            mocks["hardened"] = runner(mocks.pop(alias), mocks.get("hardened"))
    with contextlib.ExitStack() as stack:
        for alias, mock in mocks.items():
            stack.enter_context(patch.object(*_BASE_SYNC_TARGETS[alias], mock))
        yield


def _diverged(ahead: int, behind: int, *, tip: str = "remote-sha"):
    """One divergence reading, as the probe answers it.

    The counts and the head they were taken against travel together, so a
    case that seeds counts is seeding a claim about one commit -- and one
    that seeds none is seeding a reading that never happened, which is what
    `readable=False` says and what no caller may act on.
    """
    return publication_probes._BranchDivergence(
        tip=tip, ahead=ahead, behind=behind, readable=True,
    )
