# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Exact-ref reads and the lease-pinned writes over the authenticated transport.

The read and the two writes sit on one owner because they are one contract: a
caller establishes what the remote says one named ref is at and then states
that reading back as the lease its write is pinned to. There is no form here
that overwrites whatever it finds, which is what an immutable ref namespace is
owned through -- an empty lease says the ref must not exist, and any other
value says it must still be exactly what was read.

The read is asked of the remote rather than of a local ref because the object
store a worktree shares is writable by the agent running in it: a local ref
that looks like the answer proves nothing, while the remote's own answer is the
one no write to that store can change.

Every call runs in a session the admission in `credentials` opened, under the branch
push's envelope (`docs/architecture.md#push-path-gitbranch_transport_push_branch`).
What policy the leases serve -- which namespace, and what an existing ref at
another commit means -- belongs to the callers.
"""
from __future__ import annotations

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path

from orchestrator.config import models as _config_models
from orchestrator.git import commands, credentials, locks

log = logging.getLogger("orchestrator.git_plumbing")

_PUSH = "push"

# What a read that failed with nothing on its stderr says for itself, so a
# detail is empty only where a read answered.
_SAID_NOTHING = "git reported no reason"


@dataclass(frozen=True)
class _RefRead:
    """What the remote says a ref is at, and why a read that failed did.

    The two fields answer different callers. `sha` is the reading -- a commit
    id, "" where the remote does not carry the ref at all, and None where the
    read established nothing -- and it is the only thing a lease or a freeze
    may be pinned to. `detail` is the one line that says WHY nothing was
    established, scrubbed of the token before it is set.

    Empty exactly where `sha` is not None: a read that answered, even with "",
    has nothing to explain.
    """

    sha: str | None = None
    detail: str = ""


@dataclass(frozen=True)
class _RefUpdate:
    """One lease-pinned write to a fully-qualified ref, and what it is called.

    `refspec` says whether what is written is a commit or a deletion, `expected`
    is the lease -- what the caller established was there first, "" where the
    ref must not exist -- and `operation` is what a refusal is reported as.
    """

    ref: str
    refspec: str
    expected: str
    operation: str


def _remote_ref_read(
    auth_session: credentials._GitAuthSession,
    worktree: Path,
    label: str,
    ref: str,
) -> _RefRead:
    """Read what the remote says `ref` is at through an open session.

    `_RefRead.sha` tells an answer apart from a failure. `label` is what a
    failed read is logged as: the branch a caller asked about, or the refname
    itself.

    A failure is logged AND handed back in `detail`, for the caller that has to
    say why a decision it owns could not be taken once nothing has this stderr
    any more.
    """
    ls_remote = subprocess.run(
        [*commands._AUTHED_GIT_PREFIX, "ls-remote", auth_session.auth_url, ref],
        cwd=str(worktree),
        capture_output=True,
        text=True,
        env=auth_session.env,
        check=False,
    )
    if ls_remote.returncode != 0:
        scrubbed = credentials._scrubbed(
            ls_remote.stderr, auth_session.token,
        )
        log.error("git ls-remote failed for %s: %s", label, scrubbed)
        return _RefRead(
            detail=commands._first_reported_line(scrubbed) or _SAID_NOTHING,
        )
    for output_line in (ls_remote.stdout or "").splitlines():
        parts = output_line.strip().split()
        if len(parts) >= 2 and parts[1] == ref:
            return _RefRead(sha=parts[0])
    return _RefRead(sha="")


def _remote_ref_sha(
    spec: _config_models.RepoSpec, worktree: Path, ref: str,
) -> str | None:
    """Ask the REMOTE what one fully-qualified ref resolves to.

    Three answers, and the caller has to tell them apart. A SHA is the ref as
    the remote holds it. "" is the remote saying it does not carry that ref at
    all. None established nothing -- a refused admission or a failed
    `ls-remote`.
    """
    reading = credentials._TokenOperation(
        cwd=worktree,
        operation="read the remote ref",
        refused=f"read {ref} from the remote",
    )
    with reading.admitted(spec) as auth_session:
        if isinstance(auth_session, credentials._TransportRefusal):
            return None
        return _remote_ref_read(auth_session, worktree, ref, ref).sha


def _push_ref(
    spec: _config_models.RepoSpec,
    worktree: Path,
    *,
    ref: str,
    revision: str,
    expected: str,
) -> bool:
    """Publish one exact commit under one fully-qualified ref.

    `expected` is the SHA the caller established the remote ref was at, and it
    is required rather than optional. An empty string is the lease saying the
    ref must not exist; any other value says it must still be exactly that.
    """
    return _authed_ref_update(spec, worktree, _RefUpdate(
        ref=ref,
        refspec=f"{revision}:{ref}",
        expected=expected,
        operation=_PUSH,
    ))


def _delete_remote_ref(
    spec: _config_models.RepoSpec, worktree: Path, *, ref: str, expected: str,
) -> bool:
    """Delete one fully-qualified ref, only while the remote still holds it at `expected`.

    False where it is at another commit or already gone, and where the push did
    not report success. Why each delete is leased is in `docs/security.md`, under
    `#the-snapshot-ref-namespace` and `#scheduled-artifact-reclamation`.
    """
    return _authed_ref_update(spec, worktree, _RefUpdate(
        ref=ref,
        refspec=f":{ref}",
        expected=expected,
        operation="delete",
    ))


def _authed_ref_update(
    spec: _config_models.RepoSpec, worktree: Path, update: _RefUpdate,
) -> bool:
    """Run one lease-pinned ref update; True where git reported success, and a failure is logged.

    Held under the target-root lock, which the branch push does not need and
    this does: a snapshot's namespace is one a verifying fetch reads back into
    the shared clone, so a concurrent fetch of the same namespace from
    another worktree of this target root would race the update it is proving.
    """
    named = f"{update.operation} {update.ref}"
    updating = credentials._TokenOperation(
        cwd=worktree, operation=named, refused=named,
    )
    with updating.admitted(spec) as auth_session:
        if isinstance(auth_session, credentials._TransportRefusal):
            return False
        with locks._target_root_lock(spec.target_root):
            updated = subprocess.run(
                [
                    *commands._AUTHED_GIT_PREFIX,
                    _PUSH,
                    f"--force-with-lease={update.ref}:{update.expected}",
                    auth_session.auth_url,
                    update.refspec,
                ],
                cwd=str(worktree),
                capture_output=True,
                text=True,
                env=auth_session.env,
                check=False,
            )
        if updated.returncode == 0:
            return True
        log.error(
            "git %s failed for %s: %s",
            update.operation,
            update.ref,
            credentials._scrubbed(updated.stderr, auth_session.token),
        )
    return False
