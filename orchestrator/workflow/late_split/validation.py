# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a generation has to prove before a record of it may be written.

The type annotations on the record are documentation; this is the enforcement.
Nothing stops a caller from building a generation whose "SHA" is a sentence,
whose phase is a string that was never a member, or whose restart target names
a label no restart may apply -- and every one of those would otherwise be
written verbatim into two append-only sinks, where an operator's `jq` filter
and a Postgres column would then carry it. So the gate runs at the one place a
record is built, and a generation that cannot satisfy it produces no record at
all.

What each family's record is held to, and why a refusal never quotes the
value it refused, is in `docs/observability.md#audit-event-log-event_log_path`
("Late-split records (both sinks)").
"""
from __future__ import annotations

from types import MappingProxyType
from typing import Any

from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.late_split import events as _events, restart as _restart
from orchestrator.workflow.late_split.models import MAX_LINEAGE_DEPTH, LateGeneration
from orchestrator.workflow.late_split.phases import LatePhase
from orchestrator.workflow.state import WorkflowLabel

# The identity a record is joined by, and the smallest value each may take. A
# generation counter of 0 is a cycle that has frozen a candidate without
# adjudicating it yet; there is no such thing as issue 0 or cycle 0.
_IDENTITY_FLOORS = MappingProxyType({
    "cycle_id": 1,
    "generation": 0,
    "root_issue": 1,
    "current_issue": 1,
})

# The pair every size-bearing record names: which commit, over which base.
# Spelled once because three families are read by it and the shape check
# below reads it too.
_FROZEN_PAIR = ("candidate_sha", "base_sha")

# The fields a family's own record cannot be read without, each required set.
_FAMILY_CONTEXT = MappingProxyType({
    _events.LateEventFamily.MEASUREMENT: (
        *_FROZEN_PAIR, "threshold", "additions", "phase",
    ),
    _events.LateEventFamily.VERDICT: (
        *_FROZEN_PAIR, "threshold", "additions", "phase",
    ),
    # The pair a transfer moved a verdict ONTO. No threshold and no count:
    # what a transfer records is precisely that a reading did not have to be
    # taken, so holding it to one would refuse every record of the thing.
    _events.LateEventFamily.TRANSFER: _FROZEN_PAIR,
})

# The families whose record is about a pull request the remote already
# carries, and which may therefore not be written for a generation that
# cannot name one. It is not the same rule as the context list above: those
# fields are read off the generation whatever its marker says, while the
# publication group only reaches a payload under the marker that claims it --
# so a record that needs the group needs the marker with it.
_PUBLISHED_FAMILIES = frozenset((_events.LateEventFamily.TRANSFER,))


def check_record(event: _events.LateEvent, generation: LateGeneration) -> None:
    """Raise unless this event and this generation may become a record.

    Three questions in the order they answer each other: whether the event
    describes its own family, whether the generation's fields are what they
    claim to be, and whether the generation carries the fields THIS family's
    record cannot be read without.
    """
    event.check()
    check_generation(generation)
    _check_family_context(event.family, generation)


def check_generation(generation: LateGeneration) -> None:
    """Raise unless every field a record would carry is one it may carry.

    It is not told which issue the record is acted on for, so whether the
    record names that issue is the caller's to ask.
    """
    _check_identity(generation)
    _check_shape(generation)
    _check_fields(generation)


def _check_family_context(family: Any, generation: LateGeneration) -> None:
    """Require what one family's record has to be self-contained about.

    The fields first, and then the MARKER for the families that only ever
    happen past a publication -- because the marker is what puts the group on
    a payload at all.
    """
    for name in _FAMILY_CONTEXT.get(family, ()):
        given = getattr(generation, name)
        _require(given is not None and given != "", name, given)
    if family in _PUBLISHED_FAMILIES:
        marked = generation.publication.post_publication
        _require(
            bool(marked) and generation.publication.is_complete,
            "post_publication",
            marked,
        )


def _check_identity(generation: LateGeneration) -> None:
    """Require the four identities every record is correlated by."""
    for name, floor in _IDENTITY_FLOORS.items():
        given = getattr(generation, name)
        _require(_pinned_values.whole_number(given) and given >= floor, name, given)


def _check_shape(generation: LateGeneration) -> None:
    """Require the closed vocabularies, and the entry a marker claims."""
    depth = generation.lineage_depth
    _require(
        depth is None
        or (_pinned_values.whole_number(depth) and 0 <= depth <= MAX_LINEAGE_DEPTH),
        "lineage_depth",
        depth,
    )
    phase = generation.phase
    _require(
        phase is None or isinstance(phase, LatePhase), "phase", phase,
    )
    stage = generation.publication.source_stage
    _require(
        stage is None or isinstance(stage, WorkflowLabel),
        "source_stage",
        stage,
    )
    target = generation.restart_target
    _require(
        target is None or _restart.restart_target(target) is not None,
        "restart_target",
        target,
    )
    marked = generation.publication.post_publication
    _require(
        isinstance(marked, bool)
        and (not marked or generation.publication.is_complete),
        "post_publication",
        marked,
    )


def _check_fields(generation: LateGeneration) -> None:
    """Require the commits to be commits and the counts to be counts."""
    commits = {
        "candidate_sha": generation.candidate_sha,
        "base_sha": generation.base_sha,
        "plan_pr_head": generation.plan_pr_head,
        "published_sha": generation.publication.published_sha,
    }
    for name, given in commits.items():
        _require(_formats.optional_commit_id(given), name, given)
    counts = {
        "threshold": generation.threshold,
        "additions": generation.additions,
        "plan_pr_number": generation.plan_pr_number,
        "published_pr_number": generation.publication.published_pr_number,
        "comment_watermark_id": generation.comment_watermark_id,
        "restart_cycle_id": generation.restart_cycle_id,
        "restart_predecessor": generation.restart_predecessor,
    }
    for name, given in counts.items():
        _require(_pinned_values.optional_count(given), name, given)


def _require(allowed: bool, name: str, given: Any) -> None:
    """Raise for a field that is not what a record may carry.

    The value is reported by its type and never by its content, so refusing a
    field that arrived carrying prose does not write that prose into the log
    instead of the sink.
    """
    if not allowed:
        raise _formats.InvalidLateValue(
            f"{name} is not recordable ({type(given).__name__})",
        )
