# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Persist the parks an auto-rebase attempt ends in, and the rollback behind them.

What a rollback drops, and why the drop follows a reset that landed rather than
the intent, is in `docs/state-machine.md#pinned-state` ("Pinned state"), with
what a recovery park that keeps the attempt asks first. The notice of a park
behind a reset says what that reset came to (`_reset_outcome`), so a caller
words only why it parks.
"""
from __future__ import annotations

import subprocess
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.git import commands
from orchestrator.git.base_sync import attempts, checkout_proof, checkpoints
from orchestrator.git.base_sync.models import (
    _AutoRebaseContext,
    _AutoRebaseRecoveryContext,
)
from orchestrator.git.base_sync.state import (
    _AUTO_REBASE_PARK_REASONS,
    _ERROR_SNIPPET_LEN,
    log,
)
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState

# The drop is said as what the park's write will make durable, since the notice
# goes out ahead of that write and cannot see whether it lands.
_RESET = (
    "Local HEAD has been reset to `{sha}`, where the branch stood before the rebase{cleaned}; `git reflog` "
    "still has whatever the reset left behind. The attempt, with every record the reset abandoned, is dropped "
    "by the pinned-state write that records this park, and still stands until that write lands."
)

_UNRESET = (
    "The reset this park takes did not land: `git reset --hard {sha}` failed (`{error}`), so local HEAD was "
    "not moved{cleaned}, and this park keeps the attempt -- its anchor `{sha}` among it -- with every record it "
    "carries. Inspect the worktree's git state before replying."
)

# What the clean behind the reset came to, beside the reset that landed or did not.
_CLEANED = MappingProxyType({
    (True, True): ", and untracked files were cleaned",
    (True, False): ", but `git clean -fd` failed, so untracked files may remain",
    (False, True): ", though untracked files were cleaned",
    (False, False): ", and `git clean -fd` failed too",
})


def _park_auto_rebase_failure(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    *,
    message: str,
    reason: str,
) -> None:
    """Park an issue awaiting human for an auto-rebase failure.

    The HITL message lands on the issue thread (NOT the PR -- the
    resume-on-human-reply scan reads from the issue), and `reason` is staged as
    the `park_reason`, durable only once the record lands.

    The record lands as the attempt's checkpoint
    (`checkpoints._lands_the_checkpoint`), with everything the tick staged for the
    park riding it. One refused or never confirmed leaves the notice posted and
    nothing put back over the comment.

    `reason` must be one of `_AUTO_REBASE_PARK_REASONS` -- the refresh
    recovery branch keys off the same set to decide whether a new
    human comment on this issue is the "retry now" signal.
    """
    from orchestrator.workflow.engine import guards as _guards
    assert reason in _AUTO_REBASE_PARK_REASONS, (
        f"_park_auto_rebase_failure called with reason={reason!r}, "
        f"which is not in _AUTO_REBASE_PARK_REASONS"
    )
    _guards._park_awaiting_human(gh, issue, state, message, reason=reason, keep_reason=True)
    checkpoints._lands_the_checkpoint(gh, issue, state, "recording its park")


def _reset_clear_and_park(
    context: _AutoRebaseContext | _AutoRebaseRecoveryContext,
    reset_sha: str,
    *,
    message: str,
    reason: str,
    clean: bool = False,
) -> None:
    """Hard-reset the worktree to `reset_sha` and park, dropping the attempt where the reset landed.

    `reset_sha` is the pre-rebase head, the one the push is leased against, so a reset
    that landed leaves no local rewrite the PR may not carry. `clean=True` also runs
    `git clean -fd` behind the reset, landed or not, over the untracked leftovers of a
    dirty rebase.

    A failed reset / clean is logged but does not itself abort the park: the
    `awaiting_human` flag is what short-circuits the same-tick handlers. Behind
    a failed reset the attempt is kept, and a recovery is asked first whether
    it may park over it (`_proves_before_the_park`).

    Where `_resets` refuses, nothing is reset, cleaned, or parked. A clean
    deletes untracked files, so with `clean=True` the checkout is proven the
    issue's own once more between the reset and it
    (`checkout_proof._still_its_checkout`): one no longer proven so is neither
    cleaned nor parked, and the attempt stands. Without a clean, nothing asks
    behind the reset whether the checkout was switched while it ran.
    """
    reset = _resets(context, reset_sha)
    if reset is None:
        return
    cleaned = None
    if clean:
        if not checkout_proof._still_its_checkout(
            context.spec, context.issue.number, context.worktree, "cleaning the checkout",
        ):
            return
        cleaning = commands._git_hardened("clean", "-fd", cwd=context.worktree)
        cleaned = cleaning.returncode == 0
        if not cleaned:
            log.error(
                "issue=#%d auto-rebase recovery: `git clean -fd` after "
                "the reset failed: %s",
                context.issue.number, (cleaning.stderr or "").strip(),
            )
    if not reset.returncode:
        _releases_over_the_reset(context, reset_sha)
    elif not _proves_before_the_park(context):
        return
    _park_auto_rebase_failure(
        context.gh,
        context.issue,
        context.state,
        message=f"{message}\n\n{_reset_outcome(reset_sha, reset, cleaned)}",
        reason=reason,
    )


def _reset_outcome(reset_sha: str, reset: subprocess.CompletedProcess, cleaned: bool | None) -> str:
    """What the park's notice says the reset to `reset_sha` came to, beside the clean behind it where one ran."""
    restored = reset.returncode == 0
    said = "" if cleaned is None else _CLEANED[restored, cleaned]
    short = reset_sha[:8]
    if restored:
        return _RESET.format(sha=short, cleaned=said)
    error = (reset.stderr or "").strip()[:_ERROR_SNIPPET_LEN]
    return _UNRESET.format(sha=short, error=error, cleaned=said)


def _proves_before_the_park(context: _AutoRebaseContext | _AutoRebaseRecoveryContext) -> bool:
    """Whether a recovery park that keeps the attempt may go on, once the workflow answered for what a finish captured.

    Asked before the park and not behind the reply, by which time what moved may be
    back. True is no proof where the checkout is gone: what was captured is then
    abandoned on `context.state`, for the park's own write to land.
    False parks nothing, and the next tick's recovery asks again. A refresh's
    own context, ahead of any recovery, has captured nothing to prove.
    """
    proves = context.proves_before_a_park if isinstance(context, _AutoRebaseRecoveryContext) else None
    if proves is None or proves(context):
        return True
    log.warning(
        "issue=#%d auto-rebase recovery: holding rather than parking, since the verification evidence "
        "captured for the landed head could not be retired over what moved under it",
        context.issue.number,
    )
    return False


def _releases_over_the_reset(context: _AutoRebaseContext | _AutoRebaseRecoveryContext, reset_sha: str) -> None:
    """Drop the attempt a landed reset abandoned, and what the reset took the branch off.

    What a recovery owes over the reset is staged first
    (`_AutoRebaseRecoveryContext.settles_over_a_reset`), so it lands in the park's
    one write beside the attempt's release, or neither does.

    An approval naming anything but `reset_sha`, and the permission
    `late_transfer._abandoned_authorization` takes, are for a commit the branch no
    longer stands on, so no push is left to pay either.
    """
    settles = context.settles_over_a_reset if isinstance(context, _AutoRebaseRecoveryContext) else None
    if settles is not None:
        settles()
    attempts._clears_the_attempt(context.state)
    from orchestrator.workflow.stages.implementing import (
        late_approval_reading as _late_approval_reading,
        late_approval_state as _late_approval_state,
        late_records,
        late_transfer,
    )
    if _late_approval_reading._approved_commit(context.state) != reset_sha:
        _late_approval_state._forget_approval(context.state)
    late_transfer._abandoned_authorization(
        late_records._gate(
            context.gh, context.spec, context.issue, context.state,
            context.worktree,
        ),
        reset_sha,
    )


def _resets(
    context: _AutoRebaseContext | _AutoRebaseRecoveryContext, reset_sha: str,
) -> subprocess.CompletedProcess | None:
    """Hard-reset `context`'s checkout to `reset_sha`; git's answer, logged where it failed.

    None, with nothing reset, where the comment no longer spells the attempt
    and its evidence as the tick last confirmed them
    (`checkpoints._still_owns_the_attempt`), or where the checkout is no
    longer proven the issue's own (`checkout_proof._still_its_checkout`).
    """
    if not checkpoints._still_owns_the_attempt(context.gh, context.issue, context.state, "resetting the checkout"):
        return None
    if not checkout_proof._still_its_checkout(
        context.spec, context.issue.number, context.worktree, "resetting the checkout",
    ):
        return None
    reset = commands._git_hardened("reset", "--hard", reset_sha, cwd=context.worktree)
    if reset.returncode:
        log.error(
            "issue=#%d auto-rebase recovery: reset --hard to %s failed: "
            "%s; the awaiting_human park still short-circuits same-tick "
            "handler dispatch but operator inspection of HEAD is needed",
            context.issue.number, reset_sha[:8], (reset.stderr or "").strip(),
        )
    return reset
