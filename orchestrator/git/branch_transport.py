# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Token-bearing branch fetches and the branch push, run under a credential session.

Each enters the one admission `credentials` owns and names the remote only as
the `x-access-token` URL. How the push is hardened against the worktree an agent
writes, and which commit, lease, and last question its callers hand it, is in
`docs/architecture.md#push-path-gitbranch_transport_push_branch`.

Where `ref_transport` beside this one takes every lease from its caller, a
branch push may look the remote up for itself, because a branch is a moving
thing whose current tip is the honest expectation.
"""
from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import commands, credentials, locks, push_questions, ref_transport

log = logging.getLogger("orchestrator.git_plumbing")

_FETCH = "fetch"

_PUSH = "push"

# What a push publishes when the caller names no commit of its own: whatever
# the worktree is on now.
_HEAD = "HEAD"

# What a caller is told when the token could not be resolved at all, and when
# the checkout it would run in carries config that could redirect the call.
# Stated as text a human reads because they are what a failed transport hands
# back in place of git's own stderr: neither refusal ever ran the call, and a
# caller reporting "no reason" for either would send an operator to the wrong
# thing entirely. Neither quotes the offending config -- what a worktree
# carries is agent-written, and a diagnostic that travels is not where it
# belongs.
_NO_TOKEN = "GITHUB_TOKEN missing"

_UNSAFE_WORKTREE_CONFIG = "unsafe transport config in worktree .git/config"

_UNSAFE_TARGET_CONFIG = "unsafe transport config in target_root .git/config"


@dataclass(frozen=True)
class _FetchRequest:
    """One authenticated fetch: where it runs, what it fetches, how it refuses.

    `cwd` is the checkout git runs in, whose own config the admission probes.
    `checkout` is what the log line of a refusal over that config calls it, and
    `unsafe_config` is the stderr that refusal hands back.
    """

    cwd: Path
    refspec: str
    checkout: str
    unsafe_config: str
    include_identity: bool = False

    def fetched(
        self, spec: _config_models.RepoSpec,
    ) -> subprocess.CompletedProcess:
        """Run this fetch under the admission and the per-target-root lock.

        A refusal is a failed `git fetch` whose stderr says which one it was,
        and it takes no lock. The lock is held because two fetches at once from
        worktrees of one `target_root` race for the parent clone's ref locks
        (`packed-refs.lock`, `refs/remotes/<remote>/<branch>.lock`), and one
        can fail with `Unable to create '...': File exists.`
        """
        fetching = credentials._TokenOperation(
            cwd=self.cwd,
            operation=_FETCH,
            refused=f"fetch into {self.cwd}",
            checkout=self.checkout,
            include_identity=self.include_identity,
        )
        with fetching.admitted(spec) as auth_session:
            if auth_session is credentials._TransportRefusal.NO_TOKEN:
                return _failed_fetch(_NO_TOKEN)
            if auth_session is credentials._TransportRefusal.UNSAFE_CONFIG:
                return _failed_fetch(self.unsafe_config)
            with locks._target_root_lock(spec.target_root):
                fetched = subprocess.run(
                    [
                        *commands._AUTHED_GIT_PREFIX,
                        _FETCH, "--quiet", auth_session.auth_url, self.refspec,
                    ],
                    cwd=str(self.cwd),
                    capture_output=True,
                    text=True,
                    env=auth_session.env,
                    check=False,
                )
                # Scrubbed here rather than at each caller, because this is
                # the last frame that still holds the token.
                fetched.stderr = credentials._scrubbed(
                    fetched.stderr, auth_session.token,
                )
                return fetched


def _failed_fetch(stderr: str) -> subprocess.CompletedProcess:
    """Return the stable failure shape shared by authenticated fetches."""
    return subprocess.CompletedProcess(
        args=[commands._GIT, _FETCH], returncode=1, stdout="", stderr=stderr,
    )


def _authed_fetch(
    spec: _config_models.RepoSpec, refspec: str, *, cwd: Path
) -> subprocess.CompletedProcess:
    """Authenticated `git fetch` of `refspec` from inside `cwd`, a worktree an agent can write to.

    `refspec` is the fetch refspec; pass an explicit form like
    `+refs/heads/<branch>:refs/remotes/origin/<branch>` so single-branch
    clones still update the remote-tracking ref instead of leaving the
    fetched payload only in FETCH_HEAD.
    """
    return _FetchRequest(
        cwd=cwd,
        refspec=refspec,
        checkout="worktree",
        unsafe_config=_UNSAFE_WORKTREE_CONFIG,
        include_identity=True,
    ).fetched(spec)


def _authed_target_fetch(
    spec: _config_models.RepoSpec, branch: str
) -> subprocess.CompletedProcess:
    """Authenticated `git fetch` of one branch into `spec.target_root`.

    The `spec.remote_name` field selects the local remote namespace --
    refs land under `refs/remotes/<spec.remote_name>/<branch>` -- while
    `spec.slug` selects which GitHub repo / token to authenticate with, since
    one clone can carry several GitHub-pointing remotes.

    Its config is held to the same refusal as a worktree's. The
    target_root is normally operator-owned, but a linked worktree
    (which the agent does write) can still mutate the parent clone's
    local config via `git config --local`.
    """
    return _FetchRequest(
        cwd=spec.target_root,
        # The `+` takes a remote tip a `--force-with-lease` push rewrote, which
        # is no fast-forward of the tracking ref.
        refspec=f"+refs/heads/{branch}:refs/remotes/{spec.remote_name}/{branch}",
        checkout="target_root",
        unsafe_config=_UNSAFE_TARGET_CONFIG,
    ).fetched(spec)


def _remote_branch_tip(
    spec: _config_models.RepoSpec, worktree: Path, branch: str,
) -> str | None:
    """Ask the REMOTE what `branch` is at, ignoring every local ref.

    None where the read established nothing -- a refused admission or a failed
    `ls-remote` -- and "" when the branch does not exist there. `_remote_branch_read`
    beside this is the same read with what the failure SAID still attached.
    """
    return _remote_branch_read(spec, worktree, branch).sha


def _remote_branch_read(
    spec: _config_models.RepoSpec, worktree: Path, branch: str,
) -> ref_transport._RefRead:
    """What `_remote_branch_tip` reads, with the one line saying why it established nothing.

    The admission's two refusals carry a line of their own: a token this
    deployment could not resolve for the repository, and a checkout whose own
    config could send a token-bearing read somewhere else.
    """
    reading = credentials._TokenOperation(
        cwd=worktree,
        operation="read the remote branch tip",
        refused=f"read {branch} from the remote",
    )
    with reading.admitted(spec) as auth_session:
        if auth_session is credentials._TransportRefusal.NO_TOKEN:
            return ref_transport._RefRead(detail=_NO_TOKEN)
        if auth_session is credentials._TransportRefusal.UNSAFE_CONFIG:
            return ref_transport._RefRead(detail=_UNSAFE_WORKTREE_CONFIG)
        return ref_transport._remote_ref_read(
            auth_session, worktree, branch, f"refs/heads/{branch}",
        )


def _push_branch(
    spec: _config_models.RepoSpec, worktree: Path, branch: str,
    *,
    force_with_lease: str | None = None,
    revision: str | None = None,
) -> bool:
    """Publish one commit on `branch` under an exact lease; True where git reported success.

    `revision`, when provided, is the exact commit to publish; one the local
    repo no longer has is refused by git rather than substituted. Without one,
    `HEAD` is published.

    `force_with_lease`, when provided, is the SHA the caller expects the
    remote ref to be at. The push then uses
    `--force-with-lease=refs/heads/<branch>:<sha>` against that exact SHA,
    so a remote moved to any commit but the published one rejects the push
    instead of being silently clobbered, and no `ls-remote` of our own is
    taken. "" is the lease saying the branch must not exist.

    When `force_with_lease` is None (the default), the function reads the
    current remote SHA via `ls-remote` and uses that as the lease. A caller
    that DECIDED to push by reading the remote has to pin what it read: a fresh
    `ls-remote` would take an update made in between as the lease and overwrite
    it.

    The push is leased rather than plain because a self-restart between commit
    and push can leave the worktree on a commit that does not descend from what
    was already pushed, which a plain push refuses as non-fast-forward.

    False where the admission refused, the remote read established nothing, or
    git answered with a failure, which is logged. What the caller's
    `push_questions` question raises propagates with nothing sent.
    """
    with credentials._TokenOperation(
        cwd=worktree, operation=_PUSH, refused=f"push {branch}",
    ).admitted(spec) as auth_session:
        if isinstance(auth_session, credentials._TransportRefusal):
            return False
        push_questions._asks()
        ref = f"refs/heads/{branch}"
        remote_sha = (
            ref_transport._remote_ref_read(
                auth_session, worktree, branch, ref,
            ).sha
            if force_with_lease is None
            else force_with_lease
        )
        if remote_sha is None:
            return False
        published = revision or _HEAD
        pushed = subprocess.run(
            [
                *commands._AUTHED_GIT_PREFIX,
                _PUSH,
                f"--force-with-lease={ref}:{remote_sha}",
                auth_session.auth_url,
                f"{published}:{ref}",
            ],
            cwd=str(worktree),
            capture_output=True,
            text=True,
            env=auth_session.env,
            check=False,
        )
        if pushed.returncode == 0:
            return True
        log.error(
            "git push failed for %s: %s",
            branch, credentials._scrubbed(pushed.stderr, auth_session.token),
        )
        return False
