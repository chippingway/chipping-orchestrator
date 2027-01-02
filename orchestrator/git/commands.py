# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Plain and hardened git execution plus local transport probing.

Both argv prefixes live here: the hardened one extends the authenticated one
that the token-bearing calls run under, so the two cannot drift.

Output is decoded with `surrogateescape` rather than strictly. A repository
path is bytes on this platform, and git hands back exactly the bytes it has --
so a committed file whose name is not valid UTF-8 makes a strict decode raise
inside `subprocess` itself, before any caller can read a return code. What that
costs is the whole point: the probes reading these paths are the ones that
refuse to publish a branch carrying anything unexpected, and a raise there
takes the tick out rather than parking the artifact that caused it. Decoded
with surrogates, such a path comes back as a path -- unequal to whatever the
caller permitted, which is the answer it was asking for.

Which protections the hardened form carries, and what its undecoded and
streamed forms are for, is in
`docs/architecture.md#hardened-local-git-gitcommands_git_hardened`.
"""
from __future__ import annotations

import os
import subprocess
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from orchestrator import config

_GIT_NO_PROMPT_ENV: Mapping[str, str] = MappingProxyType({
    "GIT_TERMINAL_PROMPT": "0",
})

_GIT = "git"

_GIT_CONFIG_FLAG = "-c"

_WORK_TREE_FLAG = "--work-tree"

_UNDECODABLE_BYTES = "surrogateescape"

# A hook, a credential helper, or an fsmonitor program planted in a checkout an
# agent can write would run as git's child in the orchestrator's environment,
# with `GIT_TOKEN` in it on a token-bearing call.
_AUTHED_GIT_PREFIX = (
    _GIT,
    _GIT_CONFIG_FLAG, "core.hooksPath=/dev/null",
    _GIT_CONFIG_FLAG, "credential.helper=",
    _GIT_CONFIG_FLAG, "core.fsmonitor=",
)

_HARDENED_GIT_PREFIX = (
    *_AUTHED_GIT_PREFIX,
    _GIT_CONFIG_FLAG, "commit.gpgsign=false",
    _GIT_CONFIG_FLAG, "rebase.autoStash=false",
    # The graft file is disabled by pointing it at /dev/null, which git reads
    # as a graft file that happens to be empty and warns about on every call.
    # The deprecation notice is true and useless here, and it would otherwise
    # ride out on the stderr an operator is shown when an operation fails.
    _GIT_CONFIG_FLAG, "advice.graftFileDeprecated=false",
)

_NO_OBJECT_REPLACEMENT_ENV: Mapping[str, str] = MappingProxyType({
    "GIT_NO_REPLACE_OBJECTS": "1",
    "GIT_GRAFT_FILE": os.devnull,
})

# Has `git config` read the file it names in place of the repository's config,
# where a diff reads the repository's all the same. No value turns it off: an
# empty one names a file too.
_CONFIG_FILE_ENV = "GIT_CONFIG"

_UNSAFE_TRANSPORT_CONFIG_RE = (
    r"^(url\..*\.(insteadof|pushinsteadof)|http\..*)$"
)


def _work_tree_arg(worktree: Path) -> str:
    """The argument naming `worktree` as the tree a command acts on.

    Why a command names its tree, and why absolutely, is in
    `docs/architecture.md#hardened-local-git-gitcommands_git_hardened`. The
    status probes read the refusal a relative path earns as an unreadable
    checkout, so a healthy one would be parked with no tick able to un-park it.
    """
    return f"{_WORK_TREE_FLAG}={worktree.resolve()}"


def _git(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [_GIT, *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        errors=_UNDECODABLE_BYTES,
        env={**os.environ, **_GIT_NO_PROMPT_ENV},
        check=False,
    )


def _first_reported_line(output: str) -> str:
    """The first line of `output` that is not blank, stripped, or "" where there is none.

    One line, because what travels beside a typed failure is a diagnostic a
    human reads rather than a transcript, and what follows the first line mostly
    repeats it or gives advice.
    """
    for line in output.splitlines():
        reported = line.strip()
        if reported:
            return reported
    return ""


def _git_hardened(
    *args: str,
    cwd: Path,
    env_extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """`_git` for a local operation inside a worktree an agent can write to.

    Drops global/system git config so a url `insteadOf` rewrite or a hooks path
    set there cannot apply, and disables repo-local hooks / fsmonitor /
    credential helpers / commit signing / autostash via `-c` overrides, and
    object replacement in the environment. No token is wired in.

    Injects `GIT_AUTHOR_*` / `GIT_COMMITTER_*` env vars (matching the
    agent spawn's `agent_env`) so a `git rebase` that needs to replay
    commits doesn't fail with "Committer identity unknown" -- stripping
    global config also strips any `user.name` / `user.email` set there,
    and env vars take precedence over config.

    `env_extra` is applied last, over both the process environment and the
    hardening above.
    """
    return subprocess.run(
        [*_HARDENED_GIT_PREFIX, *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        errors=_UNDECODABLE_BYTES,
        env=_hardened_env(env_extra),
        check=False,
    )


def _git_hardened_bytes(
    *args: str,
    cwd: Path,
    env_extra: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """`_git_hardened` with git's output left as the bytes git wrote.

    Both streams come back as bytes, since `text` is what decodes either one.
    A caller wanting stderr as a line for a human decodes it itself, where
    lossy is harmless.
    """
    return subprocess.run(
        [*_HARDENED_GIT_PREFIX, *args],
        cwd=str(cwd),
        capture_output=True,
        env=_hardened_env(env_extra),
        check=False,
    )


def _hardened_env(
    env_extra: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """The environment all three hardened forms are spawned under, the streamed one included."""
    inherited = dict(os.environ)
    inherited.pop(_CONFIG_FILE_ENV, None)
    return {
        **inherited,
        **_GIT_NO_PROMPT_ENV,
        **_NO_OBJECT_REPLACEMENT_ENV,
        "GIT_AUTHOR_NAME": config.AGENT_GIT_NAME,
        "GIT_AUTHOR_EMAIL": config.AGENT_GIT_EMAIL,
        "GIT_COMMITTER_NAME": config.AGENT_GIT_NAME,
        "GIT_COMMITTER_EMAIL": config.AGENT_GIT_EMAIL,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        **(env_extra or {}),
    }


def _unsafe_local_transport_config(cwd: Path) -> str:
    """Return the url rewrites and `http.*` settings of the non-global git config in `cwd`.

    Either can hijack token transport. Scans the exact config view a
    token-bearing fetch/push honors: the local config plus any `include.path`
    file it pulls in and, when `extensions.worktreeConfig` is set, the
    per-worktree `config.worktree` -- with global/system config detached (the
    same `GIT_CONFIG_GLOBAL`/`SYSTEM` envelope the fetch/push runs under). It
    deliberately does NOT scope to `--local`: a `git config --local` probe
    reads only the raw local file, so it misses `include.path` targets and
    per-worktree config that the real command still resolves and honors.

    Returns the stripped stdout of `git config --get-regexp` where it exits 0,
    and "" otherwise. A match is for the caller to refuse rather than to
    override: a URL-scoped `http.<url>.*` setting beats a `-c http.proxy=` on
    the command line.
    """
    probe = subprocess.run(
        [_GIT, "config", "--get-regexp", _UNSAFE_TRANSPORT_CONFIG_RE],
        cwd=str(cwd), capture_output=True, text=True,
        errors=_UNDECODABLE_BYTES,
        env={
            **os.environ,
            **_GIT_NO_PROMPT_ENV,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
        },
        check=False,
    )
    if probe.returncode == 0 and probe.stdout.strip():
        return probe.stdout.strip()
    return ""
