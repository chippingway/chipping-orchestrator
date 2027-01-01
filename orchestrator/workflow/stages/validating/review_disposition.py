# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A returned reviewer's verdict, persisted and its evidence reconciled, then acted on or parked where that is owed.

`disposes_of_the_verdict` takes a returned run from the top, and
`finishes_the_verdict` a verdict an earlier tick left waiting on the pinned
comment, beside a run rebuilt of its round. The record, not the run, says what
was decided about what: a verdict carried out through another round's run, or
on another pull request, would post, push, or squash where nobody reviewed.

A verdict that cannot be persisted is published nowhere and not acted on
(`state._REASON_REVIEWER_UNRECORDED`): evidence dropped for room would leave
what the reviewer reported, a failed check included, off the pull request.

Neither verdict is ready until the evidence it relies on, if any, has settled: a change
request's fix and an approval's squash can each move the head, which would leave a
transaction about the old head that can never settle.

The order of a disposition, and what another road's write does to it, are in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github import GitHubClient, PinnedState
from orchestrator.workflow.engine import (
    review_findings as _findings,
    review_verdict_records as _verdict_records,
    verification_records as _records,
    verification_transaction as _transaction,
)
from orchestrator.workflow.stages.implementing import late_records as _late_records
from orchestrator.workflow.stages.validating import (
    review_claims as _claims,
    review_comment as _review_comment,
    review_coverage as _review_coverage,
    review_handoffs as _handoffs,
    review_parks as _parks,
    review_verdicts as _verdicts,
    review_writes as _review_writes,
    unverified_approvals as _unverified,
)
from orchestrator.workflow.stages.validating.models import _ReviewerDecision, _ReviewerRun
from orchestrator.workflow.stages.validating.review_observations import records_the_review as _records_the_review
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


@dataclass(frozen=True)
class VerdictInHand:
    """A verdict and the evidence claim it relies on, in hand to persist or to act on.

    `refusal` says why a declaration earned no evidence, for the park an
    approval without any takes; "" where it earned some or was never asked.
    `pending` is the transaction a published claim names, to be recorded beside
    it; None for a verdict a later tick finds waiting.
    """

    decision: _ReviewerDecision
    claim: _verdict_records.EvidenceClaim | None = None
    refusal: str = ""
    pending: _records.PendingEvidence | None = None

    @classmethod
    def returned_by(cls, decision: _ReviewerDecision, claimed: _claims.ClaimedEvidence) -> VerdictInHand:
        """The verdict a live round returned as `decision`, its findings concise, beside what `claimed` earned.

        `claimed` was read off the run's own message before the feedback is formatted here
        (`review_findings._concise_findings`), and the claim, its refusal, and its
        transaction are `claimed`'s as they stand: formatting decides nothing.

        It is the one place a review is observed (`review_observations`),
        whose reading of the feedback's findings the decision keeps for its
        handoff's prompt.
        """
        concise = replace(decision, body=_findings._concise_findings(decision.feedback))
        in_hand = cls(concise, claimed.claim, claimed.refusal, claimed.pending)
        read = _records_the_review(concise, in_hand.returned())
        return replace(in_hand, decision=replace(concise, findings=read))

    @classmethod
    def replayed(cls, run: _ReviewerRun, returned: _verdict_records.ReturnedVerdict) -> VerdictInHand | None:
        """The verdict a tick left waiting as `returned`, in hand again over `run`; None where `run` is not its own.

        `run` has to be of the very round and subject the record names, on the
        pull request that subject is on, each read as the record spells it
        rather than as Python compares it (`ReturnedVerdict.reads_back`,
        `ReviewSubject.is_on_pull_request`).
        """
        rebuilt = replace(returned, round_n=run.round_n, subject=run.subject.recorded())
        own = rebuilt.reads_back() and rebuilt == returned
        if not (own and run.subject.is_on_pull_request(run.pr_number)):
            return None
        return cls(_ReviewerDecision(run, returned.verdict, returned.feedback), returned.evidence)

    def returned(self) -> _verdict_records.ReturnedVerdict:
        """The record this verdict is persisted as, ahead of any handoff."""
        decision = self.decision
        return _verdict_records.ReturnedVerdict(
            round_n=decision.run.round_n,
            verdict=decision.verdict,
            subject=decision.run.subject.recorded(),
            feedback=decision.feedback if decision.verdict == _verdict_records.CHANGES_REQUESTED else "",
            evidence=self.claim,
        )

    def _persists(
        self, gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
    ) -> Prepared:
        """Persist the verdict with its transaction in one guarded commit, then publish that; the verdict once ready.

        The claim and its transaction were minted
        together over records that still stand, so a record that reads back
        refused past that is one the comment has no room for. A
        commit otherwise refused, or never confirmed, publishes nothing. The
        publication goes through the dispatcher's own reconciliation; what this
        tick wrote, the settlement included, is what the verdict is held
        against from there.
        """
        returned = self.returned()
        unrecorded = _parks.UNREADABLE
        if returned.reads_back():
            landed = _review_writes.lands_the_verdict(gh, issue, state, returned, self.pending)
            if landed is False:
                return Prepared()
            unrecorded = "" if landed else _parks.NO_ROOM
        if unrecorded:
            log.warning(
                "issue=#%d could not persist its reviewer's verdict (%s); writing "
                "and publishing nothing", issue.number, unrecorded,
            )
            return Prepared(unrecorded=unrecorded)
        if self.pending is not None and _transaction._reconciles_pending_evidence(
            gh, spec, issue, WorkflowLabel.VALIDATING, state,
        ):
            log.info(
                "issue=#%d holds its reviewer's verdict until the verification "
                "evidence it declared is confirmed on PR #%s", issue.number, self.decision.run.pr_number,
            )
            return Prepared()
        ready = _ready(gh, issue, state, returned, dict(state.state_data))
        return Prepared(self if ready else None)

    def _acts(
        self, gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state: PinnedState,
    ) -> None:
        """Carry out this verdict, just proved carried, standing, and settled over the comment as `state` carries it.

        A change request goes to its developer through the decision in hand
        (`review_handoffs.hands_the_request_over`). An
        approval goes to its proof and the approval arc over a gate built on
        its run's checkout (`unverified_approvals.approves`): a proof nobody
        could read holds it, and a refusal parks it only once it is held to its
        subject and its claim once more (`_ready`), measured from the comment
        as its readiness was proved. One in hand with a `refusal` parks with no
        proof asked.
        """
        run = self.decision.run
        if self.decision.verdict == _verdict_records.CHANGES_REQUESTED:
            _handoffs.hands_the_request_over(gh, spec, issue, state, self.decision)
            return
        if self.refusal:
            _parks.parks_unverified(gh, issue, state, run, self.refusal)
            return
        proved_over = dict(state.state_data)
        gate = _late_records._gate(gh, spec, issue, state, run.wt)
        refusal = _unverified.approves(gate, run)
        if refusal is None:
            log.info(
                "issue=#%d could not confirm the evidence its reviewer's approval "
                "relies on; holding the approval for a later tick", issue.number,
            )
        elif refusal and _ready(gh, issue, state, self.returned(), proved_over):
            _parks.parks_unverified(gh, issue, state, run, refusal)


@dataclass(frozen=True)
class Prepared:
    """What preparing one returned verdict leaves its caller.

    `ready` is the verdict persisted, relying on settled evidence or on none,
    and proved to stand -- subject and records -- behind the last request this
    tick made. None where this tick has nothing to act on. `unrecorded` says
    why the verdict could not be persisted at all, with nothing written or
    published (`review_parks.UNREADABLE`, `review_parks.NO_ROOM`), and is ""
    everywhere else.
    """

    ready: VerdictInHand | None = None
    unrecorded: str = ""


def disposes_of_the_verdict(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    decision: _ReviewerDecision,
) -> None:
    """Persist a returned reviewer's verdict and publish its evidence, then act on it or park it where that is owed now.

    `state` is as `prepares_the_verdict` takes it. A verdict the preparation
    answers as `unrecorded` goes to its park (`review_parks.parks_unrecorded`); one it hands
    back ready is acted on over the comment as that preparation last read or
    wrote it; anything else was refused, held, or dropped there, and this tick
    does nothing more.
    """
    prepared = prepares_the_verdict(gh, spec, issue, state, decision)
    if prepared.unrecorded:
        _parks.parks_unrecorded(gh, issue, state, decision.run, prepared.unrecorded)
    elif prepared.ready is not None:
        prepared.ready._acts(gh, spec, issue, state)


def prepares_the_verdict(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    decision: _ReviewerDecision,
) -> Prepared:
    """Persist a returned reviewer's verdict and publish its evidence; the verdict ready to be acted on, if any.

    `state` carries whatever the round staged ahead of the run and nothing of
    its return, which is staged here. The subject is resolved and the comment read again
    ahead of the commit that persists the verdict. Where the subject, or a record the verdict
    stands on, moved, the run's own records are committed with no verdict. A comment that will
    not read writes nothing, and nor does a subject that will not over records that stand. Nor
    does a run that does not name, as a whole number, the pull request its subject names
    (`ReviewSubject.is_on_pull_request`), which is refused before anything is minted, written,
    or published.
    """
    run = decision.run
    if not run.subject.is_on_pull_request(run.pr_number):
        log.warning(
            "issue=#%d its reviewer run names PR #%s where the subject it "
            "reviewed is on PR #%s; acting on nothing", issue.number,
            run.pr_number, run.subject.pr_number,
        )
        return Prepared()
    claimed = _claims.claimed_evidence(issue, state, run)
    stands = _review_coverage._verdict_still_stands(gh, issue, state, run.subject.recorded(), run.resolved_over)
    if stands is None:
        return Prepared()
    _review_writes.stages_the_return(state, run)
    evidence_moved = _review_comment._moved(state.state_data, run.resolved_over, _records.EVIDENCE_RECORDS)
    if run.subject_moved or not stands or evidence_moved:
        _review_writes.lands(gh, issue, state, _review_writes.RETURN)
        return Prepared()
    return VerdictInHand.returned_by(decision, claimed)._persists(gh, spec, issue, state)


def waiting_verdict_ready(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
) -> _verdict_records.ReturnedVerdict | None:
    """The verdict this issue has waiting, where it may be acted on now; None where none may.

    Held against the comment as `state` was read. None where no
    verdict waits, and wherever `_ready` answers no.
    """
    waiting = _verdicts.read_returned_verdict(state)
    if waiting is None:
        return None
    read = dict(state.state_data)
    return waiting if _ready(gh, issue, state, waiting, read) else None


def finishes_the_verdict(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    run: _ReviewerRun,
) -> None:
    """Act on the verdict this issue has waiting, where it is ready now and `run` is its own.

    A verdict of another round, subject, or pull request than `run`'s
    (`VerdictInHand.replayed`) is not acted on, and nothing is written. Past
    that, only once `waiting_verdict_ready` finds it ready: a
    change request is handed over from the record, in the checkout the issue's
    developer resumes in (`review_handoffs.hands_the_waiting_request_over`),
    and an approval goes to its proof and the approval arc in `run`'s checkout.
    """
    waiting = _verdicts.read_returned_verdict(state)
    if waiting is None:
        return
    in_hand = VerdictInHand.replayed(run, waiting)
    if in_hand is None:
        log.warning(
            "issue=#%d its waiting reviewer verdict was not returned in the "
            "round, over the subject, or on the pull request of the run in "
            "hand; acting on nothing", issue.number,
        )
        return
    if waiting_verdict_ready(gh, issue, state) != waiting:
        return
    if waiting.verdict == _verdict_records.CHANGES_REQUESTED:
        _handoffs.hands_the_waiting_request_over(gh, spec, issue, state)
    else:
        in_hand._acts(gh, spec, issue, state)


def _ready(
    gh: GitHubClient,
    issue: Issue,
    state: PinnedState,
    held: _verdict_records.ReturnedVerdict,
    resolved_over: dict,
) -> bool:
    """Whether the persisted verdict `held` may be acted on now: still carried, standing, and its evidence settled.

    Only the verdict the pinned comment carries, as the state in hand read or
    wrote it last -- `resolved_over`: one put in its place is another road's to
    finish, and is never dropped here. It is held to its subject once more
    (`review_coverage._verdict_still_stands`), and its claim judged over that
    reading (`review_claims.claim_standing`): a settlement of the very evidence
    it claims readies it, a transaction still owed holds it, and lost evidence
    drops it, whichever the verdict, as a moved subject does. One claiming no
    evidence waits on none. A reading nobody could take, or a drop refused
    (`review_writes.DROP`), leaves it waiting.
    """
    if _verdicts.read_returned_verdict(state) != held:
        log.info(
            "issue=#%d its pinned comment no longer carries the reviewer "
            "verdict this tick holds; acting on nothing", issue.number,
        )
        return False
    stands = _review_coverage._verdict_still_stands(gh, issue, state, held.subject, resolved_over)
    if stands is None:
        return False
    claim = held.evidence
    standing = _claims.ClaimStanding.SETTLED if claim is None else _claims.claim_standing(state, claim)
    if not stands:
        log.info(
            "issue=#%d the subject its reviewer's verdict is about moved "
            "before it was acted on; dropping the verdict", issue.number,
        )
    elif standing is _claims.ClaimStanding.OWED:
        log.info(
            "issue=#%d holds its reviewer's verdict until the verification "
            "evidence it declared is published", issue.number,
        )
        return False
    elif standing is _claims.ClaimStanding.LOST:
        log.info(
            "issue=#%d drops its reviewer's verdict: the verification evidence it "
            "declared can no longer be published or relied on", issue.number,
        )
    if stands and standing is _claims.ClaimStanding.SETTLED:
        return True
    if _verdicts.drops_the_verdict(state, only=held):
        _review_writes.lands(gh, issue, state, _review_writes.DROP)
    return False
