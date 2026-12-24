# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The line and the answer every token-bearing site refuses with.

One admission on the credential owner refuses each token-bearing operation
before any token-bearing git runs, and what it refuses with is still each
site's own: the operation a missing token is logged as blocking, the line
naming the checkout whose config could redirect the call, and what the caller
is handed back -- a failed fetch, a detail, a None, or a False. Each site is
pinned here with what ran before its refusal: nothing at all without a token,
and the config probe of its own checkout alone over a hijackable one, with no
askpass session opened for either.
"""

from __future__ import annotations

import subprocess
import unittest
from collections.abc import Callable
from functools import partial
from typing import NamedTuple
from unittest.mock import MagicMock, patch

from orchestrator import config
from orchestrator.git import branch_transport, credentials, ref_discovery, ref_transport
from tests.git.token_transport_test_support import (
    FAKE_TOKEN,
    REPOSITORY_SLUG,
    SUBPROCESS_RUN,
    TOKEN_RESOLVER,
    WORKTREE,
    _spec,
)

PLUMBING_LOG = "orchestrator.git_plumbing"

# What the config probe prints for a checkout carrying a local proxy, and the
# tail of the line a refusal over it is logged with.
PROXY_HIT = "http.proxy http://evil.example:8080\n"
HIJACKED = ".git/config has transport-hijacking config: http.proxy http://evil.example:8080"

PROBE = ("git", "config", "--get-regexp")

NO_TOKEN = "GITHUB_TOKEN missing"
UNSAFE_WORKTREE = "unsafe transport config in worktree .git/config"
UNSAFE_TARGET_ROOT = "unsafe transport config in target_root .git/config"

WORKTREE_PATH = "/tmp/orchestrator-test-worktree"
TARGET_ROOT_PATH = "/tmp/orchestrator-test-target-root"

BRANCH = "orchestrator/issue-5"
REF = "refs/orchestrator/late-split/issue-41/cycle-3/gen-1"
SHA = "87b2bc94b03a1729ef8b8145836d0959f433600e"
PATTERN = "refs/heads/orchestrator/*"
REFSPEC = "+refs/heads/main:refs/remotes/origin/main"


class _Site(NamedTuple):
    """One token-bearing operation and what each of its refusals says."""

    call: Callable
    blocked: str
    refused: str
    probed: str
    without_token: object
    over_hijack: object


def _failed_fetch(stderr: str) -> tuple:
    """A refused fetch as `_answered` reads one: a failed `git fetch`."""
    return (["git", "fetch"], 1, "", stderr)


def _answered(answer):
    """What a site handed back, with a completed process read as its fields."""
    if isinstance(answer, subprocess.CompletedProcess):
        return (answer.args, answer.returncode, answer.stdout, answer.stderr)
    return answer


def _spawned(called) -> tuple:
    """One spawned git process as the command it opened with and where it ran."""
    argv = called.args[0]
    return tuple(argv[:len(PROBE)]), called.kwargs["cwd"]


_SITES = (
    _Site(
        partial(branch_transport._authed_fetch, refspec=REFSPEC, cwd=WORKTREE),
        "fetch",
        f"refusing to fetch into {WORKTREE_PATH}: worktree",
        WORKTREE_PATH,
        _failed_fetch(NO_TOKEN),
        _failed_fetch(UNSAFE_WORKTREE),
    ),
    _Site(
        partial(branch_transport._authed_target_fetch, branch="main"),
        "fetch",
        f"refusing to fetch into {TARGET_ROOT_PATH}: target_root",
        TARGET_ROOT_PATH,
        _failed_fetch(NO_TOKEN),
        _failed_fetch(UNSAFE_TARGET_ROOT),
    ),
    _Site(
        partial(branch_transport._remote_branch_read, worktree=WORKTREE, branch=BRANCH),
        "read the remote branch tip",
        f"refusing to read {BRANCH} from the remote: worktree",
        WORKTREE_PATH,
        ref_transport._RefRead(detail=NO_TOKEN),
        ref_transport._RefRead(detail=UNSAFE_WORKTREE),
    ),
    _Site(
        partial(branch_transport._push_branch, worktree=WORKTREE, branch=BRANCH),
        "push",
        f"refusing to push {BRANCH}: worktree",
        WORKTREE_PATH,
        False,
        False,
    ),
    _Site(
        partial(ref_transport._remote_ref_sha, worktree=WORKTREE, ref=REF),
        "read the remote ref",
        f"refusing to read {REF} from the remote: worktree",
        WORKTREE_PATH,
        None,
        None,
    ),
    _Site(
        partial(ref_transport._push_ref, worktree=WORKTREE, ref=REF, revision=SHA, expected=""),
        f"push {REF}",
        f"refusing to push {REF}: worktree",
        WORKTREE_PATH,
        False,
        False,
    ),
    _Site(
        partial(ref_transport._delete_remote_ref, worktree=WORKTREE, ref=REF, expected=SHA),
        f"delete {REF}",
        f"refusing to delete {REF}: worktree",
        WORKTREE_PATH,
        False,
        False,
    ),
    _Site(
        partial(ref_discovery._remote_ref_names, worktree=WORKTREE, pattern=PATTERN),
        "list the remote refs",
        f"refusing to list {PATTERN} from the remote: worktree",
        WORKTREE_PATH,
        None,
        None,
    ),
)


class SiteRefusalTest(unittest.TestCase):
    """Each site refuses with its own line and answer, and sends nothing."""

    def test_a_missing_token_reads_no_checkout(self) -> None:
        for site in _SITES:
            with self.subTest(site=site.refused):
                answered, logged, spawned = self._refused(site, token="", probe=None)

                self.assertEqual(answered, site.without_token)
                self.assertEqual(
                    logged, [f"GITHUB_TOKEN missing for {REPOSITORY_SLUG}; cannot {site.blocked}"],
                )
                self.assertEqual(spawned, [])

    def test_a_hijacking_config_runs_its_probe_alone(self) -> None:
        hijacking = MagicMock(returncode=0, stdout=PROXY_HIT, stderr="")
        for site in _SITES:
            with self.subTest(site=site.refused):
                answered, logged, spawned = self._refused(site, token=FAKE_TOKEN, probe=hijacking)

                self.assertEqual(answered, site.over_hijack)
                self.assertEqual(logged, [f"{site.refused} {HIJACKED}"])
                self.assertEqual(spawned, [(PROBE, site.probed)])

    def _refused(self, site: _Site, *, token: str, probe: MagicMock | None):
        """Drive `site` with `token` resolved and `probe` as every git answer.

        What it hands back, the lines it logs, and every git process it spawned.
        """
        run = MagicMock(return_value=probe)
        opened = MagicMock(wraps=credentials._git_auth_session)
        with (
            patch(SUBPROCESS_RUN, run),
            patch.object(config, TOKEN_RESOLVER, return_value=token),
            patch.object(credentials, "_git_auth_session", opened),
            self.assertLogs(PLUMBING_LOG, level="ERROR") as logs,
        ):
            answered = _answered(site.call(_spec()))
            logged = [record.getMessage() for record in logs.records]
        # No askpass script is written for an operation that was refused.
        opened.assert_not_called()
        return answered, logged, [_spawned(called) for called in run.call_args_list]

if __name__ == "__main__":
    unittest.main()
