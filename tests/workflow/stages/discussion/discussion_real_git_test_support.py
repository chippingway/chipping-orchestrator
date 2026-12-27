# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The repositories the discussion stage's object-level tests are run against.

Two of this stage's checks are only as good as the object store behind them:
the base a round pins is spent on a local diff, and the ancestry a publication
judges a remote head by is a local command over local objects. Both take an id
the REMOTE named, so what they are really about is the gap between an id and
the commit it stands for -- and a mock can only show that a fetch was asked
for. So those tests build real repositories: an upstream standing in for
GitHub, a clone of it, and a linked worktree sharing its store.

The two token-bearing calls are what connect them. `_remote_branch_tip` and
`_authed_target_fetch` are the only places this stage reaches the network, so
each test redirects them at the upstream over a path and everything they hand
back is real -- real objects, a real refspec, a real store the worktree reads
from.

The base branch and slug are spelled here rather than taken from the hermetic
fixtures, because these modules build their own world: what has to agree is the
branch the upstream carries and the branch the spec names, and nothing here
depends on the values every mocked tick is seeded with. A case driving the
whole handler over them points the worktrees root and the event logs into its
own directory first (`_held_outside`).
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.observability.analytics import settings
from tests.support.git import run_git

GIT_COMMAND = "git"
QUIET_FLAG = "-q"
MESSAGE_FLAG = "-m"
BASE_BRANCH = "main"
REPO_SLUG = "chippingway/chipping-orchestrator"
SEED_FILE = "seed"
SEED_TEXT = "x\n"
UPSTREAM_DIR = "upstream"
CLONE_DIR = "clone"
PLAN_TEXT = "# the plan\n"
FETCH_FAILURE = 128


def _commit_file(repo: Path, path: str, text: str) -> str:
    """Write one file in `repo`, commit it, and return the commit's SHA."""
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text)
    run_git("add", "-A", cwd=repo)
    run_git("commit", QUIET_FLAG, MESSAGE_FLAG, path, cwd=repo)
    return run_git("rev-parse", "HEAD", cwd=repo).strip()


def _held_outside(case, root: Path) -> None:
    """Point the worktrees root and the event logs under `root` for the case."""
    case.enterContext(patch.object(config, "WORKTREES_DIR", root / "worktrees"))
    case.enterContext(patch.object(settings, "ANALYTICS_LOG_PATH", root / "analytics.jsonl"))
    case.enterContext(patch.object(settings, "TRAJECTORY_LOG_PATH", root / "trajectory.jsonl"))


def _real_git_spec(root: Path) -> _config_models.RepoSpec:
    """The spec whose clone and upstream both live under `root`."""
    return _config_models.RepoSpec(
        slug=REPO_SLUG,
        target_root=root / CLONE_DIR,
        base_branch=BASE_BRANCH,
    )


def _failed_fetch(spec, branch: str) -> subprocess.CompletedProcess:
    """An authenticated fetch that reaches nothing and says so."""
    return subprocess.CompletedProcess(
        args=[GIT_COMMAND], returncode=FETCH_FAILURE, stdout="", stderr="",
    )


def _fetch_upstream(spec, branch: str) -> subprocess.CompletedProcess:
    """Fetch `branch` the way the authenticated target fetch does.

    Same refspec and same destination -- the clone whose object store the
    worktree shares -- reached over a path rather than through a token. The
    upstream stands beside that clone, so the spec names it as well.
    """
    upstream = spec.target_root.parent / UPSTREAM_DIR
    run_git(
        "fetch", QUIET_FLAG, str(upstream),
        f"+refs/heads/{branch}:refs/remotes/{spec.remote_name}/{branch}",
        cwd=spec.target_root,
    )
    return subprocess.CompletedProcess(args=[GIT_COMMAND], returncode=0)


def _seed_upstream_clone(
    spec: _config_models.RepoSpec, upstream: Path, worktree: Path, branch: str,
) -> str:
    """Build an upstream on its base branch, a clone, and one checkout.

    Returns the base commit both start from -- the tip the clone was taken at,
    which is what a round measured against it is pinned to.
    """
    clone = spec.target_root
    upstream.mkdir(parents=True)
    run_git("init", QUIET_FLAG, "-b", BASE_BRANCH, ".", cwd=upstream)
    base_sha = _commit_file(upstream, SEED_FILE, SEED_TEXT)
    run_git("clone", QUIET_FLAG, str(upstream), str(clone), cwd=clone.parent)
    run_git(
        "worktree", "add", QUIET_FLAG, "-b", branch, str(worktree),
        cwd=clone,
    )
    return base_sha
