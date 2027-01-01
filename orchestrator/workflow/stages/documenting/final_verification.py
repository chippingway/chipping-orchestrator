# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The documenting stage's own verification of the head a final docs pass completed on, staged as its completion.

Nothing here writes. What is staged on the state in hand is measured for room
on the comment first, and the pass's completion lands it
(`final_completion`), owning those fields and decided on every record the
evidence is bound through (`VERIFIED`).

What each verification records, and what a run of the final head binds as, are
in `docs/state-machine.md#pinned-state` ("Pinned state", under its
final-documentation completion).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum

from orchestrator import config
from orchestrator.git.verification import models as _verify_models, runner as _verify_runner
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.engine import (
    final_docs_records as _final_docs,
    report_record_state as _report_record_state,
    verification_durable as _durable,
    verification_local_runs as _local_runs,
    verification_record_state as _record_state,
    verification_records as _records,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.engine.report_commits import ReportWrite
from orchestrator.workflow.engine.review_subjects import APPROVED_SUBJECT
from orchestrator.workflow.stages.documenting import models as _models

# The commands and the per-command timeout one run is handed, read once.
_Configuration = tuple[tuple[str, ...], int]

# What staging a final head's verification may change: the completion, and an
# executed run's transaction with the history and revision floor it moves.
OWNED = (
    _pinned_keys.DOCS_FINAL_PROVENANCE,
    _pinned_keys.VERIFICATION_EVIDENCE_PENDING,
    _records.EVIDENCE_HISTORY,
    _records.REVISION_FLOOR,
)

# What a commit landing what was staged has to own and be decided on at least:
# the completion it lands in takes both in beside its own.
VERIFIED = ReportWrite(owned=frozenset(OWNED), decided_on=frozenset(_durable._BOUND_RECORDS))


class FinalRoute(StrEnum):
    """What verifying a final head came to.

    RECORDED staged the completion, and for an executed run its transaction.
    FAILED is a run that took the final head as its baseline and did not pass,
    one refused over an unclean tree before any command included. MOVED is a
    run of any other baseline or configuration, an unreadable baseline
    included. UNBOUND found nothing a completion could
    follow or rest on: no approval or settled report to bind, no current
    evidence to retain, a passing run that binds nothing, or a completion that
    would not read back whole. UNRECORDED found no room on the comment, or a
    transaction its owner would not mint or record.
    Only RECORDED stages anything.
    """

    RECORDED = "recorded"
    FAILED = "failed"
    MOVED = "moved"
    UNBOUND = "unbound"
    UNRECORDED = "unrecorded"

    @classmethod
    def of_run(cls, run: _verify_models.VerifyResult, head: str, configured: _Configuration) -> FinalRoute:
        """What `run` can come to: MOVED off `head` or `configured`, FAILED short of passing, else RECORDED to bind."""
        if (run.commit, run.context_revision) != (head, _verify_models._context_revision(*configured)):
            return cls.MOVED
        return cls.RECORDED if run.status == _verify_models.VERIFY_STATUS_OK else cls.FAILED


@dataclass(frozen=True)
class FinalOutcome:
    """One final head's verification: its route, the completion staged, and the run made of it, if any."""

    route: FinalRoute
    final: _final_docs.FinalDocs | None = None
    run: _verify_models.VerifyResult | None = None


def verifies_final_head(ctx: _models._DocumentingContext, entry_head: str, final_head: str) -> FinalOutcome:
    """Stage how `final_head`, which a pass entered on `entry_head` completed on, is verified; nothing is written.

    The approval the completion follows is the one `ctx.state` records now.
    Staged on `ctx.state` only where RECORDED; the caller lands it through a
    write owning and decided on at least what `VERIFIED` is.
    """
    approved = ctx.state.get(APPROVED_SUBJECT)
    if not isinstance(approved, dict):
        return FinalOutcome(FinalRoute.UNBOUND)
    final = _final_docs.FinalDocs(approved, entry_head, final_head, _final_docs.FinalVerification.RETAINED)
    if final_head == entry_head:
        return _retained(ctx.state, final)
    configured = (tuple(config.VERIFY_COMMANDS), config.VERIFY_TIMEOUT)
    if not configured[0]:
        return _stages(ctx.state, replace(final, verification=_final_docs.FinalVerification.UNCONFIGURED))
    return _executed(ctx, replace(final, verification=_final_docs.FinalVerification.EXECUTED), configured)


def _retained(state: PinnedState, final: _final_docs.FinalDocs) -> FinalOutcome:
    """Stage `final` naming the current evidence as it stands; UNBOUND where none reads."""
    current = _settlement.read_current_evidence(state)
    if current is None:
        return FinalOutcome(FinalRoute.UNBOUND)
    named = _final_docs.FinalEvidence(current.receipt, current.revision)
    return _stages(state, replace(final, evidence=named))


def _executed(
    ctx: _models._DocumentingContext, final: _final_docs.FinalDocs, configured: _Configuration,
) -> FinalOutcome:
    """Run `configured` on the final head and stage the transaction it binds beside `final`, or say why not.

    The run answers for the approved review at the final head
    (`FinalDocs.final_target`), and has to have tested exactly the final head
    under exactly `configured` (`FinalRoute.of_run`).
    """
    target = final.final_target(ctx.state)
    if target is None:
        return FinalOutcome(FinalRoute.UNBOUND)
    worktree = _worktree_paths._worktree_path(ctx.spec, ctx.issue.number)
    run = _verify_runner._run_verify_commands(worktree, *configured)
    route = FinalRoute.of_run(run, final.final_head, configured)
    bound = _local_runs.local_run_evidence(run, target) if route is FinalRoute.RECORDED else None
    if bound is None:
        return FinalOutcome(FinalRoute.UNBOUND if route is FinalRoute.RECORDED else route, run=run)
    return replace(_records_run(ctx, final, bound), run=run)


def _records_run(
    ctx: _models._DocumentingContext, final: _final_docs.FinalDocs, bound: _local_runs.LocalRunEvidence,
) -> FinalOutcome:
    """Mint the transaction `bound` is, past every spent revision, and stage it beside `final` naming it."""
    pending = _record_state.mint_pending_evidence(ctx.state, ctx.issue.number, *bound)
    if pending is None:
        return FinalOutcome(FinalRoute.UNRECORDED)
    named = _final_docs.FinalEvidence(pending.receipt, pending.revision)
    return _stages(ctx.state, replace(final, evidence=named), pending)


def _stages(
    state: PinnedState, final: _final_docs.FinalDocs, pending: _records.PendingEvidence | None = None,
) -> FinalOutcome:
    """Stage `final`, and `pending` beside it, on `state` where both read back whole and the comment has room.

    Composed apart and laid over `state` only whole, so a refusal leaves it
    exactly as it was. The transaction is recorded through its own owner,
    which measures its settlement and invalidation too; a completion with no
    transaction is measured as it stands.
    """
    composed = PinnedState(state_data=dict(state.state_data))
    if not _final_docs.record_final_docs(composed, final):
        return FinalOutcome(FinalRoute.UNBOUND)
    recorded = pending is None or _record_state.record_pending_evidence(composed, pending)
    if not (recorded and _report_record_state.fits_the_comment(composed.state_data)):
        return FinalOutcome(FinalRoute.UNRECORDED)
    state.state_data = composed.state_data
    return FinalOutcome(FinalRoute.RECORDED, final=final)
