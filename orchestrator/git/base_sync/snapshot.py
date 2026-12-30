# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read where an interrupted auto-rebase's checkout and remote branch stand, and clear its attempt.

An interrupted tick's pinned recovery anchor says which SHA the branch stood on
before the rewrite. The local head and the freshly fetched remote head say where
each stands now, not how it came to stand there: a rewrite nobody pushed and one
pushed and then rolled back onto the anchor read alike.
A remote head that could not be read -- a failed fetch, a failed
or empty `rev-parse` -- resolves to the same fail-closed answer: the guarded
rollback onto the anchor (`persistence._reset_clear_and_park`). A recovery that
guessed instead would push or finish over a PR head it never saw. What a recovery
decides on these readings is in `docs/state-machine.md#pinned-state` ("Pinned
state").
"""
from __future__ import annotations

from orchestrator import config
from orchestrator.git import branch_transport, commands
from orchestrator.git.base_sync import attempts, checkpoints, persistence
from orchestrator.git.base_sync.models import (
    _AutoRebaseRecoveryContext,
    _AutoRebaseRecoverySnapshot,
)
from orchestrator.git.base_sync.state import (
    _ERROR_SNIPPET_LEN,
    _REASON_AUTO_BASE_REBASE_PUSH_FAILED,
    log,
)
from orchestrator.git.publication import probes as publication_probes
from orchestrator.git.verification import probes as verification_probes
from orchestrator.git.worktrees import naming as _naming


def _abort_recovery_unverified(
    context: _AutoRebaseRecoveryContext, detail: str,
) -> bool:
    """Ask for the guarded rollback onto the recovery anchor when the remote state cannot be verified."""
    persistence._reset_clear_and_park(
        context,
        context.pending_pre_rebase_sha,
        message=(
            f"{config.HITL_MENTIONS} crash recovery for PR "
            f"#{context.pr_number} could not safely finalize: {detail} "
            "The issue is parked so the same-tick stage handlers do "
            "NOT run against a SHA the PR may not carry. Reply "
            "on this issue with anything once the underlying "
            "problem is fixed and the orchestrator will re-"
            "attempt the auto rebase on the next polling tick."
        ),
        reason=_REASON_AUTO_BASE_REBASE_PUSH_FAILED,
    )
    return True


def _clear_ineligible_recovery(
    context: _AutoRebaseRecoveryContext,
) -> bool:
    """Clear an interrupted-rebase anchor after an operator relabel; True, landed or not.

    No rebase of this tick's follows it. Where the clear did not land
    (`_clears`), the next tick takes up whatever the comment then records.
    """
    if _clears(context):
        log.info(
            "issue=#%d auto-rebase recovery: label %r is no longer in "
            "the refresh-driven set; cleared pending flag",
            context.issue.number,
            context.label,
        )
    return True


def _fetch_recovery_snapshot(
    context: _AutoRebaseRecoveryContext,
) -> _AutoRebaseRecoverySnapshot | None:
    """Fetch the PR branch and capture the local recovery head."""
    spec = context.spec
    branch = _naming._resolve_branch_name(
        context.state, spec, context.issue.number,
    )
    fetch_result = branch_transport._authed_fetch(
        spec,
        f"+refs/heads/{branch}:refs/remotes/"
        f"{spec.remote_name}/{branch}",
        cwd=context.worktree,
    )
    if fetch_result.returncode != 0:
        fetch_error = (fetch_result.stderr or "").strip()
        log.warning(
            "issue=#%d auto-rebase recovery fetch of %s/%s failed: %s; "
            "aborting recovery and parking awaiting human",
            context.issue.number,
            spec.remote_name,
            branch,
            fetch_error,
        )
        error_snippet = fetch_error[:_ERROR_SNIPPET_LEN]
        _abort_recovery_unverified(
            context,
            f"the fetch of `{spec.remote_name}/{branch}` "
            "needed to verify the recovered SHA against the remote PR "
            f"head failed (`{error_snippet}`).",
        )
        return None
    return _AutoRebaseRecoverySnapshot(
        branch=branch,
        local_head=verification_probes._head_sha(context.worktree) or "",
    )


def _clear_unchanged_recovery(
    context: _AutoRebaseRecoveryContext,
) -> bool:
    """Clear the attempt of a checkout read standing on its pre-rebase SHA; whether the recovery owns the tick.

    False -- the ordinary rebase may go on from the anchor on this same tick --
    only once the clear has landed (`_clears`). That rebase pins an anchor of
    its own and pushes behind it, so a clear refused or never confirmed holds
    the tick instead: the attempt the comment still records, or may, is the
    next tick's to answer.
    """
    if not _clears(context):
        return True
    log.info(
        "issue=#%d auto-rebase recovery: local HEAD matches pre-"
        "rebase SHA `%s`; cleared flag and falling through to "
        "the normal rebase flow",
        context.issue.number,
        context.pending_pre_rebase_sha[:8],
    )
    return False


def _clears(context: _AutoRebaseRecoveryContext) -> bool:
    """Land the clear of `context`'s attempt as the attempt's checkpoint; whether it landed.

    Staged on a copy of the tick's state (`checkpoints._lands_the_checkpoint`),
    so the tick's state drops the attempt only once the comment has: a clear
    refused or never confirmed leaves that state carrying the attempt the
    comment still carries, or may, withheld from any whole-state write.
    """
    staged = context.state.copied()
    attempts._clears_the_attempt(staged)
    return checkpoints._lands_the_checkpoint(
        context.gh, context.issue, context.state, "clearing its attempt", staged,
    )


def _read_remote_recovery_head(
    context: _AutoRebaseRecoveryContext,
    branch: str,
) -> str | None:
    """Read the freshly fetched remote PR head, or ask for the guarded rollback and answer None."""
    spec = context.spec
    remote_ref = f"refs/remotes/{spec.remote_name}/{branch}"
    remote_head_result = commands._git_hardened(
        "rev-parse", remote_ref, cwd=context.worktree,
    )
    if remote_head_result.returncode != 0:
        remote_error = (remote_head_result.stderr or "").strip()
        log.warning(
            "issue=#%d auto-rebase recovery: rev-parse of %s failed "
            "after fetch: %s; aborting recovery and parking awaiting human",
            context.issue.number,
            remote_ref,
            remote_error,
        )
        remote_error = remote_error[:_ERROR_SNIPPET_LEN]
        _abort_recovery_unverified(
            context,
            f"`git rev-parse {remote_ref}` failed after the fetch "
            f"(`{remote_error}`), so the remote PR head SHA "
            "needed for the equality check could not be read.",
        )
        return None
    remote_head = (remote_head_result.stdout or "").strip()
    if remote_head:
        return remote_head
    log.warning(
        "issue=#%d auto-rebase recovery: rev-parse of %s returned "
        "no SHA; aborting recovery and parking awaiting human",
        context.issue.number,
        remote_ref,
    )
    _abort_recovery_unverified(
        context,
        f"`git rev-parse {remote_ref}` returned no SHA after the "
        "fetch, so the remote PR head SHA needed for the equality "
        "check could not be read.",
    )
    return None


def _complete_recovery_snapshot(
    context: _AutoRebaseRecoveryContext,
    snapshot: _AutoRebaseRecoverySnapshot,
) -> _AutoRebaseRecoverySnapshot | None:
    """Add the verified remote head and divergence counts to a snapshot."""
    remote_head = _read_remote_recovery_head(context, snapshot.branch)
    if remote_head is None:
        return None
    if snapshot.local_head == remote_head:
        return _AutoRebaseRecoverySnapshot(
            branch=snapshot.branch,
            local_head=snapshot.local_head,
            remote_head=remote_head,
        )
    # A reading that did not happen answers zero and zero, which is what an
    # in-sync branch answers -- and the heads above already disagree, so a
    # classifier left with the counts alone rejects that pair.
    divergence = publication_probes._branch_divergence(
        context.spec, context.worktree, snapshot.branch,
    )
    return _AutoRebaseRecoverySnapshot(
        branch=snapshot.branch,
        local_head=snapshot.local_head,
        remote_head=remote_head,
        ahead=divergence.ahead,
        behind=divergence.behind,
    )
