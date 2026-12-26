# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Read and decide one committed candidate through the late size gate.

The candidate must still be the commit its caller named. Publication
receipts and existing permissions answer before a fresh or resumed count,
and the verdict carries the basis that admitted the publication. What each
answer earns is in `docs/workflow.md#the-size-gate-and-the-late-adjudication`
("The size gate a committed candidate passes").
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator.config import models as _config_models
from orchestrator.github.client import GitHubClient
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.implementing import (
    late_delivery as _delivery,
    late_freeze as _freeze,
    late_gate_permission as _late_gate_permission,
    late_parks as _parks,
    late_reading as _reading,
    late_records as _records,
    late_transfer as _transfer,
    late_verdict as _verdict_owner,
)
from orchestrator.workflow.stages.implementing.captured_report import captured_source
from orchestrator.workflow.stages.implementing.late_gate_models import _HELD, _REFUSED, _Gate, _GateVerdict
from orchestrator.workflow.stages.implementing.models import _AgentWork, _RecoveredWork

log = logging.getLogger("orchestrator.workflow")

def _holds_committed_work(
    gh: GitHubClient,
    spec: _config_models.RepoSpec,
    issue: Issue,
    state: PinnedState,
    work: _AgentWork,
) -> _GateVerdict:
    """Whether the size gate keeps this committed candidate unpublished.

    `held` is the whole of what this tick did with the candidate: it is either
    parked on a reading nobody could take or handed to the late coordinator,
    and on both the caller publishes nothing. Not held means the candidate is
    this repository's to publish exactly as it always was -- small, already
    adjudicated, or never measured because the switch is off -- and the SHA
    beside it is the commit that earned that, which is what the push is then
    named against.
    """
    recovering = isinstance(work, _RecoveredWork)
    recorded = work.candidate_sha if recovering else ""
    return _holds_candidate(_Gate(
        gh=gh, spec=spec, issue=issue, state=state, worktree=work.worktree,
        reconciling=recovering,
        # Every recovery here answers a reading this gate itself recorded --
        # a late park a human replied to, an approval whose push never went
        # out, a frozen pair a crash stranded -- so the switch has nothing
        # left to say about any of them.
        answering=recovering,
        # And each of them proved the checkout on that reading's own commit
        # before handing it over, so the head this owner reads is held to it:
        # the worktree is writable in between, and a commit landing there is
        # a candidate no reading covers.
        candidate=recorded,
        # A report a capture handed off holds the head to the commit it was
        # captured over, beside whatever was recorded -- on a captured run's
        # own disposition, its recovery, the restart shortcut behind either,
        # and a recovery of a recorded candidate alike -- so a head off it,
        # or a record naming another commit, parks before the push the
        # binding would refuse.
        captured=captured_source(state),
    ))


def _holds_candidate(gate: _Gate) -> _GateVerdict:
    """The size question one committed candidate answers, whatever asked it.

    The order of the questions rather than the seam that reaches them, which
    is what lets the gate stand in front of the initial publication and in
    front of a push onto a pull request the remote already carries without
    either seam re-deriving the contract. Every difference between the two is
    in the subject it is handed: the publication the call was entered on, the
    checkout, and whether a developer ran.

    A park a previous reading left is deliberately NOT cleared on the way in.
    Entering the gate is not answering the question it was taken for, and the
    two owners past here that do answer it retire it themselves -- so a tick
    that re-read the pair and missed again leaves the park exactly as it
    found it, rather than durably unparking an issue whose reading still has
    not happened.

    A publication receipt group this build cannot read WHOLE is refused here,
    ahead of every question below, because every road out of this call ends in
    the write that puts a fresh group down -- and the road that answers first
    is the one an install with `DECOMPOSE=off` and no caller-named candidate
    takes, which never reaches the candidate question the rest of the proof
    hangs off. Asked of the record and of no candidate, it costs nothing on an
    ordinary tick and holds before anything is measured, pushed or written.
    """
    if _delivery._holds_a_damaged_receipt(gate):
        return _HELD
    recorded = _records._entered(
        gate, _late_state.read_late_generation(gate.state),
    )
    candidate = _freeze._candidate_commit(gate, recorded)
    if candidate is None:
        return _verdict_owner._unmeasured_verdict(gate, recorded)
    if not candidate.is_frozen:
        return _parks._unnameable(gate, recorded, candidate)
    if _freeze._moved_off_the_caller(gate, recorded, candidate.sha):
        return _HELD
    return _decided(gate, recorded, candidate.sha)


def _decided(
    gate: _Gate, recorded: LateGeneration, candidate_sha: str,
) -> _GateVerdict:
    """What one proved candidate earns, once the checkout is its caller's.

    The two answers past the proof, in the order the record decides them: a
    commit this workflow has already ruled on publishes without a reading, and
    everything else is measured -- the recorded count acted on where there is
    one, a fresh pair frozen and counted where there is not.

    Between them sits the one commit that is neither yet: a REWRITE of a
    change a human already ruled on. It is asked second because every question
    ahead of it is a record read off the pinned comment and this one spends
    two fingerprints and a fresh owner read, and because a commit the record
    already calls decided has nothing left to earn. Refused, the candidate
    falls through to the measurement like any other candidate. A caller that
    may publish on the permit and on NOTHING else is answered by
    `_permitted_only` alone.

    The delivery proof is taken ONCE, at the top and for every candidate,
    because the road past the measurement that rests on it -- a commit this
    stage's own receipt names -- may not take a second reading of its own: a
    second answer is a second chance to disagree with a decision already made.
    It costs no request unless the receipt names the candidate in hand, and
    none at all on a call that froze a publication of its own.

    A proof that FAILED holds the tick rather than falling through to the
    measurement, and it is asked before anything else acts on the candidate.
    `late_delivery` owns which candidates that covers and what the park says.
    """
    delivered = _delivery._delivered_before_the_relabel(gate, candidate_sha)
    if _delivery._holds_an_unprovable_receipt(gate, candidate_sha, delivered):
        return _HELD
    if gate.permit_only:
        return _permitted_only(gate, recorded, candidate_sha, delivered)
    decided = _late_gate_permission._needs_no_measuring(gate, recorded, candidate_sha, delivered)
    permitted = decided or _transfer._carried_over(gate, candidate_sha)
    if permitted:
        log.info(
            "issue=#%d candidate %s %s; publishing it without a reading",
            gate.issue.number, candidate_sha, permitted,
        )
        return _verdict_owner._unmeasured_verdict(
            gate, recorded, _GateVerdict(
                held=True,
                candidate_sha=candidate_sha,
                permitted_sha="" if decided else candidate_sha,
                basis=_late_gate_permission._admitted_by(decided),
                delivered_pr=delivered.number,
            ),
        )
    answered = (
        recorded.candidate_sha == candidate_sha
        and recorded.additions is not None
    )
    held = (
        _reading._reconciled_measurement(gate, recorded) if answered
        else _reading._freshly_measured(gate, recorded, candidate_sha)
    )
    return _held_or_published(candidate_sha, held)


def _permitted_only(
    gate: _Gate,
    recorded: LateGeneration,
    candidate_sha: str,
    delivered,
) -> _GateVerdict:
    """What a candidate may publish on where a permit is the only licence.

    One question and no fallbacks. The caller is finishing a publication
    rather than deciding one -- the push it was leased for is already owed --
    so what it needs to know is whether the permission may be spent, and every
    other answer this gate can give is about something else.

    That is why the three records that skip a reading are not asked here, and
    the switch is not either.

    The delivery proof above is still taken, because it is the one answer that
    is not about licensing: a commit the record says this stage already pushed
    and this host cannot confirm holds the tick whatever a permit says.

    A refusal is handed back rather than parked or routed: nothing was
    measured, nothing was decided, and the caller owns what it means where it
    stands.
    """
    permitted = _transfer._carried_over(gate, candidate_sha)
    if not permitted:
        log.warning(
            "issue=#%d candidate %s earned no permit and its caller may "
            "publish it on nothing else; refusing rather than measuring a "
            "commit an interrupted push is already leased for",
            gate.issue.number, candidate_sha,
        )
        return _REFUSED
    log.info(
        "issue=#%d candidate %s %s; publishing it on that permit alone",
        gate.issue.number, candidate_sha, permitted,
    )
    return _verdict_owner._unmeasured_verdict(
        gate, recorded, _GateVerdict(
            held=True,
            candidate_sha=candidate_sha,
            permitted_sha=candidate_sha,
            basis=_late_gate_permission._admitted_by(""),
            delivered_pr=delivered.number,
        ),
    )


def _held_or_published(
    candidate_sha: str, held: bool,
) -> _GateVerdict:
    """One reading's answer as the verdict its caller publishes or holds by."""
    if held:
        return _HELD
    return _GateVerdict(held=False, candidate_sha=candidate_sha)
