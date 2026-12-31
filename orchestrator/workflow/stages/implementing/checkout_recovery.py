# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Whether a checkout is back on the commit its park was taken over.

`_restored_checkout` asks the same two things `checkout_guards` refuses on,
since a proof narrower than the refusal it answers would republish straight
back into it. `_off_the_parked_commit` asks an authorization park's checkout
which commit it stands on. What either answer licenses is the caller's.

See `docs/workflow.md#the-size-gate-and-the-late-adjudication` ("The size gate a committed candidate passes").
"""
from __future__ import annotations

import logging
from pathlib import Path

from github.Issue import Issue

from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.verification import status as _worktree_status
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.workflow.late_split import exemption_reading as _exemption_reading, overrides as _overrides
from orchestrator.workflow.stages.implementing import state as _state

log = logging.getLogger("orchestrator.workflow")

_HEAD = "HEAD"


def _restored_checkout(
    issue: Issue, state: PinnedState, worktree: Path,
) -> str:
    """The approved commit this checkout is back on, or "" if it is not.

    A checkout not back says nothing on the thread.
    """
    approved = _formats.as_hex(
        state.get(_state._APPROVED_SHA), _formats.COMMIT_LENGTHS,
    )
    if not approved:
        return ""
    proved = _measurement_commits._prove_candidate_commit(worktree, _HEAD)
    if not (proved.is_frozen and proved.sha == approved):
        log.debug(
            "issue=#%s is still not on the approved commit %s; leaving the "
            "park where it is", issue.number, approved,
        )
        return ""
    if _worktree_status._worktree_status(worktree).is_clean:
        return approved
    log.debug(
        "issue=#%s is back on the approved commit %s but its tree is not "
        "provably clean; leaving the park where it is",
        issue.number, approved,
    )
    return ""


def _off_the_parked_commit(state: PinnedState, worktree) -> str:
    """Why this checkout is not the commit the authorization park is about, or "".

    The seam past that park measures what the checkout is standing on, so a
    head off the parked commit could be published on its own count, under a
    command that named a different one. A record naming NO commit is held too,
    since the seam would then judge whatever the checkout had become.
    """
    parked_over = _the_parked_candidate(state)
    if not parked_over:
        return "stands over a commit nothing on the record names"
    proved = _measurement_commits._prove_candidate_commit(worktree, _HEAD)
    if not proved.is_frozen:
        return "has a head this host could not read"
    if proved.sha != parked_over:
        return f"has moved off the authorized commit {parked_over}"
    return ""


def _the_parked_candidate(state: PinnedState) -> str:
    """The one commit this park's publication is about, or "" if none is.

    The recorded override first, and the exemption behind it for a park no
    authorization has reached yet; why in that order is in
    `docs/state-machine.md#pinned-state` ("Pinned state", under its HITL park).
    """
    authorized = _overrides.read_publication_override(state)
    if authorized is not None:
        return authorized.publication.candidate_sha
    return _exemption_reading.read_exemption(state) or ""
