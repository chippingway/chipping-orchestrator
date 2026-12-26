# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Settle and report late-split cleanup, and guard a parent's hand-off on its debts.

A pass persists only changed resource states while reporting attempted
failures. The umbrella's terminal requires all obligations and the superseded
publication to settle; damaged identities with uncorrelated obligations remain
held, while a record a retirement left is held only on a ledger it cannot read
or on what it still owes. A `blocked` parent whose children all resolved is the
other hand-off, held on the same terms bar the publication, and on a consumer
ledger it cannot read. Both hand-offs are in
`docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a cleared
split actually does").
"""
from __future__ import annotations

import logging
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.late_split import (
    endings as _endings,
    events as _events,
    obligations as _obligations,
    state as _late_state,
    telemetry as _telemetry,
)
from orchestrator.workflow.late_split.models import LateFailure, LateGeneration
from orchestrator.workflow.stages.decomposition import (
    late_cleanup_reading as _late_cleanup_reading,
    late_cleanup_state as _late_cleanup_state,
    late_publication as _late_publication,
    late_reclamation as _late_reclamation,
)
from orchestrator.workflow.stages.decomposition.models import _ChildScan
from orchestrator.workflow.state import stage_name

log = logging.getLogger("orchestrator.workflow")

# The typed failure each refused reclamation is reported under. The plan pull
# request is here rather than beside the cancellation that settles it, because
# what reports it is the emission below: a kind this map does not carry is an
# entry no sink could name the failure of.
_FAILURES = MappingProxyType({
    _late_cleanup_state._BRANCH: LateFailure.BRANCH_CLEANUP_FAILED,
    _late_cleanup_reading._SNAPSHOT: LateFailure.SNAPSHOT_DELETE_FAILED,
    _obligations.LateResourceKind.PLAN_PR: LateFailure.PR_RECONCILE_FAILED,
})

# What a parent's return to its own work is held on when the consumer ledger
# itself cannot be read. It names no consumer because there is none to name --
# only the fact that who the ref was preserved for is unknown.
_UNREADABLE_CONSUMERS = "a consumer ledger this orchestrator cannot read"


def _settle(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    scan: _ChildScan,
) -> LateGeneration:
    """Settle what this issue owes right now, and answer the record it leaves.

    The write is behind what MOVED, not behind what was attempted.

    `scan` is whatever the caller already read this visit -- the umbrella's
    or the blocked parent's children, or the sweep's consumers -- and it only
    ever saves a request.
    Who a held ref is proved against is the ledger's answer, so a consumer
    the scan was not asked about, the original a replaced manifest orphaned
    included, is read afresh before anything is taken.
    """
    walk = _late_cleanup_state._Pass(
        gh=gh, spec=spec, issue=issue, state=state, scan=scan,
    )
    settled = _late_reclamation._reclaimed(walk, _late_state.read_late_generation(state))
    if settled.moved:
        walk.persist(settled.generation)
    if settled.attempted:
        _report(gh, issue, settled, stage=stage_name(gh.workflow_label(issue)))
    return settled.generation


def _settled_for_terminal(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    scan: _ChildScan,
) -> bool:
    """Whether this umbrella may complete, settling what it still owes.

    The caller is the umbrella's all-children-resolved branch, and the answer
    is a decision rather than a report: False keeps the parent open on
    `workflow:umbrella` for its next dependency poll to ask again, which is
    what makes an unreclaimed remote loud instead of silent. An issue with no
    recorded generation owes nothing and answers without a write.
    """
    generation = _late_state.read_late_generation(state)
    if not generation.is_present:
        return _owes_nothing_uncorrelated(issue, state, generation)
    settled = _settle(gh, spec, issue, state, scan)
    held = _late_cleanup_reading._blocking(settled) + _unsettled_publication(gh, issue, settled)
    if not held:
        return True
    # Said on every dependency poll that holds, because a hold with nothing
    # attempted writes nothing and emits nothing: an umbrella that will not
    # close and never says why is the one shape an operator cannot act on.
    log.info(
        "issue=#%d holds its terminal on: %s", issue.number, ", ".join(held),
    )
    return False


def _settled_before_implementation(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    scan: _ChildScan,
) -> bool:
    """Whether a `blocked` parent may go back to its own implementation.

    The umbrella terminal's settlement, without its publication question and
    also held on a consumer ledger it cannot read; the branch half is settled
    all the same.
    False keeps the parent on `blocked`, whose next dependency poll asks
    again, and says what it waits on. A record with no cycle identity is held
    to exactly what holds the umbrella's terminal -- see
    `_owes_nothing_uncorrelated` -- and an issue that never entered the late
    gate owes nothing and answers without a request.
    """
    generation = _late_state.read_late_generation(state)
    if not generation.is_present:
        return _owes_nothing_uncorrelated(issue, state, generation)
    settled = _settle(gh, spec, issue, state, scan)
    held = _late_cleanup_reading._blocking(settled)
    if settled.obligations.opaque_consumers is not None:
        held = (*held, _UNREADABLE_CONSUMERS)
    if held:
        log.info(
            "issue=#%d holds its return to implementation on: %s", issue.number, ", ".join(held),
        )
    return not held


def _unsettled_publication(
    gh: GitHubClient, issue: Issue, generation: LateGeneration,
) -> tuple[str, ...]:
    """What holds a terminal when the change a split closed has come back.

    Empty for everything that never had a publication, and no request is spent
    on any of them -- which is every umbrella the initial decomposer made and
    every split entered before the first push.
    """
    undone = _late_publication._publication_undone(gh, issue, generation)
    return (undone,) if undone else ()


def _owes_nothing_uncorrelated(
    issue: Issue, state: PinnedState, generation: LateGeneration,
) -> bool:
    """Whether an issue with no cycle identity may still be handed on.

    True where neither ledger carries anything, and over a record a retirement
    left while both its ledgers are readable and owe nothing; any other entry
    holds the issue where it stands.
    """
    owed = generation.obligations
    if not (owed.resources or owed.consumers or owed.is_opaque):
        return True
    retired = _endings.read_retired_cycle(state) is not None
    if retired and not owed.is_opaque and not _late_cleanup_reading._blocking(generation):
        return True

    log.error(
        "issue=#%d still records external obligations under a damaged late "
        "identity; holding it where it stands rather than handing it on over them",
        issue.number,
    )
    return False


def _report(
    gh: GitHubClient,
    issue: Issue,
    settled: _late_cleanup_state._Reclamation,
    *,
    stage: str | None,
) -> None:
    """Say on both sinks what each attempted reclamation changed.

    One `late_cleanup` per obligation whose recorded state MOVED, carrying the
    state the record now gives it, and a warning on every visit for each entry
    short of `reconciled`.
    """
    for moved in settled.moved:
        _emit_cleanup(gh, settled.generation, moved, stage)
    for entry in settled.entries:
        if entry.resource_state != _obligations.LateResourceState.RECONCILED:
            log.warning(
                "issue=#%d still owes the remote %s %r (%s); it is retried "
                "on every visit until it is reclaimed",
                issue.number,
                entry.kind,
                entry.target,
                entry.resource_state,
            )


def _emit_cleanup(
    gh: GitHubClient,
    generation: LateGeneration,
    entry: _obligations.LateResource,
    stage: str | None,
) -> None:
    """Report what happened to one external resource, on both sinks."""
    if entry.resource_state == _obligations.LateResourceState.FAILED:
        _telemetry.emit_late_event(
            gh,
            _events.LateEvent(
                family=_events.LateEventFamily.FAILURE,
                failure=_FAILURES[entry.kind],
            ),
            generation,
            stage=stage,
        )
    _telemetry.emit_late_event(
        gh,
        _events.LateEvent(
            family=_events.LateEventFamily.CLEANUP,
            resource=entry,
        ),
        generation,
        stage=stage,
    )
