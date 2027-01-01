# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The notice a `ready` reroute owes its thread, looked for by its receipt before it is said.

Which tick says it, what stops it, and when it is abandoned are in
`docs/state-machine.md#_handle_ready-label-workflowready--workflowimplementing` ("`_handle_ready`").
A record carrying no receipt of the minted shape -- a hand edit -- names nothing to look for, and
its notice is said; a member of any other shape reads as naming no child and no missing baseline.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.engine import comments as _comments, delivery_receipts as _receipts
from orchestrator.workflow.stages.decomposition import ready_readings as _readings, state as _state

log = logging.getLogger("orchestrator.workflow")

# The members of the reroute record: the children the reset stopped tracking,
# whether no baseline stood to compare against, and the notice's receipt.
_ORPHANS = "orphans"

_UNBASELINED = "unbaselined"

_RECEIPT = "receipt"

# The hidden marker the notice carries its receipt in, closed right after the
# receipt so no receipt that is a prefix of another claims a comment.
_RECEIPT_MARKER = "<!--orchestrator-ready-reroute:receipt={receipt}-->"

_CHANGED_NOTICE = ":pencil2: issue content changed; re-running decomposer against the updated body."

_UNBASELINED_NOTICE = (
    ":pencil2: this issue's record carries no baseline of the requirements it was created with, so nothing "
    "proves they still say what its split cut it for; re-running decomposer against the current body."
)

_ORPHANED = (
    " The previously-tracked children ({orphans}) will be ORPHANED -- the orchestrator no longer tracks "
    "them; please close any that no longer apply to the updated requirements."
)


def changed(orphans: list) -> str:
    """The notice a reset over changed requirements earns, naming the children it orphaned."""
    if not orphans:
        return _CHANGED_NOTICE
    return _CHANGED_NOTICE + _ORPHANED.format(orphans=_state._issue_ref_list(orphans))


def minted(orphans: list, *, unbaselined: bool) -> dict:
    """The reroute record a reset lands with: the children it orphans, why it ran, and a fresh receipt."""
    return {_ORPHANS: orphans, _UNBASELINED: unbaselined, _RECEIPT: _receipts.mint()}


def says(gh: GitHubClient, issue: Issue, state: PinnedState, owed: object, comments: list) -> bool:
    """Say the notice the reroute recorded as `owed`, unless `comments` already carries it; whether it is settled.

    False only where the issue is held (`ready_readings.held`), with nothing
    said, whether or not the notice is already on the thread. A post that fails
    is logged and answered True, so a thread that takes no comment never holds
    the reroute. A post's ledger entry is staged on `state` alone.
    """
    if _readings.held(gh, issue):
        return False
    recorded = owed if isinstance(owed, dict) else {}
    marker = _marker(recorded)
    if marker and _readings.found(gh, state, comments, marker) is not None:
        return True
    try:
        _comments._post_issue_comment(
            gh, issue, state, f"{_rendered(recorded)}\n\n{marker}".rstrip(),
        )
    except Exception:
        log.exception(
            "issue=#%d could not announce its reroute to decomposing; the reroute stands unannounced",
            issue.number,
        )
    return True


def _marker(recorded: dict) -> str:
    """The hidden marker carrying the receipt `recorded` names; empty where it names none of the minted shape."""
    receipt = recorded.get(_RECEIPT)
    if _receipts.well_formed(receipt):
        return _RECEIPT_MARKER.format(receipt=receipt)
    return ""


def _rendered(recorded: dict) -> str:
    """What the reroute recorded tells the thread: why it ran, and the children it orphaned."""
    named = recorded.get(_ORPHANS)
    if not isinstance(named, list):
        named = []
    orphans = [number for number in named if _state._names_an_issue(number)]
    if recorded.get(_UNBASELINED) is not True:
        return changed(orphans)
    if not orphans:
        return _UNBASELINED_NOTICE
    return _UNBASELINED_NOTICE + _ORPHANED.format(orphans=_state._issue_ref_list(orphans))
