# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Recover an authorization park without consuming a decision that cannot publish.

A command authorizes one committed candidate. Before handing it to the
publication seam, prove the checkout exists, is clean, and still carries that
commit. An unpublishable checkout leaves the park and command exactly as
found, so restoring it never asks the operator for the same decision twice.
The park and its recovery are in `docs/state-machine.md#pinned-state` ("HITL
park").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.git.verification import status as _worktree_status
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming, paths as _worktree_paths
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import reserved_replies as _reserved_replies
from orchestrator.workflow.stages.implementing import (
    checkout_recovery as _checkout_recovery,
    late_approval_reading as _late_approval_reading,
    late_command as _late_command,
    late_rollback as _rollback,
    state as _state,
)

log = logging.getLogger("orchestrator.workflow")


_AUTHORIZATION_PARK = _reserved_replies.PARK_UNAUTHORIZED_EXEMPTION


def _try_recover_unauthorized_exemption_park(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState
) -> bool:
    """Republish an adjudicated candidate an operator has now authorized.

    False off the park, and where the last word is guidance and nothing is owed,
    which the ordinary resume feeds to the developer. Every other tick of a
    standing park is owned here, since the work is committed already: a
    thread with nothing new and nothing owed is held where it stands without
    a reading or a word, and an unpublishable checkout writes nothing.

    The park flags are deliberately NOT cleared here. The write that records
    the authorization is the write that takes them off, so a tick that could
    not fingerprint the pair leaves the issue exactly as parked as it found
    it, rather than durably unparking an issue nothing published.
    """
    if not _stands_on_the_park(state):
        return False
    # Admitted before the command is read: the publication it licenses
    # measures, records, and pushes the commit in the checkout, so a record or
    # a tree no live work may use refuses with the park and command standing.
    _naming._resolve_branch_name(state, spec, issue.number)
    _worktree_creation._retained_checkout(spec, issue.number, rebasing=True)
    read = _late_command._reads_the_thread(gh, issue, state)
    if _nothing_to_answer(read, state):
        # Guidance is handed back and silence is held.
        return not read.spoke
    wt = _worktree_paths._worktree_path(spec, issue.number)
    unpublishable = _unpublishable_checkout(state, wt)
    if unpublishable:
        log.info(
            "issue=#%d was authorized to publish its adjudicated candidate "
            "and its checkout %s; holding the park and the command as they "
            "stand rather than asking for the same decision twice",
            issue.number, unpublishable,
        )
        return True
    _rollback._publishes_under_the_park(gh, spec, issue, state, read.answer)
    return True


def _stands_on_the_park(state: PinnedState) -> bool:
    """Whether somebody is waiting on this issue for an authorization."""
    return (
        bool(state.get(_pinned_keys.AWAITING_HUMAN))
        and state.get(_pinned_keys.PARK_REASON) == _AUTHORIZATION_PARK
    )


def _nothing_to_answer(
    read: _late_command._Reading, state: PinnedState,
) -> bool:
    """Whether this poll of a standing park has nothing of its own to do.

    False for a command, for a receipt still on the record -- a sentence a
    dying tick never got out -- and for an approval still standing, which is
    a publication still OWED. Each is answered through a fresh reading of the
    candidate, since that is where the terms come from.
    """
    if read.answer is not None:
        return False
    if _late_approval_reading._approved_commit(state):
        return False
    return not state.get(_state._HELD_RECEIPT)


def _unpublishable_checkout(state: PinnedState, worktree) -> str:
    """Why an authorized candidate may not reach the seam yet, or "".

    The checkout has to be on this host, its tree has to be PROVABLY carrying
    nothing loose, and its head has to be the commit this park is about. A
    reading that established nothing is refused beside a tree that is dirty,
    since it is not evidence of a clean one.
    """
    if not worktree.exists():
        return "is not on this host"
    tree = _worktree_status._worktree_status(worktree)
    if not tree.is_clean:
        return (
            "carries work no push would publish" if tree.readable
            else "has a tree this host could not read"
        )
    return _checkout_recovery._off_the_parked_commit(state, worktree)
