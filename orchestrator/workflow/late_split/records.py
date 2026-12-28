# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The bounded record both observability sinks carry for a late event.

This owner builds the one payload both streams share, from a frozen
generation and a family-typed event and nothing else, re-checks both through
`validation`, filters it through `LATE_PAYLOAD_FIELDS`, and declares the
`CORRELATION_FIELDS` a consumer deduplicates on. What each field carries,
what is deliberately absent, and why that key is the whole record but its
timestamp are in `docs/observability.md#audit-event-log-event_log_path`
("Late-split records (both sinks)").
"""
from __future__ import annotations

from enum import StrEnum
from typing import Any

from orchestrator.workflow import state as _workflow_state
from orchestrator.workflow.late_split import events as _events, identity as _identity, validation as _validation
from orchestrator.workflow.late_split.models import LateGeneration

# The field both `LatePublication` halves are written under, spelled once for
# the contract that declares it and the builder that fills it.
_PUBLICATION = "publication"


class LatePublication(StrEnum):
    """Which side of publication one generation was entered on."""

    PRE = "pre_publication"
    POST = "post_publication"


# What a payload may carry. Correlation first -- the identities that join a
# record to a pinned generation, a lineage, and the commits it froze, and the
# publication the generation was entered on -- then the measurement it is
# analyzed by, then the fields one family adds.
LATE_PAYLOAD_FIELDS = (
    "cycle_id",
    "generation",
    "root_issue",
    "lineage_depth",
    "phase",
    _PUBLICATION,
    "source_stage",
    "published_pr_number",
    "published_sha",
    "source_sha",
    "base_sha",
    "threshold",
    "additions",
    "verdict",
    "category",
    "child_count",
    "failure",
    "measurement_failure",
    "detail",
    "resource",
    "resource_id",
    "outcome",
    "restart_step",
    "restart_target",
    "predecessor_cycle_id",
    "rewrite_kind",
    "transfer_proof",
    "transferred_from_sha",
    "transferred_from_base_sha",
)

# What a duplicate-tolerant consumer groups on: everything a record carries
# except when it was written.
_ENVELOPE_FIELDS = ("repo", "issue", "event", "stage")

CORRELATION_FIELDS = (*_ENVELOPE_FIELDS, *LATE_PAYLOAD_FIELDS)


def build_late_payload(
    event: _events.LateEvent,
    generation: LateGeneration,
) -> dict[str, Any]:
    """Return the bounded fields both sinks carry for one late event.

    The envelope each sink builds for itself -- timestamp, repository, issue,
    event kind, stage -- is not here: this is what the two of them share, so a
    record read out of either answers the same questions.

    Raises `InvalidLateValue` rather than returning a partial record.
    """
    _validation.check_record(event, generation)
    fields = {**_correlation_of(generation), **_details_of(event)}
    return {
        name: recorded
        for name, recorded in fields.items()
        if recorded is not None and name in LATE_PAYLOAD_FIELDS
    }


def _correlation_of(generation: LateGeneration) -> dict[str, Any]:
    """What every family says about the generation it describes."""
    return {
        "cycle_id": generation.cycle_id,
        "generation": generation.generation,
        "root_issue": generation.root_issue,
        "lineage_depth": generation.lineage_depth,
        "phase": _name_of(generation.phase),
        **_publication_of(generation),
        "source_sha": generation.candidate_sha or None,
        "base_sha": generation.base_sha or None,
        "threshold": generation.threshold,
        "additions": generation.additions,
        "restart_target": generation.restart_target,
        "predecessor_cycle_id": generation.restart_predecessor,
    }


def _publication_of(generation: LateGeneration) -> dict[str, Any]:
    """Which side of publication this generation was entered on, and on what.

    The context travels under the marker and only under it. What the
    marked half carries has already been proved by the gate beside this owner
    -- a marker that cannot name all three is refused rather than recorded --
    so the stage here is a workflow state and is written as the bare tag the
    envelope's own `stage` is, which is what lets a filter compare them.
    """
    if not generation.publication.post_publication:
        return {_PUBLICATION: str(LatePublication.PRE)}
    return {
        _PUBLICATION: str(LatePublication.POST),
        "source_stage": _workflow_state.stage_name(generation.publication.source_stage),
        "published_pr_number": generation.publication.published_pr_number,
        "published_sha": generation.publication.published_sha,
    }


def _details_of(event: _events.LateEvent) -> dict[str, Any]:
    """What one family adds, with the resource reduced to kind and print.

    The two the failure family may add are read straight off the event, since
    the contract it was just re-checked against is what bounds them: the step
    is a member or absent, and the line beside it is one bounded single line
    or absent.

    The transfer's own four read the same way, and the pair of them naming
    commits is why the family's other pair is not here: the rewritten commit
    and the base it was read over ARE the generation's frozen pair, so
    recording them again would put the same two ids on one record under two
    names and leave an analysis to work out which pair it was joining on.
    """
    resource = event.resource
    return {
        "verdict": _name_of(event.verdict),
        "category": _name_of(event.category),
        "child_count": event.child_count,
        "failure": _name_of(event.failure),
        "measurement_failure": _name_of(event.measurement_failure),
        "detail": event.detail,
        "resource": None if resource is None else str(resource.kind),
        "resource_id": (
            None if resource is None
            else _identity.resource_fingerprint(resource)
        ),
        "outcome": (
            None if resource is None else str(resource.resource_state)
        ),
        "restart_step": _name_of(event.restart_step),
        "rewrite_kind": _name_of(event.rewrite_kind),
        "transfer_proof": _name_of(event.transfer_proof),
        "transferred_from_sha": event.transferred_from_sha,
        "transferred_from_base_sha": event.transferred_from_base_sha,
    }


def _name_of(member: StrEnum | None) -> str | None:
    """Return the wire spelling of a vocabulary member, or None."""
    return None if member is None else str(member)
