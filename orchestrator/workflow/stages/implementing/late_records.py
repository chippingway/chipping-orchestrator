# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Construct gate calls and mint reportable candidate generations.

A new generation advances durable identities, carries inherited scope and
lineage, and freezes the threshold read for this attempt. Post-publication
provenance is applied only when the generation does not already carry it.

The identity and frozen fields a generation is minted with are in
`docs/state-machine.md#pinned-state` ("Late generation state").
"""
from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.workflow.late_split import (
    endings as _endings,
    identity as _identity,
    lineage as _lineage,
    phases as _late_phases,
)
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.late_split.publication import PublicationContext
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_identity_reading as _late_identity_reading,
)

log = logging.getLogger("orchestrator.workflow")


def _gate(
    gh: _client.GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: _pinned_state.PinnedState,
    worktree: Path,
) -> _late_gate_models._Gate:
    """The subject one gate call is about, from what its caller was handed.

    A factory rather than five keywords at each site: every owner in this
    domain opens by building one, and spelling the same five fields out again
    each time is how one of them ends up carrying a different worktree from
    the checkout it is reading.
    """
    return _late_gate_models._Gate(
        gh=gh, spec=spec, issue=issue, state=state, worktree=worktree,
    )


def _minted(
    gate: _late_gate_models._Gate,
    recorded: LateGeneration,
    candidate_sha: str,
    base_sha: str,
) -> LateGeneration:
    """The generation this freeze records, under identities nothing reused.

    The readings a retry has already lost travel with the candidate, and a
    candidate that moved starts its own count at zero.
    """
    return replace(
        _identified(gate, recorded),
        candidate_sha=candidate_sha,
        base_sha=base_sha,
        threshold=config.MAX_ADDED_LINES,
        additions=None,
        **_late_identity_reading._misses_of(recorded, candidate_sha),
    )


def _identified(gate: _late_gate_models._Gate, recorded: LateGeneration) -> LateGeneration:
    """The identities and the lineage a record of this attempt is joined by.

    Everything a record needs to be correlatable and nothing about a commit,
    so a failure taken before either end of the diff was established is still
    reportable under the cycle a later freeze writes.
    """
    ancestry = _lineage.read_late_ancestry(gate.state)
    root, depth = _late_identity_reading._lineage_of(gate, recorded, ancestry)
    return _entered(gate, replace(
        recorded,
        cycle_id=recorded.cycle_id or _identity.next_identity(
            _endings.read_retired_cycle(gate.state),
        ),
        generation=_identity.next_identity(recorded.generation),
        root_issue=root,
        current_issue=gate.issue.number,
        lineage_depth=depth,
        scope=recorded.scope or ancestry.scope,
        phase=_late_phases.LatePhase.MEASURING,
    ))


def _entered(gate: _late_gate_models._Gate, generation: LateGeneration) -> LateGeneration:
    """Stamp the publication this call was entered on onto one record.

    A call entered with no publication frozen stamps nothing, and that
    absence IS the answer: a record with no group describes an entry with no
    publication frozen, which is what every record written from the implementing seam
    is and what a live pinned comment already says without having been
    migrated to say it.

    A record that already carries a WHOLE group is left exactly as it is, and
    that is a refusal rather than an optimization: the evidence a generation
    was frozen against is the evidence it is reconciled against, and a stamp
    that replaced it would let a reading taken over one publication be settled
    against another. The caller proves the two agree before anything reaches
    here -- a group that disagrees, or one too damaged to compare, refuses the
    tick outright -- so the only thing this can be asked to overwrite is a
    group identical to what it holds.
    """
    if gate.entry is None or generation.publication.is_complete:
        return generation
    return replace(
        generation, publication=PublicationContext.enter(
            stage=gate.entry.stage,
            pr_number=gate.entry.pr_number,
            published_sha=gate.entry.published_sha,
        ),
    )


def _named(
    gate: _late_gate_models._Gate, recorded: LateGeneration, candidate_sha: str,
) -> LateGeneration:
    """The record an attempt that NAMED a commit is retried under.

    A reading can fail with an id in hand: a revision that resolved and would
    not peel is the commonest, and the id it resolved to is the only record of
    which commit the attempt was about. Minting a generation around it is what
    turns "we could not read something" into "we could not read THIS", which
    is the difference between a retry that asks for one exact object and one
    that proves whatever the checkout points at by then.

    An attempt that named nothing, and one whose id the record already
    carries, are both left as they are: the first has no commit to mint
    around, and the second is already the record the retry will read.
    """
    if not candidate_sha or recorded.candidate_sha == candidate_sha:
        return _reportable(gate, recorded)
    return _minted(gate, recorded, candidate_sha, "")


def _reportable(gate: _late_gate_models._Gate, recorded: LateGeneration) -> LateGeneration:
    """The identity a failure is reported under, minted where none is usable.

    A damaged identity, or one naming another issue, is minted in its place.
    Minted identities are not persisted; why is on
    `docs/observability.md#audit-event-log-event_log_path` ("Late-split
    records (both sinks)").
    """
    if _late_identity_reading._unusable_identity(gate, recorded) is None:
        return recorded
    return _identified(gate, recorded)
