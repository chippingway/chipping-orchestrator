# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Prove the recorded generation and its frozen commits before adjudication can act.

The record must name this issue and contain the identities and commits its
prompt and telemetry use. The local checkout must then prove both ends of
that frozen diff. A failed proof parks before any pull-request hold or agent
spawn, leaving the recorded candidate available for an operator to restore.
After a run, the mutation check requires the same head and a readable clean
tree before its answer can be used. Why each is proved before any effect is
in `docs/workflow.md#the-size-gate-and-the-late-adjudication` ("What a late
adjudication is asked, and what it may answer").
"""
from __future__ import annotations

import logging
from pathlib import Path

from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.verification import probes as _verification_probes, status as _worktree_status
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.typed_values import pinned_formats as _formats
from orchestrator.workflow.late_split import validation as _late_validation
from orchestrator.workflow.late_split.models import (
    LateFailure,
    LateGeneration,
)
from orchestrator.workflow.stages.decomposition import (
    late_outcome as _late_outcome,
    late_park_state as _late_park_state,
    late_parks as _late_parks,
)
from orchestrator.workflow.stages.decomposition.late_models import (
    _LateContext,
)

log = logging.getLogger("orchestrator.workflow")


_INCOMPLETE_PARK = (
    "this issue records an oversized committed candidate that cannot be "
    "adjudicated: {reason}. Nothing was spawned and no pull request was "
    "touched. The recorded generation has to be repaired -- what an agent "
    "would be shown is derived from those fields, and a diff taken against a "
    "commit nobody froze is not a reading of this candidate."
)


_MISSING_OBJECTS_PARK = (
    "this issue's frozen pair is not on this host: {missing} cannot be read "
    "here. Nothing was held on a pull request and no late decomposer was "
    "spawned -- an agent shown a diff between commits this checkout does not "
    "have would answer about nothing, and that answer would be recorded as a "
    "verdict on the candidate. Restore the worktree at the recorded commit "
    "rather than re-running the developer; the recorded commits are the "
    "evidence, and a fresh checkout is not them."
)


_MISSING_WORKTREE_PARK = (
    "the committed candidate for this issue is not on this host: its "
    "worktree is gone, and the frozen commit cannot be adjudicated without "
    "it. Restore the worktree on this host rather than re-running the "
    "developer -- the recorded commit is the evidence, not the current head."
)


def _holds_the_objects(context: _LateContext) -> bool:
    """Prove this host really has the two commits the record names.

    A gone checkout, an unpeelable candidate, and a missing base each park
    before any hold or spawn, naming the worktree rather than another run: the
    recorded commits are the evidence, and a fresh checkout somewhere else is
    not them.
    """
    worktree = _worktree_paths._worktree_path(
        context.spec, context.issue.number,
    )
    if not worktree.exists():
        _late_parks._park(
            context, _MISSING_WORKTREE_PARK,
            reason=_late_park_state.PARK_WORKTREE_MISSING,
        )
        return False
    missing = _absent_object(context, worktree)
    if missing is None:
        return True
    log.error(
        "issue=#%d records a frozen pair this host cannot show (%s); parking "
        "rather than holding a pull request or spawning over it",
        context.issue.number, missing,
    )
    _late_outcome._emit_failure(context, LateFailure.MEASUREMENT_FAILED)
    _late_parks._park(
        context, _MISSING_OBJECTS_PARK.format(missing=missing),
        reason=_late_park_state.PARK_EVIDENCE_MISSING,
    )
    return False


def _absent_object(context: _LateContext, worktree: Path) -> str | None:
    """Which end of the frozen pair this checkout cannot show, or None.

    Named rather than counted, because the two are repaired differently: a
    candidate is work that has to come back with its branch, while a base is
    an object a fetch can still bring.

    What the fetch said for itself is logged rather than named, because the
    two readers want different things: the park tells a human which end to
    restore, while the transport's own line is for the operator following the
    plumbing beside it and would only crowd the instruction out.
    """
    generation = context.generation
    candidate = _measurement_commits._prove_candidate_commit(
        worktree, generation.candidate_sha,
    )
    if not candidate.is_frozen:
        return f"candidate {generation.candidate_sha}"
    base = _measurement_commits._base_object_present(
        context.spec, worktree, generation.base_sha,
    )
    if base.present:
        return None
    log.error(
        "issue=#%d cannot read base %s here: %s",
        context.issue.number, generation.base_sha, base.detail,
    )
    return f"base {generation.base_sha}"


def _has_frozen_evidence(context: _LateContext) -> bool:
    """Prove this generation is one that may be acted on, or park loudly.

    Nothing is emitted for the refusal. A record with no usable identity is
    exactly what the sinks may not carry, so the report is the park and the
    log line, which name the field and not its content.
    """
    unusable = _incomplete_evidence(context.generation, context.issue.number)
    if unusable is None:
        return True
    log.error(
        "issue=#%d has an oversized late generation that cannot be "
        "adjudicated (%s); parking rather than spawning",
        context.issue.number, unusable,
    )
    _late_parks._park(
        context,
        _INCOMPLETE_PARK.format(reason=unusable),
        reason=_late_park_state.PARK_INCOMPLETE,
    )
    return False


def _incomplete_evidence(
    generation: LateGeneration, issue_number: int,
) -> str | None:
    """Why this generation may not be adjudicated here, or None if it may.

    The domain's own record gate answers the first part -- the identities a
    later record is correlated by, and the shape of every field one would
    carry. Both frozen commits are required beside it: they are optional to
    that gate because a restart's fresh cycle has deliberately let them go,
    and they are not optional here, because they are the two ends of the diff
    this whole adjudication is about.

    The last part is the one the gate cannot ask, because it does not know
    which issue is being adjudicated: the record has to name THIS issue.
    """
    try:
        _late_validation.check_generation(generation)
    except _formats.InvalidLateValue as refused:
        return str(refused)
    if not generation.candidate_sha or not generation.base_sha:
        return "the frozen candidate and base commits are not both recorded"
    if generation.current_issue != issue_number:
        return f"it was recorded against issue #{generation.current_issue}"
    return None


_MOVED_HEAD_PARK = (
    "the late decomposer was read-only, but the candidate worktree is no "
    "longer on the frozen commit {frozen}. Its verdict is not being used. "
    "Put the worktree back on that commit before resuming -- the recorded "
    "SHA is the evidence every later step acts on, and whatever HEAD points "
    "at now is not it."
)


_DIRTY_TREE_PARK = (
    "the late decomposer was read-only, but it left changes in the candidate "
    "worktree (or the tree could not be read). Its verdict is not being "
    "used. Clean the worktree back to the frozen commit {frozen} before "
    "resuming, so the candidate a later step publishes is the one that was "
    "measured."
)


def _candidate_mutation(
    generation: LateGeneration, worktree: Path,
) -> str | None:
    """The park a worktree the read-only agent changed earns, or None.

    Both halves are proved rather than assumed: HEAD has to still BE the
    frozen commit, and an unreadable HEAD or tree reads as changed.
    """
    head = _verification_probes._head_sha(worktree)
    if head != generation.candidate_sha:
        return _MOVED_HEAD_PARK.format(frozen=generation.candidate_sha)
    tree = _worktree_status._worktree_status(worktree)
    if not tree.readable or tree.paths:
        return _DIRTY_TREE_PARK.format(frozen=generation.candidate_sha)
    return None
