# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The per-repository token and the askpass session a token-bearing git call spends it in.

What a caller gets back from a session is the shape a
token-bearing call is spawned from -- a URL naming the `x-access-token`
username and no token, an environment where the token sits as `$GIT_TOKEN`
for the askpass script to print, and the token itself, which the caller reads
back to redact its own stderr. Nothing here puts it in an argv, and that is the guarantee:
`/proc/<pid>/cmdline` is world-readable and the environment of another user's
process is not.

The script lives for the `with` block that opened the session -- written into a
private temporary directory, owner-only because /tmp is not, and removed on
exit. One a killed process leaves behind holds no token: it only prints
`$GIT_TOKEN`.

The token is resolved for the repository a call names, so a deployment serving
several slugs can keep one token file each. The order it is resolved in, the
process-wide sources first, is in
`docs/configuration.md#github-personal-access-token`.
"""
from __future__ import annotations

import enum
import logging
import os
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git import commands

log = logging.getLogger("orchestrator.git_plumbing")

_ASKPASS_MODE = 0o700

# What a token is replaced by wherever a caller reports a call's own output.
_REDACTED = "***"


@dataclass(frozen=True)
class _GitAuthSession:
    """Token-bearing subprocess inputs scoped to one askpass directory."""

    token: str
    auth_url: str
    env: dict[str, str]



def _scrubbed(reported: str, token: str) -> str:
    """The output of a token-bearing call with the token taken out of it.

    Spent on stderr that is logged or handed back for somebody else to report.
    Neither is a place a credential may reach, and a call is not required to
    have leaked one for the scrub to be worth taking -- the URL git is handed
    names only the `x-access-token` username, so a token in that output is a
    route nobody predicted rather than a route anybody meant.
    """
    return (reported or "").replace(token, _REDACTED)


def _resolved_git_token(spec: _config_models.RepoSpec, operation: str) -> str | None:
    """The token for the repository `spec` names, or None, logged as what `operation` cannot do."""
    token = config._resolve_github_token(spec.slug)
    if token:
        return token
    log.error(
        "GITHUB_TOKEN missing for %s; cannot %s", spec.slug, operation,
    )
    return None


def _git_auth_env(
    askpass: Path, token: str, *, include_identity: bool,
) -> dict[str, str]:
    """Build the detached environment for one token-bearing git command.

    Global and system config are detached because an agent runs as the same OS
    user: a url rewrite it planted in `~/.gitconfig` would carry the token to a
    host of its choosing.
    """
    auth_env = {
        **os.environ,
        **commands._GIT_NO_PROMPT_ENV,
        "GIT_ASKPASS": str(askpass),
        "GIT_TOKEN": token,
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    if include_identity:
        auth_env.update(
            {
                "GIT_AUTHOR_NAME": config.AGENT_GIT_NAME,
                "GIT_AUTHOR_EMAIL": config.AGENT_GIT_EMAIL,
                "GIT_COMMITTER_NAME": config.AGENT_GIT_NAME,
                "GIT_COMMITTER_EMAIL": config.AGENT_GIT_EMAIL,
            },
        )
    return auth_env


@contextmanager
def _git_auth_session(
    spec: _config_models.RepoSpec, token: str, *, include_identity: bool = False,
) -> Iterator[_GitAuthSession]:
    """Keep a hardened askpass script alive for one authenticated operation."""
    with tempfile.TemporaryDirectory(prefix="orch-askpass-") as temp_dir:
        askpass = Path(temp_dir) / "askpass.sh"
        askpass.write_text('#!/bin/sh\nprintf %s "$GIT_TOKEN"\n')
        askpass.chmod(_ASKPASS_MODE)
        yield _GitAuthSession(
            token=token,
            auth_url=f"https://x-access-token@github.com/{spec.slug}.git",
            env=_git_auth_env(
                askpass, token, include_identity=include_identity,
            ),
        )


class _TransportRefusal(enum.Enum):
    """Why an admission sent no token: none resolved, or a hijackable checkout.

    Typed rather than spelled as a falsy session because the branch transport
    hands back a different diagnostic for each, as a fetch's stderr or a branch
    read's detail. Neither refusal ever spawned token-bearing git.
    """

    NO_TOKEN = "no token"
    UNSAFE_CONFIG = "unsafe transport config"


@dataclass(frozen=True)
class _TokenOperation:
    """One token-bearing git operation, named the way its refusals are logged.

    `cwd` is the checkout whose own config is probed -- the one the call runs
    in. A call about the repository rather than about one checkout names the
    clone: its config is the one to probe, and a per-issue checkout may already
    be gone. `operation` finishes the missing-token line ("cannot <operation>"),
    `refused` the hijacking line ("refusing to <refused>: <checkout> ..."), and
    `checkout` says which kind of checkout carried the config, so the lines
    one admission writes name what each caller was doing and where.
    """

    cwd: Path
    operation: str
    refused: str
    checkout: str = "worktree"
    include_identity: bool = False

    @contextmanager
    def admitted(
        self, spec: _config_models.RepoSpec,
    ) -> Iterator[_GitAuthSession | _TransportRefusal]:
        """The session this operation may send its token in, or the refusal.

        The token is resolved first, so a repository with none is refused
        without its checkout ever being read; the checkout's config is probed
        next, so no askpass script is written for a call that would be
        refused; and the session opens last, for exactly the caller's `with`
        block. A refusal yields no session, so that block is handed no token.

        The probe raises for a git that cannot be spawned or a `cwd` that has been
        removed, and opening the session raises where the host will not let this
        process write the askpass script. Neither is answered as a refusal.
        """
        token = _resolved_git_token(spec, self.operation)
        if not token:
            yield _TransportRefusal.NO_TOKEN
            return
        unsafe = commands._unsafe_local_transport_config(self.cwd)
        if unsafe:
            log.error(
                "refusing to %s: %s .git/config has "
                "transport-hijacking config: %s", self.refused, self.checkout, unsafe,
            )
            yield _TransportRefusal.UNSAFE_CONFIG
            return
        with _git_auth_session(
            spec, token, include_identity=self.include_identity,
        ) as auth_session:
            yield auth_session
