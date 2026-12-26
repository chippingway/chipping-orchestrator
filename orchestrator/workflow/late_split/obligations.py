# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Frozen external obligations and updates that preserve unreadable ledgers.

Resources are keyed by kind and target; consumers are positive issue numbers
kept in sorted order without duplicates. The opaque copies preserve the whole
wire ledger when a reader cannot type every entry, so updates to that ledger
must refuse rather than disappear at the next pinned write.

The ordered child register belongs to the generation: its positions name
manifest slices, while these ledgers account for resources still owed even
when the generation's identity is damaged or its adjudication has ended.
What each ledger holds the issue to is in `docs/state-machine.md#pinned-state`
("Late generation state").
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values

# A pinned resource target must be a bounded identifier. Telemetry carries
# only its fingerprint, while reconciliation reads the target from the ledger.
MAX_RESOURCE_TARGET = 512

# What a caller is told when it tries to update a ledger the write would not
# carry its update into. Spelled once because both transforms refuse alike.
_OPAQUE_LEDGER = "{0} cannot be updated while the ledger is opaque"


class LateResourceKind(StrEnum):
    """What kind of external thing a ledger entry holds the generation to."""

    SNAPSHOT_REF = "snapshot_ref"
    BRANCH = "branch"
    PLAN_PR = "plan_pr"
    CHILD = "child"


class LateResourceState(StrEnum):
    """How far one recorded external obligation has been reconciled.

    `RETAINED` is not a failure: a snapshot whose direct consumers are still
    live is deliberately kept, and saying so is what keeps a retained ref
    apart from one whose deletion was refused.
    """

    PENDING = "pending"
    RETAINED = "retained"
    RECLAIMING = "reclaiming"
    RECONCILED = "reconciled"
    FAILED = "failed"


@dataclass(frozen=True)
class LateResource:
    """One external resource this generation owes the remote.

    `target` is the resource's own identifier -- a ref, a branch, a pull
    request number, an issue number -- and is recorded so a reconciliation
    acts on the exact thing the generation created rather than on whatever
    currently looks like it.
    """

    kind: LateResourceKind
    target: str
    resource_state: LateResourceState = LateResourceState.PENDING


@dataclass(frozen=True)
class LateObligations:
    """The resource and consumer ledgers, including any unreadable contents."""

    resources: tuple[LateResource, ...] = ()
    consumers: tuple[int, ...] = ()
    opaque_resources: str | None = None
    opaque_consumers: str | None = None

    @property
    def is_opaque(self) -> bool:
        """Whether an external obligation here is one this binary cannot type.

        The one answer a reclamation may not read past: an unknown consumer or
        an unknown resource is still an obligation, so nothing may treat the
        cleanup as complete or the snapshot as reclaimable while this holds.
        """
        return (
            self.opaque_resources is not None
            or self.opaque_consumers is not None
        )

    def with_resource(self, resource: LateResource) -> LateObligations:
        """Return these obligations with one external obligation recorded.

        Keyed on kind and target, so a reconciliation that repeats after a
        crash updates the entry it already wrote instead of appending a second
        one -- the ledger stays as bounded as the resources actually created.

        Refused while the resource ledger is opaque. What gets written back
        then is the verbatim copy, so the update would be returned here and
        lost at the next write. A
        caller that reaches this has a ledger a human has to settle first.
        """
        if self.opaque_resources is not None:
            raise _formats.InvalidLateValue(_OPAQUE_LEDGER.format("resources"))
        kept = tuple(
            entry for entry in self.resources
            if (entry.kind, entry.target) != (resource.kind, resource.target)
        )
        return replace(self, resources=(*kept, resource))

    def with_consumers(self, numbers: tuple[int, ...]) -> LateObligations:
        """Return these obligations with direct snapshot consumers recorded.

        Deduplicated and ordered. Only a positive whole number is an issue;
        anything else is refused.

        Refused while the consumer ledger is opaque, for the reason
        `with_resource` is: the verbatim copy is what a write puts back, so an
        update accepted here would disappear at the next one.
        """
        if self.opaque_consumers is not None:
            raise _formats.InvalidLateValue(_OPAQUE_LEDGER.format("consumers"))
        for number in numbers:
            if not _pinned_values.whole_number(number) or number <= 0:
                raise _formats.InvalidLateValue(
                    f"consumer is not an issue ({type(number).__name__})",
                )
        merged = set(self.consumers) | set(numbers)
        return replace(self, consumers=tuple(sorted(merged)))
