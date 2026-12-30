# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The evidence a landed automatic base rewrite's head is routed with.

This owner is the evidence policy (`decides`). It reads the landing the finish is
handed (`rewrite_finish_models`) and writes nothing itself. What a carry, a fresh
run, and the reviewer's responsibility are each decided on, and how the finish
records and settles the answer, are in `docs/state-machine.md#pinned-state` ("The
verification-evidence transaction").
"""
from __future__ import annotations

import logging
from dataclasses import replace

from orchestrator import config
from orchestrator.git.verification import models as _verify_models, runner as _verify_runner
from orchestrator.git.worktrees import paths as _worktree_paths
from orchestrator.github.pinned_state import PinnedState
from orchestrator.github.verification_evidence import EvidenceSource
from orchestrator.workflow.engine import (
    report_evidence_models as _evidence_models,
    report_settlement_state as _report_settlement,
    review_subjects as _review_subjects,
    verification_carry_forward as _carry_forward,
    verification_local_runs as _local_runs,
    verification_proof as _proof,
    verification_records as _records,
    verification_settlement_state as _settlement,
)
from orchestrator.workflow.engine.rewrite_evidence_models import RewriteEvidence, RewriteEvidenceRoute
from orchestrator.workflow.engine.rewrite_evidence_proof import proves_again, standing_refusal
from orchestrator.workflow.engine.rewrite_finish_models import LandedFinish

log = logging.getLogger("orchestrator.workflow")

# The commands and the per-command timeout one run is handed, as one snapshot.
_Configuration = tuple[tuple[str, ...], int]

_DEFER = _evidence_models.ReportEvidenceVerdict.DEFER

_UNCONFIGURED = _evidence_models.ReportEvidence(
    _DEFER, "no VERIFY_COMMANDS are configured, so nothing ran and nothing passed",
)

_UNBOUND = _evidence_models.ReportEvidence(
    _DEFER, "no review_subject about the rewritten head and its settled report is recorded",
)

_PRECEDING = _evidence_models.ReportEvidence(
    _DEFER, "the review the carried evidence answers for is not about the rewritten head",
)

_UNBINDABLE = _evidence_models.ReportEvidence(
    _DEFER, "the passing run binds no evidence the pull request could carry",
)

_ELSEWHERE = _evidence_models.ReportEvidence(
    _DEFER, "the run did not test the rewritten head and its tree under the configuration proved for it",
)


def decides(finish: LandedFinish) -> RewriteEvidence:
    """The evidence `finish`'s landed head is routed with; nothing is written.

    A carry of the current evidence where one is proved onto that head, and
    otherwise what a fresh run of the configured commands came to, or the
    REVIEWER route where none may run or a passing run binds nothing.
    """
    reading = _proof.ProofReading(finish.gh, finish.spec, finish.issue, finish.state)
    invalidates = invalidates_current(finish)
    carried = None
    if _settlement.read_current_evidence(finish.state) is not None and not invalidates:
        carried = _carried(reading, finish)
    decided = carried or _verified(reading, finish, invalidates)
    log.info(
        "issue=#%d decided %s evidence for the base rewrite's head %.8s, "
        "invalidating the current evidence: %s; %s",
        finish.issue.number, decided.route.value, finish.head, decided.invalidates,
        decided.reason or "nothing refused",
    )
    return decided


def invalidates_current(finish: LandedFinish) -> bool:
    """Whether the rewrite moved the full tree or the context the current evidence was taken under.

    Equivalence has to be shown rather than assumed: the tree the rewrite
    replaced, the tree it published, and the tree the evidence tested all
    read, and are one, under the context configured now. False where there is
    no current evidence to invalidate. Equal trees under that context whose
    carry is refused invalidate nothing: the evidence still describes the tree
    the rewritten head carries.

    Current evidence that already answers for the landed head -- an earlier
    finish of this landing settled it -- is no rewrite's to move past; it is
    invalidated only where the context configured now is not the one it was
    taken under, which leaves it answering for nothing a route could carry --
    so a newer transaction abandoned over that very move strands no stale
    evidence behind the revision it spent.
    """
    current = _settlement.read_current_evidence(finish.state)
    if current is None:
        return False
    context = current.binding.context_revision == _proof.configured_context_revision()
    if current.binding.target.target_head == finish.head:
        return not context
    candidate = finish.landed.candidate
    trees = {candidate.original_tree, candidate.checkout.tree, current.binding.tested_tree}
    return not (context and candidate.checkout.tree and len(trees) == 1)


def _carried(reading: _proof.ProofReading, finish: LandedFinish) -> RewriteEvidence | None:
    """The current evidence carried onto `finish`'s head, or None where no carry is proved.

    The carry-forward decision answers only for a review subject about the
    head or the approval's unchanged one; the second is refused here, and the
    first proved whole -- and held, as a run is before it starts, to the base
    tip the head's replay was made onto (`rewrite_evidence_proof.standing_refusal`),
    so a head whose recorded tip was blanked with a transaction refused for
    good is carried nothing again.
    """
    head = finish.head
    decided = _carry_forward.carry_forward_decision(reading, head)
    if not isinstance(decided, _carry_forward.CarryForward):
        return None
    about = _review_subjects.ReviewSubject.commit_recorded_in(decided.subject)
    found = _proof.binding_verdict(reading, decided.binding) if about == head else _PRECEDING
    if found.proved:
        found = standing_refusal(finish) or found
    if found.proved:
        return RewriteEvidence(RewriteEvidenceRoute.CARRIED, carry=decided)
    log.info(
        "issue=#%d carries no verification evidence to the rewritten head %s: %s",
        reading.issue.number, head, found.refusal,
    )
    return None


def _verified(reading: _proof.ProofReading, finish: LandedFinish, invalidates: bool) -> RewriteEvidence:
    """A fresh run of the configured commands on the rewritten head, and what it came to.

    One snapshot of the configuration serves the binding and the runner, so
    the binding proved before the run is minted under exactly the commands and
    timeout the runner is handed; the proofs read the configuration again. A
    head read off the base it was counted against ahead of the run starts none
    (`rewrite_evidence_proof.standing_refusal`).
    """
    configured = (tuple(config.VERIFY_COMMANDS), config.VERIFY_TIMEOUT)
    planned = _planned(reading.state, finish, configured)
    found = planned
    if isinstance(planned, _records.EvidenceBinding):
        found = _proof.binding_verdict(reading, planned)
    if found.proved:
        found = standing_refusal(finish) or found
    if not found.proved:
        return RewriteEvidence(RewriteEvidenceRoute.REVIEWER, invalidates, refusal=found)
    run = _verify_runner._run_verify_commands(
        _worktree_paths._worktree_path(finish.spec, finish.issue.number), *configured,
    )
    return _ran(finish, planned, run, invalidates)


def _planned(
    state: PinnedState, finish: LandedFinish, configured: _Configuration,
) -> _records.EvidenceBinding | _evidence_models.ReportEvidence:
    """The binding a passing run of the rewritten head would be, or why there is none.

    The review subject a reviewer of the rewritten head was handed and the
    settled report's publication moved to that head and the subject's requirements;
    the run's commit and tree are the rewritten head and the tree the landing
    read for it, which the proof reads again.
    """
    if not configured[0]:
        return _UNCONFIGURED
    recorded = state.get(_review_subjects.REVIEW_SUBJECT)
    settled = _report_settlement.read_current_report(state)
    requirements = _review_subjects.ReviewSubject.requirements_recorded_in(recorded)
    about = _review_subjects.ReviewSubject.commit_recorded_in(recorded)
    if settled is None or not requirements or about != finish.head:
        return _UNBOUND
    return _records.EvidenceBinding(
        target=_records.EvidenceTarget(
            replace(settled.subject, source_sha=finish.head, requirements_revision=requirements), recorded,
        ),
        source=EvidenceSource.ORCHESTRATOR_EXECUTED,
        tested_sha=finish.head,
        tested_tree=finish.landed.candidate.checkout.tree,
        context_revision=_verify_models._context_revision(*configured),
    )


def _ran(
    finish: LandedFinish,
    planned: _records.EvidenceBinding,
    run: _verify_models.VerifyResult,
    invalidates: bool,
) -> RewriteEvidence:
    """What `run` of the rewritten head comes to, by its own baseline and by what is read again behind that.

    The run's own baseline first: the commit, tree, and context it recorded
    have to be the ones `planned` names, since a run of anything else -- a
    checkout elsewhere as it began, or a baseline it never read -- says
    nothing about the rewritten head, a failure included, and the readings
    behind it cannot tell. Where it holds, `planned` is proved again over the
    issue and its pinned comment read afresh (`rewrite_evidence_proof`), and
    where that proves, the base the head stands on is read again. The first of
    the three to refuse makes the run MOVED, whatever it said.
    """
    bound = _local_runs.local_run_evidence(run, planned.target)
    baseline = (run.commit, run.tree_identity, run.context_revision)
    if baseline == (planned.tested_sha, planned.tested_tree, planned.context_revision):
        found = proves_again(finish, planned)
    else:
        found = _ELSEWHERE
    if found.proved:
        found = standing_refusal(finish) or found
    if not found.proved:
        return RewriteEvidence(RewriteEvidenceRoute.MOVED, invalidates, refusal=found, run=run)
    if bound is not None:
        return RewriteEvidence(RewriteEvidenceRoute.FRESH, invalidates, run=run, fresh=bound)
    if run.status == _verify_models.VERIFY_STATUS_OK:
        return RewriteEvidence(RewriteEvidenceRoute.REVIEWER, invalidates, refusal=_UNBINDABLE, run=run)
    return RewriteEvidence(RewriteEvidenceRoute.FAILED, invalidates, run=run)
