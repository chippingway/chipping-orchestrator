# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The report a head this stage rewrote is owed, recorded where the publication receipt proves the rewrite.

What names a rewrite, what becomes of a debt already standing or one the pinned
comment has no room for, and the crashes the record covers, are in
`docs/state-machine.md#_handle_resolving_conflict-label-workflowresolving_conflict`
("Content updates onto the pull request this stage already has").
"""
from __future__ import annotations

import logging

from orchestrator.git.worktrees import naming as _naming
from orchestrator.typed_values import pinned_formats as _formats, pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    report_rewrite_debt as _rewrite_debt,
    report_rewrite_room as _rewrite_room,
)
from orchestrator.workflow.stages.conflicts import (
    models as _models,
    parks as _conflict_parks,
    state as _state,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_publication_state as _late_publication_state,
)

log = logging.getLogger("orchestrator.workflow")


def _owes_the_preamble(sha: str):
    """What a recovered push that precedes a rebase hands the gate to write down.

    The head it publishes and nothing else: it closes no round. A routed hold
    writes it too, ahead of the relabel, and until a receipt names it the field
    asserts nothing.
    """
    return _late_gate_models._Spends(fields=((_state._PREAMBLE_SHA, sha),))


def _records_the_owed_preamble(ctx: _models._ConflictContext, tip: str) -> bool:
    """Record the debt a published preamble's own write left owed; False where its handoff has to wait.

    `tip` is the head the pull request was just fetched standing on. Nothing
    is done until the publication receipt names the preamble's head. Once it
    does, `_records_the_rewrite` answers where the pull request still stands on
    that head, and the field is dropped alone where somebody has since moved the
    pull request off it, since that head is owed nothing.
    """
    owed = _formats.as_hex(ctx.state.get(_state._PREAMBLE_SHA), _formats.COMMIT_LENGTHS)
    if not owed or _late_publication_state._published_commit(ctx.state) != owed:
        return True
    if tip == owed:
        return _records_the_rewrite(ctx, owed)
    log.info(
        "issue=#%d resolving_conflict: PR #%s has moved off %s, which an "
        "earlier push published; it owes that head no report",
        ctx.issue.number, ctx.state.get(_pinned_keys.PR_NUMBER), owed[:8],
    )
    ctx.state.set(_state._PREAMBLE_SHA, None)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)
    return True


def _records_the_rewrite(ctx: _models._ConflictContext, sha: str) -> bool:
    """Write the report debt a push of `sha` leaves; False where the handoff has to wait.

    A standing debt is carried by its owner's rule (`RewriteDebt.retargeted`).
    One that rule refuses is left exactly as it is, and a receipt that proves
    no rewrite records none: both let the round go on. A proved debt the
    comment has no room for does not: the round parks.

    A preamble head still standing on the comment goes whenever the round goes on:
    any head but `sha` is not the one this push left the pull request on.
    """
    before = dict(ctx.state.state_data)
    if not _stages_the_rewrite(ctx, sha):
        return False
    if ctx.state.get(_state._PREAMBLE_SHA) is not None:
        ctx.state.set(_state._PREAMBLE_SHA, None)
    if ctx.state.state_data != before:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
    return True


def _stages_the_rewrite(ctx: _models._ConflictContext, sha: str) -> bool:
    """Stage the debt the receipt proves a push of `sha` left; False where it parked for want of room."""
    rewrite = _published_rewrite(ctx, sha)
    if rewrite is None:
        log.warning(
            "issue=#%d resolving_conflict: the code-publication receipt does "
            "not prove %s a rewrite this stage published; recording no "
            "report debt for it", ctx.issue.number, sha or "an unnamed head",
        )
        return True
    if _rewrite_debt.records_rewrite(ctx.state, rewrite):
        log.info(
            "issue=#%d resolving_conflict: PR #%d stands on %s, rewritten from "
            "%s; it is owed a report of that head",
            ctx.issue.number, rewrite.pr_number, sha[:8], rewrite.previous_head[:8],
        )
        return True
    if _rewrite_room.outgrows_the_comment(ctx.state, rewrite):
        _conflict_parks._park_unrecorded_debt(ctx, sha, rewrite.previous_head)
        return False
    log.warning(
        "issue=#%d resolving_conflict: the report debt standing on PR #%d "
        "cannot be carried onto %s; leaving it as it is",
        ctx.issue.number, rewrite.pr_number, sha,
    )
    return True


def _published_rewrite(
    ctx: _models._ConflictContext, sha: str,
) -> _rewrite_debt.RewriteDebt | None:
    """The rewrite the code-publication receipt proves this stage published as `sha`, or None.

    All three members, each read fail-closed: the commit has to be `sha`, the
    pull request the one the issue pins, and the head it replaced a whole
    commit id -- the head the push was leased against.
    """
    state = ctx.state
    number = _late_publication_state._recorded_pull_request(state)
    previous = _late_publication_state._published_lease(state)
    proved = (
        sha,
        number,
        previous,
        _late_publication_state._published_commit(state) == sha,
        _late_publication_state._published_pull_request(state) == number,
    )
    if not all(proved):
        return None
    return _rewrite_debt.RewriteDebt(
        pr_number=number,
        branch=_naming._resolve_branch_name(state, ctx.spec, ctx.issue.number),
        previous_head=previous,
        rewritten_head=sha,
    )
