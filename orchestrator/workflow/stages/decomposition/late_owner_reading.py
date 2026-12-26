# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Fresh and latched owner-state readings before late-split effects.

An observed close outranks a later reopened issue. A failed or malformed
GitHub reading stays distinct from both an open and a closed owner. Why the
latch is read first, and what each answer costs, is in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The owner read a
finished run has to pass").
"""
from __future__ import annotations

import logging

from orchestrator.workflow.engine import observations as _observations
from orchestrator.workflow.stages.decomposition.late_models import _LateContext, _OwnerState

log = logging.getLogger("orchestrator.workflow")


# The two states a GitHub issue reports. Anything else -- a shape with no
# state on it, an attribute that raised -- is a read that established nothing,
# which is not the same claim as "open".
_OPEN = "open"
_CLOSED = "closed"


def _read_owner(context: _LateContext) -> _OwnerState:
    """Say which of the three answers this issue gives, latch read first.

    The latch is asked ahead of GitHub, since a close a poll latched is the
    one reading a reopen takes off the remote; asking costs no request, so
    every barrier in this mode gets it.

    Otherwise re-fetched rather than read off the snapshot the tick opened
    with, which is the whole point: that snapshot is as old as the run that
    has just finished. The fetch and the state read share one guard, because a
    PyGithub issue is lazy and the request that can fail is as likely to be
    the attribute as the fetch.

    Fails closed twice over. An exception is unreadable, and so is a state
    that is neither of the two GitHub reports.

    A context that asks of the issue it fetched (`_LateContext.owner_holds`)
    is answered HELD wherever that fetch holds an issue it shows open; an
    issue the fetch shows closed is CLOSED whatever controls it carries.
    """
    if _latched_close(context):
        return _OwnerState.CLOSED
    try:
        owner, owner_state = _owner_state(context)
    except Exception:
        log.exception(
            "issue=#%d could not be re-read after its late run finished; "
            "not acting on the verdict this tick",
            context.issue.number,
        )
        return _OwnerState.UNREADABLE
    if owner_state != _CLOSED and context.owner_holds is not None and context.owner_holds(owner):
        log.warning(
            "issue=#%d was held by a control or a relabel as its owner was read again; writing and saying "
            "nothing more this tick",
            context.issue.number,
        )
        return _OwnerState.HELD
    return _answered(context, owner_state)


def _answered(context: _LateContext, owner_state: str) -> _OwnerState:
    """The answer the state GitHub reported gives: open, closed, or -- for any other -- unreadable."""
    if owner_state == _OPEN:
        return _OwnerState.OPEN
    if owner_state == _CLOSED:
        return _OwnerState.CLOSED
    log.error(
        "issue=#%d reported no readable state after its late run finished; "
        "not acting on the verdict this tick",
        context.issue.number,
    )
    return _OwnerState.UNREADABLE


def _latched_close(context: _LateContext) -> bool:
    """Whether a poll observed this issue closed, ending this cycle, and nothing has settled it.

    Said out loud when it answers, because it is the one closed reading that
    no request of this run's would ever show and an operator reading the log
    would otherwise see a cycle end against an issue GitHub reports open. A
    close scoped to a cycle another poller on this host settled and restarted
    from is no reading of this one's owner, which GitHub is asked about instead.
    """
    if not _observations.close_ends(
        context.spec.slug, context.issue.number, context.generation.cycle_id,
        repo_id=context.gh.repo_id,
    ):
        return False
    log.warning(
        "repo=%s issue=#%d was observed closed by a poll that could hand the "
        "reading to no worker; ending cycle %d here rather than asking "
        "GitHub, which a reopen since would answer differently",
        context.spec.slug, context.issue.number, context.generation.cycle_id,
    )
    return True


def _owner_state(context: _LateContext) -> tuple:
    """This issue fetched again, and the state GitHub reports for it right now: `(issue, state)`.

    Both shapes the workflow sees are honored, exactly as the dispatcher's own
    closed check honors them: PyGithub's `state`, and the `closed` flag the
    in-memory double carries. The flag is asked first and only when it is set,
    so a shape that merely lacks it does not read as open on its own.
    """
    owner = context.gh.get_issue(context.issue.number)
    if getattr(owner, "closed", False):
        return owner, _CLOSED
    return owner, getattr(owner, "state", "")
