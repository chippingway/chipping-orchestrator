# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a remote carries under a pattern, over the authenticated transport.

The one question about a remote that starts from no name at all. Every read
the transport beside this owns is asked about a refname somebody already has --
a branch the clone still carries, a snapshot ref a record names -- so a branch
nobody can name, its local ref deleted or its whole clone rebuilt, is invisible to
all of them while the remote still carries it.

Nothing is pinned to what it says: a listing opens the question of which
artifacts exist, and a decision about one of them needs that name established
on its own. Why the remote is asked rather than the local ref store is on
`ref_transport`, and the admission in front of the call is `credentials`'s.
"""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import commands, credentials

log = logging.getLogger("orchestrator.git_plumbing")


def _remote_ref_listing(
    auth_session: credentials._GitAuthSession,
    worktree: Path,
    pattern: str,
) -> tuple[str, ...] | None:
    """Every refname the remote carries under `pattern`, through an open session.

    The empty tuple where the remote carries none, and None where the listing
    established nothing, so a caller cannot read a failed call as a remote
    holding nothing under that namespace.

    `--refs` is asked for so a tag's peeled entry cannot arrive as a refname
    of its own; the pattern is passed as git's own, which matches across `/`
    and so covers a namespace however many components deep its members are.

    A line that does not carry both fields is dropped rather than refused,
    which is the safe direction for the one thing this listing is spent on: a
    name that never arrives is an artifact nobody goes on to act on, while a
    listing refused wholesale over one odd line would take every healthy name
    beside it down too.
    """
    listed = subprocess.run(
        [
            *commands._AUTHED_GIT_PREFIX,
            "ls-remote", "--refs", auth_session.auth_url, pattern,
        ],
        cwd=str(worktree),
        capture_output=True,
        text=True,
        env=auth_session.env,
        check=False,
    )
    if listed.returncode != 0:
        log.error(
            "git ls-remote failed for %s: %s",
            pattern, credentials._scrubbed(listed.stderr, auth_session.token),
        )
        return None
    named = (
        output_line.strip().split() for output_line in
        (listed.stdout or "").splitlines()
    )
    return tuple(parts[1] for parts in named if len(parts) >= 2)


def _remote_ref_names(
    spec: _config_models.RepoSpec, worktree: Path, *, pattern: str,
) -> tuple[str, ...] | None:
    """Ask the REMOTE which refs it carries under one pattern.

    Two answers a caller must keep apart: the empty tuple is the remote
    answering that it holds nothing under the pattern, and None is a read that
    established nothing -- a refused admission or a failed `ls-remote`.
    """
    listing = credentials._TokenOperation(
        cwd=worktree,
        operation="list the remote refs",
        refused=f"list {pattern} from the remote",
    )
    with listing.admitted(spec) as auth_session:
        if isinstance(auth_session, credentials._TransportRefusal):
            return None
        return _remote_ref_listing(auth_session, worktree, pattern)
