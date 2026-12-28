# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Frozen late-generation identity, measurement, and lifecycle state.

Verdict and failure vocabularies preserve their pinned JSON wire values.
Publication context and external obligations are frozen component records
with their own validation and updates. The generation owns the ordered child
register and transaction boundaries, including the first cancellation stamp
and the phase at which that cancellation was observed. The state reader and
encoders map these records onto the flat pinned-state contract, and a depth
read back off it is held to the lineage bound here (`as_depth`), beside the
bound itself, since it is the one typed-value reader that is about the late
split rather than shared with every layer. What each field records, and why
it is durable, is in `docs/state-machine.md#pinned-state` ("Late generation
state").
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any

from orchestrator.git.measurement.models import MeasurementFailure
from orchestrator.typed_values import pinned_formats as _formats, pinned_values as _pinned_values
from orchestrator.workflow.late_split import phases as _late_phases
from orchestrator.workflow.late_split.obligations import LateObligations
from orchestrator.workflow.late_split.publication import PublicationContext

# How deep automatic splitting may go. The root issue of a lineage is depth 0,
# so a generation may only split while its own depth is strictly below this:
# the deepest child a split can create sits exactly at the bound and must
# resolve as one change or ask a human. It is a safety invariant, not a knob,
# which is why no configuration reads it.
MAX_LINEAGE_DEPTH = 5


def as_depth(raw: Any) -> int | None:
    """Return a lineage depth, or None unless it is one inside the bound.

    Unknown rather than clamped: a depth outside the lineage is a field this
    binary cannot act on, and answering with the root's 0 is exactly how a
    damaged field would buy a generation past the cap.
    """
    number = _pinned_values.as_count(raw)
    if number is None or number > MAX_LINEAGE_DEPTH:
        return None
    return number


class LateVerdict(StrEnum):
    """What one late adjudication decided about an oversized candidate."""

    SINGLE = "single"
    SPLIT = "split"
    QUESTION = "question"


class LateFailure(StrEnum):
    """The typed failures a late reconciliation records instead of guessing.

    None of them is "small": each names the step that could not be completed,
    so the retry that follows reconciles that step rather than re-running the
    agent whose work it was about to publish.
    """

    MEASUREMENT_FAILED = "measurement_failed"
    PLAN_PR_HOLD_FAILED = "plan_pr_hold_failed"
    OWNER_READ_FAILED = "owner_read_failed"
    PR_RECONCILE_FAILED = "pr_reconcile_failed"
    SNAPSHOT_FAILED = "snapshot_failed"
    CHILD_CREATE_FAILED = "child_create_failed"
    SUPERSESSION_FAILED = "supersession_failed"
    BRANCH_CLEANUP_FAILED = "branch_cleanup_failed"
    SNAPSHOT_DELETE_FAILED = "snapshot_delete_failed"
    RESTART_FAILED = "restart_failed"


@dataclass(frozen=True)
class LateGeneration:
    """One late generation's whole durable record.

    An issue that never entered the late gate reads back as this record's
    defaults, which is what `is_present` answers on.
    """

    cycle_id: int = 0
    generation: int = 0
    root_issue: int = 0
    current_issue: int = 0
    lineage_depth: int | None = None
    scope: str = ""
    candidate_sha: str = ""
    base_sha: str = ""
    threshold: int | None = None
    additions: int | None = None
    measurement_miss_count: int = 0
    measurement_failure: MeasurementFailure | None = None
    phase: _late_phases.LatePhase | None = None
    title_body_hash: str | None = None
    comment_hash: str | None = None
    comment_watermark_id: int | None = None
    baseline_bounded: bool = False
    plan_pr_number: int | None = None
    plan_pr_head: str = ""
    plan_pr_body: str | None = None
    publication: PublicationContext = field(default_factory=PublicationContext)
    obligations: LateObligations = field(default_factory=LateObligations)
    split_children: tuple[int, ...] = ()
    links_announced: bool = False
    owed_replies: tuple[int, ...] = ()
    owner_check_pending: bool = False
    cancelled: bool = False
    cancelled_at: str | None = None
    cancelled_phase: _late_phases.LatePhase | None = None
    restart_pending: bool = False
    restart_target: str | None = None
    restart_cycle_id: int | None = None
    restart_predecessor: int | None = None

    @property
    def is_present(self) -> bool:
        """Whether a late generation is recorded now; a retired cycle clears it."""
        return self.cycle_id > 0

    @property
    def is_oversized(self) -> bool:
        """Whether the measurement is strictly past the threshold it named.

        Strictly: a candidate exactly at the configured value is accepted, so
        the trigger cannot move by one line when the threshold is retuned. An
        unmeasured generation is not oversized -- a missing measurement is a
        typed failure to reconcile, never a small candidate.
        """
        if self.threshold is None or self.additions is None:
            return False
        return self.additions > self.threshold

    @property
    def may_split(self) -> bool:
        """Whether this generation is allowed to create another one.

        Read fail-closed, so every depth that is not a real one below the
        bound refuses the split rather than unlocking a generation the cap
        exists to forbid: a depth at or past the bound, a negative one, one
        that is not a whole number at all, and an unknown one -- which is what
        a damaged or missing field on a recorded cycle reads back as -- all
        answer False.
        """
        if not _pinned_values.whole_number(self.lineage_depth):
            return False
        return 0 <= self.lineage_depth < MAX_LINEAGE_DEPTH

    @property
    def split_has_settled(self) -> bool:
        """Whether this record's candidate is committed to becoming children.

        Two readings, because either can be the only one there. The register
        is what the transaction writes down as it creates them and what the
        retirement keeps -- it is what says which child owns which slice of
        the manifest -- while the phase answers before the first of those
        writes lands, a window that may hold an unrecorded child or none yet,
        since `splitting` is persisted ahead of the first create.
        """
        return bool(self.split_children) or self.phase in _late_phases._PAST_THE_SNAPSHOT

    def with_split_children(self, numbers: tuple[int, ...]) -> LateGeneration:
        """Return this record with the ordered child register replaced.

        Replaced rather than merged, because the register is positional and a
        caller rebuilding it walks the whole manifest: merging would leave a
        stale tail behind whenever a re-run shortened it. Only positive whole
        numbers are children, for the reason the consumer ledger says so --
        a value nobody can ask GitHub about is not one to adopt by index.
        """
        for number in numbers:
            if not _pinned_values.whole_number(number) or number <= 0:
                raise _formats.InvalidLateValue(
                    f"child is not an issue ({type(number).__name__})",
                )
        return replace(self, split_children=tuple(numbers))

    def at_phase(self, phase: _late_phases.LatePhase) -> LateGeneration:
        """Return this record standing at one reconciliation boundary.

        Ordinarily whatever the step that reached it says. The one move
        refused is BACKWARDS out of a transaction that has begun, for the
        reasons `docs/workflow.md#the-size-gate-and-the-late-adjudication`
        gives ("The owner read a finished run has to pass").

        A cancellation is not a rewind and is not refused: `cancelling` comes
        after every boundary here, and `cancel` keeps the one it interrupted
        beside the stamp. Nor is a fresh generation, which starts over at
        `measuring` by advancing the counter rather than by moving this one.
        """
        if phase in _late_phases._BEFORE_TRANSACTION and self.phase in _late_phases.IN_FLIGHT_PHASES:
            return self
        return replace(self, phase=phase)

    def cancel(self, stamp: str) -> LateGeneration:
        """Return this record marked cancelled, keeping the first stamp.

        Cancellation is irreversible within a cycle: once the owner has been
        observed closed, a later tick that observes it reopened re-runs this
        and must not move the moment the cleanup obligation was taken on.

        The boundary it was standing at is kept beside the stamp, and kept
        from the first marking for the same reason the stamp is.
        """
        return replace(
            self,
            cancelled=True,
            cancelled_at=self.cancelled_at or stamp,
            cancelled_phase=self.cancelled_phase or self.phase,
        )
