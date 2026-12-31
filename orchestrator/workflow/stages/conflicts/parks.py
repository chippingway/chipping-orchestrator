# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Conflict parks and the durable reason that distinguishes them.

Transient refusals cannot replace a question already waiting on a human.
A repeated refusal can suppress its notice while still persisting the state
that this pass owes. Which reasons are transient, and why each is said once, is in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`
("Content updates onto the pull request this stage already has").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import guards as _guards
from orchestrator.workflow.stages.conflicts import models as _models, state as _state

log = logging.getLogger("orchestrator.workflow")

_UNRECORDED_DEBT_PARK = (
    "{mentions} `{head}` is on the pull request, published by this stage over "
    "`{previous}`, and the report debt that head is owed does not fit on this "
    "issue's pinned state comment. Handed to `workflow:validating` without it, "
    "the reviewer road would be given the report of the head it replaced, so "
    "the round stops here with its push recorded and nothing counted. Remove "
    "records this issue no longer needs from the pinned state comment; the "
    "next tick records the debt before anything else and hands the round on."
)


def _park_conflict(
    ctx: _models._ConflictContext, message: str, *, reason: str,
    once: bool = False,
) -> None:
    """Park awaiting human and persist pinned state.

    The reason is recorded as well as emitted, because decisions past the park
    are made on it, among them whether the tick that finds it standing waits
    for a human or retries what failed.

    A refusal `_says_nothing_new` answers for writes the state with no notice
    and leaves the standing reason; `once` asks it of one under that same reason.
    """
    if _says_nothing_new(ctx.state, reason, once=once):
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return
    _guards._park_awaiting_human(
        ctx.gh, ctx.issue, ctx.state, message, reason=reason, keep_reason=True,
    )
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)


def _says_nothing_new(
    state: PinnedState, reason: str, *, once: bool,
) -> bool:
    """Whether this refusal is written with no notice of its own.

    One under the reason already recorded, which `once` asks for: no reply clears
    one of these, so a later tick may meet the same refusal with nothing new to say.

    And a transient refusal over a park a human owes an answer to, whose
    reason it may not replace.
    """
    if once and state.get(_pinned_keys.PARK_REASON) == reason:
        return True
    return reason in _state._TRANSIENT_PARKS and _waits_on_a_human(state)


def _waits_on_a_human(state: PinnedState) -> bool:
    """Whether this issue is parked under a reason that is not one of the transient ones.

    The awaiting-human flag alone does not say it: every park this stage takes
    sets it, including the transient ones no reply could address, which the
    durable reason tells apart.
    """
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return False
    return state.get(_pinned_keys.PARK_REASON) not in _state._TRANSIENT_PARKS


def _park_unreadable_head(ctx: _models._ConflictContext) -> None:
    """Park a round whose checkout could not name the head it begins at, before anything is rebased or resumed."""
    spec = ctx.spec
    log.error(
        "issue=#%d resolving_conflict: could not read the head its worktree "
        "stands on; refusing to rebase or resume over a checkout nobody read",
        ctx.issue.number,
    )
    _park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} nothing could read the commit this issue's "
        f"worktree stands on, so `git rebase {spec.remote_name}/"
        f"{spec.base_branch}` was not run and no dev session was resumed. "
        "That commit is the head every exit of this round leases its "
        "force-push against, and a push with no lease behind it adopts "
        "whatever the pull request has moved to and overwrites it. Nothing "
        "was pushed and nothing was discarded. Repair the checkout and the "
        "next tick rebases it again.",
        reason=_state._REASON_UNREADABLE_HEAD,
        once=True,
    )


def _park_unreadable_worktree(ctx: _models._ConflictContext) -> None:
    """Park a tick whose checkout could not say what it is carrying, before it is published from or resumed over."""
    log.error(
        "issue=#%d resolving_conflict: could not read what its worktree is "
        "carrying; refusing to publish from or resume over a checkout whose "
        "status nobody read",
        ctx.issue.number,
    )
    _park_conflict(
        ctx,
        f"{config.HITL_MENTIONS} nothing could read what this issue's "
        "worktree is carrying, so nothing was pushed from it and no dev "
        "session was resumed over it. A reading that established nothing "
        "names no paths, which is exactly what a clean tree names too -- and "
        "taken as clean, a checkout with uncommitted edits is published as a "
        "commit that silently omits them. Nothing was pushed and nothing was "
        "discarded. Repair the checkout so its status reads, and the next "
        "tick carries on.",
        reason=_state._REASON_UNREADABLE_WORKTREE,
        once=True,
    )


def _park_unrecorded_debt(
    ctx: _models._ConflictContext, head: str, previous: str,
) -> None:
    """Hold a proved rewrite's handoff whose report debt the pinned comment has no room for."""
    log.error(
        "issue=#%d resolving_conflict: the report debt %s owes does not fit "
        "on the pinned state comment; holding the hand to validating",
        ctx.issue.number, head,
    )
    _park_conflict(
        ctx,
        _UNRECORDED_DEBT_PARK.format(
            mentions=config.HITL_MENTIONS, head=head, previous=previous,
        ),
        reason=_state._REASON_UNRECORDED_DEBT,
        once=True,
    )


def _left_unparked(ctx: _models._ConflictContext) -> None:
    """Stage the drop of a counted round's park, so `validating` is not handed an issue that reads as waiting."""
    ctx.state.clear_park()
