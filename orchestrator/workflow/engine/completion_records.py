# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What one captured developer completion is, before and after the report transaction takes it over.

A PENDING capture (`CompletionCapture`) is an eligible return recorded whole,
immutable and bounded: it holds no raw output, no prompt, and nothing else a
stage staged. A resolved one (`ResolvedCapture`) keeps no report. Both keep the
invocation, so a replay of it, or of an earlier one, is never taken for fresh
work. What each stage records, and why, is "Pinned state" at
`docs/state-machine.md#pinned-state`.

Nothing here is read or written; `completion_spelling` is the wire shape and
`completion_state` the reader of a state.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from orchestrator.agents.models import AgentInvocation
from orchestrator.workflow.engine import completion_routes as _routes
from orchestrator.workflow.state import WorkflowLabel


class CaptureStage(StrEnum):
    """Where one capture is in its bounded lifecycle."""

    # Captured, and its report owned by nothing else yet.
    PENDING = "pending"
    # Its report recorded as the issue's delivered report, in the same commit.
    HANDED_OFF = "handed_off"
    # Ended by a guarded decision, its report kept nowhere by this record.
    RETIRED = "retired"


class CaptureAccounting(StrEnum):
    """Whether the captured run's usage was settled as it returned (`usage_checkpoint`)."""

    # Accounted, or already covered by the issue's receipts.
    SETTLED = "settled"
    # No usage was parsed, so the run owed nothing.
    NOTHING_OWED = "nothing_owed"
    # The checkpoint was refused or never confirmed: only its receipt says.
    UNRESOLVED = "unresolved"


class RetirementReason(StrEnum):
    """Why a capture was retired."""

    # A guarded decision found it no longer applies, or its road withdrew a report nothing will take.
    INVALIDATED = "invalidated"
    # The transaction it was handed off to is done with it.
    SETTLED = "settled"


@dataclass(frozen=True)
class CompletionHandoff:
    """What the road froze before the launch: its route, the label it reports under, and what it handed the run.

    `requirements_revision` is the issue content the run was given, or the
    recorded baseline where its road handed it none.
    `watermarks` are the input the run's prompt delivered and `spends` the
    round and bookmarks the road closes, each `((field, value), ...)` bounded
    by the vocabulary the report records hold them to. The settlement of the
    report they ride applies them, and a road that settles its own input adds
    none of these watermarks to its report (`completion_routes.RouteContract`).
    `frozen` is `((field, digest), ...)`:
    each pinned record the road's handoff was decided on, as the digest of its
    spelling at the launch, so a handoff another road moved since is told
    apart from the one the run answered. `delivered` is `(after, through)`:
    the stretch of the issue thread a prompt over the whole of it quoted, as
    the delivered stretch records one (`thread_delivery`), for a road that
    records that stretch itself once its run is back -- and on a drift resume
    the stretch of the pull request's conversation beside it, where the prompt
    quoted any, as two more ends (`completion_routes.RouteContract.stretches`) -- empty for every
    road whose delivered input is its watermarks alone.
    """

    route: _routes.CompletionRoute
    origin: WorkflowLabel
    requirements_revision: str
    watermarks: tuple = ()
    spends: tuple = ()
    frozen: tuple = ()
    delivered: tuple = ()

    @property
    def delivered_input(self) -> tuple:
        """The watermarks this handoff adds to its report: none on a road that settles its own input.

        What the report carries on from a record it supersedes is
        `report_minting.minted_report`'s to say.
        """
        return () if _routes.CONTRACTS[self.route].settles_input else self.watermarks


@dataclass(frozen=True)
class CompletionRun:
    """What actually ran, and where.

    `command` is the full command the attempt ran under -- its backend and
    arguments, as the pinned command spells them -- and `prompt_revision` the
    SHA-256 of the prompt it was handed. `worktree` and `branch` are the
    checkout, `before_sha` its head when the run started -- on a conflict
    resume the head its publication is leased against -- and `source_sha` the
    head the report is about. `resumed` is the conversation the attempt
    resumed, None where it opened a fresh one -- which is what tells the
    session a road pins once the report is handed on from the one it charges
    a resume to. `pinned` is the conversation the tick's state still pinned
    as the attempt returned -- the one it resumed, or one a fresh spawn left
    standing -- None where the launch dropped the pin or none stood: what
    the launch itself did to the pin, which a recovery repeats.
    """

    command: str
    prompt_revision: str
    worktree: str
    branch: str
    before_sha: str
    source_sha: str
    resumed: str | None = None
    pinned: str | None = None


@dataclass(frozen=True)
class CompletionCapture:
    """One PENDING capture: an eligible return recorded whole.

    `outcome` is the report outcome as the outcome owner read it, a READY
    report's complete text or a VERIFIED reference. `session_id` is the
    session the run returned, None where its CLI named none. `supersedes` is
    the HANDED_OFF capture this one replaced while the delivery that one
    became still stood unbound (`completion_handoff.carried`), None where it
    replaced none.
    """

    invocation: AgentInvocation
    handoff: CompletionHandoff
    run: CompletionRun
    outcome: _routes.CapturedOutcome
    accounting: CaptureAccounting
    session_id: str | None = None
    supersedes: ResolvedCapture | None = None

    @property
    def stage(self) -> CaptureStage:
        """A capture holding its report is PENDING; only a resolved one is anything else."""
        return CaptureStage.PENDING

    @property
    def standing_handoff(self) -> ResolvedCapture | None:
        """The HANDED_OFF capture this record stands for: the one it carries, or None."""
        return self.supersedes


@dataclass(frozen=True)
class ResolvedCapture:
    """A capture past PENDING, holding no report.

    HANDED_OFF carries the `receipt` and `report_revision` its transfer
    recorded the report under, and the `branch` and `source_sha` the report is
    about; RETIRED carries its `reason`, and `supersedes`: the HANDED_OFF
    capture a pending one carried when it was invalidated, while the
    delivery that one became still stood, or None.
    """

    invocation: AgentInvocation
    stage: CaptureStage
    receipt: str = ""
    report_revision: int = 0
    branch: str = ""
    source_sha: str = ""
    reason: RetirementReason | None = None
    supersedes: ResolvedCapture | None = None

    @property
    def standing_handoff(self) -> ResolvedCapture | None:
        """The HANDED_OFF capture this record stands for: itself where it is one, else the one it carries, or None."""
        return self if self.stage is CaptureStage.HANDED_OFF else self.supersedes
