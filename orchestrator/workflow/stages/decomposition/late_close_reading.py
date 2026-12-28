# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read owner closure and cycle identity, spell the observed-close receipt, and read completed cleanup.

A cycle being retired can still own an observed close. Unreadable owners
keep their observations until a later pass establishes where the ending stands,
and so do owners whose pinned record admission refuses, whatever their label
and whether they are open again: such a record names no cycle a close would
end, and is never read as one with nothing left to end. The observation and
the sweep it routes are in `docs/state-machine.md#stage-handlers`
("Closed-owner cleanup sweep").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import (
    client as _client,
    issues as _issues,
    pinned_state as _pinned_state,
)
from orchestrator.workflow.engine import (
    observations as _observations,
    record_admission as _record_admission,
    retiring_cycles as _retiring_cycles,
)
from orchestrator.workflow.late_split import (
    endings as _endings,
    state as _late_state,
)
from orchestrator.workflow.stages.decomposition import (
    late_cancellation_reading as _late_cancellation_reading,
)
from orchestrator.workflow.state import (
    WorkflowLabel,
)

log = logging.getLogger("orchestrator.workflow")


# The receipt a poll leaves on the thread for the close it could hand to no
# worker. Scoped to the cycle, because that is the scope of a cancellation: an
# operator who authorizes a restart gets a fresh cycle, and an unscoped receipt
# would end that one too, for a close that happened before it existed.
_OBSERVED_CLOSE_MARKER = (
    "<!--orchestrator-late-close-observed:issue={issue}:cycle={cycle}-->"
)

# The labels that bring a tick back to a CLOSED issue -- the two an
# adjudication runs under and the two an interrupted ending can be left on.
# Nothing else does, so an ending still owed is reachable by wearing one of
# them or by the in-memory observation, and by nothing at all once it wears
# neither.
_SWEPT_LABELS = frozenset(_issues.CLEANUP_ROUTE_LABELS)

# What the settled-cleanup check and the live-cycle probe do over a record
# admission refuses.
_CLEANUP_READING_KEPT = f"keeping the observation its cleanup was routed by, {_record_admission.LEFT_STANDING}"
_POLL_READING_KEPT = f"keeping the observation the poll took, {_record_admission.LEFT_STANDING}"


def _cleanup_settled(
    gh: _client.GitHubClient, spec: _config_models.RepoSpec, issue_number: int,
) -> bool | None:
    """Whether the ending a cleanup pass was routed for is actually over, or None.

    True also where something else brings a tick back: an owner open again, or
    one still wearing a swept label.

    None is a read that established nothing, failed or refused
    -- which the caller keeps the reading on without calling the ending owed:
    its reader has already said why. False is an ending still owed.
    """
    try:
        reading = _owner_reading(gh, issue_number)
    except Exception:
        log.exception(
            "repo=%s issue=#%d could not be read back after its cleanup "
            "pass; holding the observation, since nothing establishes the "
            "ending finished", spec.slug, issue_number,
        )
        return None
    issue, state = reading
    if _record_admission.refuses(state, _CLEANUP_READING_KEPT):
        return None
    if not _issues.issue_is_closed(issue):
        return True
    if gh.workflow_label(issue) in _SWEPT_LABELS:
        return True
    return _ending_is_over(gh, issue, state)


def _owner_reading(
    gh: _client.GitHubClient, issue_number: int,
) -> tuple[Issue, _pinned_state.PinnedState]:
    """The issue and the record a question about its ending is asked of.

    One reading rather than two, because the two answers have to agree: an
    owner refetched before the record and judged against a record written
    after it would be told about a close, a settlement, or a terminal that
    belongs to the other half.
    """
    issue = gh.get_issue(issue_number)
    return issue, gh.read_pinned_state(issue)


def _ending_is_over(
    gh: _client.GitHubClient, issue: Issue, state: _pinned_state.PinnedState,
) -> bool:
    """Whether one closed owner's record shows nothing of its cycle left.

    Three things in the order they become true, because a pass that stopped
    at any of them left the next one work to do: the cancellation is marked,
    every obligation the ledger holds is settled, and the terminal that says
    so is on the issue. The last is asked of GitHub rather than of the record
    -- the label is the write that takes an owner out of the sweep, and the
    terminal the record notes as decided or confirmed says nothing of whether
    that label still stands on the issue now.

    A record with no cycle at all is over by definition: an umbrella the
    initial decomposer made never had one, and a retirement that dropped one
    is an ending that already ran. A record admission refuses reads back with
    no cycle too, and is neither, which is why `_cleanup_settled` refuses it
    before asking this.
    """
    generation = _late_state.read_late_generation(state)
    if not generation.is_present:
        return True
    if not generation.cancelled or _late_cancellation_reading._outstanding(generation):
        return False
    return gh.workflow_label(issue) == WorkflowLabel.REJECTED


def _ending_cycle(
    spec: _config_models.RepoSpec,
    issue_number: int,
    state: _pinned_state.PinnedState,
) -> int | None:
    """Which cycle a close observed now would end on this issue's record, if any.

    The record's own answer, and -- for the one window where the record has
    none -- the cycle a worker on this very issue is retiring RIGHT NOW.

    A close this process already holds scoped to the very cycle the record
    says a retirement dropped answers the same way.

    None for a cycle already marked over as well as for no cycle at all:
    the ending is already on the record and the sweep its label names is
    what runs it, so the reading buys nothing a later pass has not got.

    None, too, for a record admission refused: it reads back with no cycle,
    and neither a retirement in flight nor a scope this process holds stands
    in for the one it does not name. That None is no record saying there is
    nothing to end, so a caller that would drop the reading on it asks
    admission first (`record_admission.refuses`).
    """
    generation = _late_state.read_late_generation(state)
    if generation.cancelled or not state.supported:
        return None
    if generation.is_present:
        return generation.cycle_id
    retiring = _retiring_cycles.cycle_being_retired(spec.slug, issue_number)
    if retiring is not None:
        return retiring
    retired = _endings.read_retired_cycle(state)
    if retired is not None and _observations.close_scope(spec.slug, issue_number) == retired:
        return retired
    return None


def _observed_close_marker(issue_number: int, cycle_id: int) -> str:
    """The receipt one cycle's observed close is stamped with."""
    return _OBSERVED_CLOSE_MARKER.format(issue=issue_number, cycle=cycle_id)


def _owns_a_live_cycle(
    gh: _client.GitHubClient, spec: _config_models.RepoSpec, issue_number: int,
) -> bool | None:
    """Whether this issue's record carries a cycle a close would end, or None.

    Three answers rather than two, and the third is what keeps the reading
    safe. False is the record positively saying there is nothing to end -- no
    cycle, or one already marked -- and a record whose cycle a worker is
    retiring right now is not saying that at all, so the retirement window is
    part of the question. None is a read that established NOTHING, which is
    not the same claim, and the caller keeps the observation it latched
    rather than dropping it on a request that failed -- or on a record
    admission refused, which says nothing either way.
    """
    try:
        state = gh.read_pinned_state(gh.get_issue(issue_number))
    except Exception:
        log.exception(
            "repo=%s issue=#%d could not be read for a late cycle a close "
            "would end; keeping the observation the poll took",
            spec.slug, issue_number,
        )
        return None
    if _record_admission.refuses(state, _POLL_READING_KEPT):
        return None
    return _ending_cycle(spec, issue_number, state) is not None
