# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one late event is, and what its family is allowed to say.

Eight families describe a late generation's whole life. Each carries the
generation's own correlation, plus
only the detail its family owns, and the record enforces that rather than
trusting the emitter: `_FAMILY_FIELDS` says which fields a family requires and
which it may carry, and anything else raises `InvalidLateValue` where the event
is built, and `check` re-runs the whole contract, so the record
builder can ask an event it did not construct.

Each family, the companions a verdict and a failure carry, why a detail is
checked for membership rather than annotated, and why `category` is closed
are in `docs/observability.md#audit-event-log-event_log_path` ("Late-split
records (both sinks)").
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Any

from orchestrator.git.measurement.models import MeasurementFailure
from orchestrator.typed_values import (
    pinned_formats as _formats,
    pinned_text as _pinned_text,
    pinned_values as _pinned_values,
)
from orchestrator.workflow.late_split.models import LateFailure, LateVerdict
from orchestrator.workflow.late_split.obligations import (
    MAX_RESOURCE_TARGET,
    LateResource,
    LateResourceKind,
    LateResourceState,
)
from orchestrator.workflow.late_split.rewrite_values import LateRewriteKind, LateRewriteProof

_REQUIRES = "requires"
_NOT_CARRIED = "does not carry"
_NOT_TYPED = "was not given a member for"

_FAMILY = "family"
_VERDICT = "verdict"
_CATEGORY = "category"
_CHILD_COUNT = "child_count"
_FAILURE = "failure"
_MEASUREMENT_FAILURE = "measurement_failure"
_DETAIL = "detail"
_RESOURCE = "resource"
_RESTART_STEP = "restart_step"
_REWRITE_KIND = "rewrite_kind"
_TRANSFER_PROOF = "transfer_proof"
_TRANSFERRED_FROM_SHA = "transferred_from_sha"
_TRANSFERRED_FROM_BASE_SHA = "transferred_from_base_sha"

# Every detail field a family can own, in the order a refusal reports them.
_DETAIL_FIELDS = (
    _VERDICT,
    _CATEGORY,
    _CHILD_COUNT,
    _FAILURE,
    _MEASUREMENT_FAILURE,
    _DETAIL,
    _RESOURCE,
    _RESTART_STEP,
    _REWRITE_KIND,
    _TRANSFER_PROOF,
    _TRANSFERRED_FROM_SHA,
    _TRANSFERRED_FROM_BASE_SHA,
)

# How much of a failed step's own line a record may carry. Long enough for the
# sentence git leads with -- which is where it names the fault -- and short
# enough that a field no vocabulary bounds cannot become a transcript in two
# append-only sinks.
MAX_FAILURE_DETAIL = 200


class LateEventFamily(StrEnum):
    """The event kind each family is written to both sinks under."""

    MEASUREMENT = "late_measurement"
    VERDICT = "late_verdict"
    FAILURE = "late_failure"
    SNAPSHOT = "late_snapshot"
    CLEANUP = "late_cleanup"
    CANCELLATION = "late_cancellation"
    RESTART = "late_restart"
    TRANSFER = "late_transfer"


class LateVerdictCategory(StrEnum):
    """What an adjudication says about where it landed."""

    GENERATED_ARTIFACTS = "generated_artifacts"
    SCOPE_AMBIGUOUS = "scope_ambiguous"
    UNSAFE_SPLIT = "unsafe_split"
    LINEAGE_BOUND = "lineage_bound"
    UNKNOWN = "unknown"


class LateRestartStep(StrEnum):
    """Which half of the two-phase restart a record describes."""

    PENDING = "pending"
    RECONCILED = "reconciled"


# Per family: what it requires, and what it may also carry. A family with
# neither says everything about its generation and nothing of its own.
_FAMILY_FIELDS = MappingProxyType({
    LateEventFamily.MEASUREMENT: ((), ()),
    LateEventFamily.VERDICT: ((_VERDICT,), (_CATEGORY, _CHILD_COUNT)),
    LateEventFamily.FAILURE: ((_FAILURE,), (_MEASUREMENT_FAILURE, _DETAIL)),
    LateEventFamily.SNAPSHOT: ((_RESOURCE,), ()),
    LateEventFamily.CLEANUP: ((_RESOURCE,), ()),
    LateEventFamily.CANCELLATION: ((), ()),
    LateEventFamily.RESTART: ((_RESTART_STEP,), ()),
    LateEventFamily.TRANSFER: (
        (
            _REWRITE_KIND,
            _TRANSFER_PROOF,
            _TRANSFERRED_FROM_SHA,
            _TRANSFERRED_FROM_BASE_SHA,
        ),
        (),
    ),
})

# What each detail field has to be: a member of one vocabulary, a real
# count, one bounded line, or -- where the shape is a bound rather than a
# class -- hex of exactly the lengths named here.
_DETAIL_TYPES = MappingProxyType({
    _VERDICT: LateVerdict,
    _CATEGORY: LateVerdictCategory,
    _CHILD_COUNT: int,
    _FAILURE: LateFailure,
    _MEASUREMENT_FAILURE: MeasurementFailure,
    _DETAIL: str,
    _RESOURCE: LateResource,
    _RESTART_STEP: LateRestartStep,
    _REWRITE_KIND: LateRewriteKind,
    _TRANSFER_PROOF: LateRewriteProof,
    _TRANSFERRED_FROM_SHA: _formats.COMMIT_LENGTHS,
    _TRANSFERRED_FROM_BASE_SHA: _formats.COMMIT_LENGTHS,
})

# The verdict a child count belongs to and only to, and the one a category is
# required of.
_COUNTED_VERDICT = LateVerdict.SPLIT

_CATEGORIZED_VERDICT = LateVerdict.QUESTION

# The failure the two measurement companions belong to and only to.
_MEASURING_FAILURE = LateFailure.MEASUREMENT_FAILED


@dataclass(frozen=True)
class LateEvent:
    """One family, plus the little that family adds to its generation.

    Everything else a record carries is read off the generation, so an emitter
    cannot describe a step in terms the pinned state does not agree with.
    """

    family: LateEventFamily
    verdict: LateVerdict | None = None
    category: LateVerdictCategory | None = None
    child_count: int | None = None
    failure: LateFailure | None = None
    measurement_failure: MeasurementFailure | None = None
    detail: str | None = None
    resource: LateResource | None = None
    restart_step: LateRestartStep | None = None
    rewrite_kind: LateRewriteKind | None = None
    transfer_proof: LateRewriteProof | None = None
    transferred_from_sha: str | None = None
    transferred_from_base_sha: str | None = None

    def __post_init__(self) -> None:
        self.check()

    def check(self) -> None:
        """Refuse an event whose fields do not describe its family."""
        self._check_family()
        self._check_companions()
        self._check_types()

    def _check_family(self) -> None:
        """Refuse a field this family does not own, or one it is missing."""
        if not isinstance(self.family, LateEventFamily):
            self._refuse({_FAMILY}, _NOT_TYPED)
        required, optional = _FAMILY_FIELDS[self.family]
        supplied = self._supplied_fields()
        self._refuse(supplied - set(required) - set(optional), _NOT_CARRIED)
        self._refuse(set(required) - supplied, _REQUIRES)

    def _check_companions(self) -> None:
        """Refuse a companion field paired with the wrong member."""
        supplied = self._supplied_fields()
        if self.verdict == _COUNTED_VERDICT:
            self._refuse({_CHILD_COUNT} - supplied, _REQUIRES)
        else:
            self._refuse({_CHILD_COUNT} & supplied, _NOT_CARRIED)
        if self.verdict == _CATEGORIZED_VERDICT:
            self._refuse({_CATEGORY} - supplied, _REQUIRES)
        if self.failure != _MEASURING_FAILURE:
            self._refuse({_MEASUREMENT_FAILURE, _DETAIL} & supplied, _NOT_CARRIED)
        elif _MEASUREMENT_FAILURE not in supplied:
            self._refuse({_DETAIL} & supplied, _NOT_CARRIED)

    def _check_types(self) -> None:
        """Refuse a detail that is a lookalike rather than a member."""
        for name, wanted in _DETAIL_TYPES.items():
            given = getattr(self, name)
            if given is not None and not _is_typed(given, wanted):
                self._refuse({name}, _NOT_TYPED)

    def _supplied_fields(self) -> set[str]:
        """The detail fields this event actually carries."""
        return {
            name for name in _DETAIL_FIELDS
            if getattr(self, name) is not None
        }

    def _refuse(self, names: set[str], reason: str) -> None:
        """Raise for a non-empty set of fields, naming the family and them.

        The family is named only when it IS one. An event refused for having
        a family that is not a member is refused over exactly the value that
        must not be repeated -- the message ends up in a log, and prose
        offered as a family would reach it there having been kept out of both
        sinks. The field names beside it are this module's own literals.
        """
        if names:
            listed = ", ".join(sorted(names))
            named = self.family
            if not isinstance(named, LateEventFamily):
                named = _formats.UNNAMED
            raise _formats.InvalidLateValue(f"{named!s} {reason}: {listed}")


def measurement_failure_event(asked: Any, detail: Any = "") -> LateEvent:
    """The `late_failure` one refused size reading is recorded as.

    `asked` is the step the git layer stopped at, and it is recorded only when
    it IS a member; the line goes with the step and never without it, reduced
    to what the contract accepts rather than refused by it.
    """
    step = asked if isinstance(asked, MeasurementFailure) else None
    return LateEvent(
        family=LateEventFamily.FAILURE,
        failure=LateFailure.MEASUREMENT_FAILED,
        measurement_failure=step,
        detail=(
            None if step is None
            else _pinned_text.bounded_line(detail, MAX_FAILURE_DETAIL)
        ),
    )


def verdict_category(asked: str | None) -> LateVerdictCategory:
    """Map a parsed adjudication category onto the closed vocabulary.

    Never answers None, so the emitter always has the category a `question`
    verdict requires, and never answers anything the vocabulary does not
    already contain, so what the agent wrote cannot become the record. A
    spelling this binary does not know -- an agent's own words, a category a
    newer prompt introduced -- is `UNKNOWN`, which groups those together
    visibly instead of silently widening the field.
    """
    try:
        recognized = asked.strip().lower().replace(" ", "_")
    except AttributeError:
        return LateVerdictCategory.UNKNOWN
    try:
        return LateVerdictCategory(recognized)
    except ValueError:
        return LateVerdictCategory.UNKNOWN


def _is_typed(given: Any, wanted: Any) -> bool:
    """Whether one detail is the member, count, text, commit, or resource it claims.

    `wanted` is a class wherever membership is the whole test, and a set of
    lengths where the shape is a bound instead: a commit is a bounded string
    rather than a vocabulary, so what the table names for one is the lengths
    the domain's own object-id reader holds it to.

    A resource is checked through to its own fields, because the kind is what
    a record reports: a `LateResource` built with a string for its kind would
    otherwise put that string in the payload under the field named for the
    vocabulary.

    A recorded end of a rewrite is bounded the same way one field over: a
    commit is a whole object id and nothing else, so an abbreviation, a
    branch name, or prose offered as the commit an exemption came off is
    refused with the record it arrived on.
    """
    if wanted is int:
        return _pinned_values.whole_number(given) and given >= 0
    if wanted is str:
        return _pinned_text.is_bounded_text(given, MAX_FAILURE_DETAIL)
    if isinstance(wanted, frozenset):
        return _formats.is_hex_of(given, wanted)
    if not isinstance(given, wanted):
        return False
    return wanted is not LateResource or (
        isinstance(given.kind, LateResourceKind)
        and isinstance(given.resource_state, LateResourceState)
        and _pinned_text.is_bounded_text(given.target, MAX_RESOURCE_TARGET)
    )
