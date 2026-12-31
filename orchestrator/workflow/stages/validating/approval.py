# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Everything an approved review still has to survive before it hands off.

`_finalize_validating_approval` runs the approval's local verify gate and
squashes only over a subject still standing behind it.
`_squashed_and_handed_off` is the tail that road shares with the recovery of a
squash an earlier tick did not finish. What each write of that tail is held to
is `handoff`'s; what each step proves, and what a later tick finishes, is in
`docs/state-machine.md#_handle_validating-label-workflowvalidating`.
"""
from __future__ import annotations

import logging
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.git.publication import models as _publication
from orchestrator.github import client as _client, pinned_state as _pinned_state
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow.engine import (
    report_commits as _commits,
    review_subjects as _review_subjects,
    verification_proof as _proof,
    verification_records as _evidence_records,
    verify_failure_notices as _verify_failures,
)
from orchestrator.workflow.late_split import collapses as _collapses, handoffs as _late_handoffs
from orchestrator.workflow.stages.validating import (
    handoff as _handoff,
    review_comment as _review_comment,
    review_coverage as _review_coverage,
    review_parks as _review_parks,
    review_verdicts as _verdicts,
    squash as _squash,
    squash_evidence as _squash_evidence,
    verify as _verify,
)
from orchestrator.workflow.stages.validating.state import _REASON_SQUASH_FAILED
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# What a write the squash tail makes is about to do, for the log where the
# comment moved under the requests ahead of it, or would not read.
_HELD = "write what its squash left over the records it holds"

# What a verify gate reports where the approval may go on: its commands
# passed, or none are configured to run.
_VERIFIED = frozenset(("ok", "not_run"))

# Where a failed squash left the branch, spelled as the park comment reads it:
# what an operator does next differs entirely by which of the four it is.
_LEFT_INTACT = (
    "the original commits are still on the branch and the PR was not "
    "relabeled. Manual intervention needed (squash + force-push by hand, or "
    "set `SQUASH_ON_APPROVAL=off` and re-run the reviewer)."
)


_LEFT_COLLAPSED = (
    "this issue records a squash it could not finish, so the branch is NOT "
    "standing on the commits the reviewer approved and the PR was not "
    "relabeled. Nothing was discarded -- that history is still reachable from "
    "the head the record names, in the reflog. Reconcile the branch (or "
    "repair the pinned comment) and the next tick finishes the recorded "
    "squash; `SQUASH_ON_APPROVAL=off` does not undo one that already ran."
)


_LEFT_BURIED = (
    "this issue records a squash it could not finish and the branch has grown "
    "PAST the head that record names, so nothing was rewritten and the PR was "
    "not relabeled. The commits the reviewer approved are still in this "
    "branch's own history, under whatever was committed on top of them -- not "
    "in the reflog. Reconcile the branch (or repair the pinned comment) and "
    "the next tick answers from what it finds."
)


_LEFT_UNKNOWN = (
    "nothing here can say where that leaves the branch -- the record it "
    "carries, the head that record names, or the head the checkout is "
    "standing on is not one this tick could account for -- so the commits the "
    "reviewer approved are neither shown to be at HEAD nor shown to be off "
    "it, and the PR was not relabeled. Nothing was discarded and nothing was "
    "pushed. Reconcile the checkout (or repair the pinned comment) and the "
    "next tick answers from what it finds; `SQUASH_ON_APPROVAL=off` does not "
    "undo a squash that already ran."
)


# The end of the handoff record, decided on every record the tail holds as the
# comment read again just ahead of it spells them.
_ENDS = _commits.ReportWrite(
    owned=frozenset((_late_handoffs.LATE_COLLAPSE_HANDOFF,)), decided_on=_handoff.HELD_ON,
)

# The notice each of the four readings earns. Spelled as a mapping rather
# than a chain of tests, because the reading is the squash owner's and this
# stage's only job with it is to say the right sentence.
_LEFT = MappingProxyType({
    _publication.BRANCH_INTACT: _LEFT_INTACT,
    _publication.BRANCH_COLLAPSED: _LEFT_COLLAPSED,
    _publication.BRANCH_BURIED: _LEFT_BURIED,
    _publication.BRANCH_UNKNOWN: _LEFT_UNKNOWN,
})


def _park_squash_failure(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    squashed,
    held: _handoff._Held,
) -> None:
    """Park a squash that failed, saying where it left the branch.

    `squashed` is the failed outcome, its error and where it left the branch,
    and `held` what the tail holds -- the verdict of the approval whose squash
    it was, the only one the park retires.

    A park already standing for this reason posts nothing: what the tick staged,
    with the end of that verdict, goes out in a guarded commit of its own
    (`handoff.RETIRES`). Any other goes down through
    `review_parks.parks_the_failed_squash`.
    """
    if state.get(_pinned_keys.AWAITING_HUMAN) and state.get(_pinned_keys.PARK_REASON) == _REASON_SQUASH_FAILED:
        # The recovery retries every tick, so a fresh mention would be one per poll.
        _verdicts.drops_the_verdict(state, only=held.verdict)
        held.lands(gh, issue, state, _handoff.RETIRES)
        return
    left = _LEFT[squashed.standing]
    _review_parks.parks_the_failed_squash(
        gh, issue, state, f"squash-on-approval failed ({squashed.error}); {left}", held,
    )


def _squashed_and_handed_off(gate, branch: str, pr_number, held: _handoff._Held) -> None:
    """Squash what the branch carries and hand the issue on, or stop.

    It stops ahead of the handoff where the size gate held the squash, the records
    in hand moved or would not read, the squash failed, or posting a notice it owed
    raised.

    `pr_number` is the pull request the squash subject may reference
    (`squash._squash_and_force_push`). It is read as an identity before the
    squash sees it, so a value that is not a whole positive number references
    nothing. `held` is what the tail holds across its writes (`handoff._Held`).
    """
    gh, issue, state = gate.gh, gate.issue, gate.state
    squashed = _squash._squash_and_force_push(
        held.follows(gate), branch, _pinned_values.as_identity(pr_number),
    )
    if squashed.held:
        # The gate owns the issue from here (`models._SquashOutcome`). A park it took
        # is worded already, and any flag it left in memory is this write's to carry.
        if _handoff._holds_its_records(gh, issue, state, _HELD, held):
            _verdicts.drops_the_verdict(state, only=held.verdict)
            held.lands(gh, issue, state, _handoff.RETIRES)
        return
    if not _handoff._holds_its_records(gh, issue, state, "finish its squash under the approval it holds", held):
        return
    if not squashed.success:
        _park_squash_failure(gh, issue, state, squashed, held)
        return
    pinned_pr = state.get(_pinned_keys.PR_NUMBER)
    if not _handoff._squash_notice_posted(gh, issue, state, pinned_pr, squashed.count):
        # The collapse record is kept: the notice's count is on it.
        if _handoff._holds_its_records(gh, issue, state, _HELD, held):
            _verdicts.drops_the_verdict(state, only=held.verdict)
            held.lands(gh, issue, state, _handoff.RETIRES)
        return
    # Behind the notice on purpose: the snapshot the seed is read off carries
    # the notice's own id, so the walk can step past it.
    _handoff._seed_in_review_handoff_watermarks(gh, issue, state, pinned_pr)
    _persists_then_relabels(gate, squashed.sha, held)


def _persists_then_relabels(gate, sha, held: _handoff._Held) -> None:
    """Land everything this handoff owes durably, and only then move the label.

    The write ends the collapse record. Staged in its place is the commit the move is owed over: `sha`, the commit the
    squash answered with, or, where it named none, the head the approval was given; whether that is still there when the
    write lands is the squash's evidence's to say (`SquashEvidence.stages`). Everything the caller staged rides the
    write, with the end of the verdict `held` holds, the end of any park, and what that evidence owes the commit,
    decided ahead of the comment the write is laid over, since the decision is requests of its own.

    The label moves only behind a write that landed, and only while that
    evidence answers for the commit (`SquashEvidence.answers`) and the approval
    still holds over it (`review_coverage._approval_holds`).
    """
    gh, issue, state = gate.gh, gate.issue, gate.state
    state.clear_park()
    _collapses.settle_pending_collapse(state, sha)
    published = sha or _review_subjects.ReviewSubject.commit_recorded_in(
        state.get(_review_subjects.APPROVED_SUBJECT),
    )
    _late_handoffs.record_settled_handoff(state, published)
    carried = _squash_evidence.carried_onto(
        _proof.ProofReading(gh, gate.spec, issue, state), published, held.gate_run,
    )
    if not _handoff._holds_its_records(gh, issue, state, _HELD, held):
        return
    _verdicts.drops_the_verdict(state, only=held.verdict)
    if not held.settles(gh, issue, state, carried, _handoff.HANDOFF):
        return
    if not (carried.answers and _review_coverage._approval_holds(gh, issue, state, published)):
        log.info(
            "issue=#%s finished its squash under an approval whose evidence "
            "does not answer for %s yet, or that no longer covers, or could "
            "not be read against, the evidence, report, requirements, and "
            "head the issue carries; holding the move to documenting",
            issue.number, published,
        )
        return
    _hands_to_documenting(gh, issue, state, held)


def _hands_to_documenting(
    gh: _client.GitHubClient,
    issue: Issue,
    state: _pinned_state.PinnedState,
    held: _handoff._Held,
) -> None:
    """Move the label a finished handoff owes, and end the record of it.

    Nothing is moved or ended where the comment no longer carries the records
    in hand (`handoff._holds_its_records`). A returned verdict still waiting --
    a later review's, or this approval's own where the tick that squashed it
    died before ending it -- holds the label where it is, and the record ends
    all the same. A relabel that does not land is logged rather than raised,
    and leaves the record for the next tick.

    The record goes in a write of its own, BEHIND the label rather than ahead
    of it, because it is the label that it is about -- composed over the
    comment read again once the label has moved (`_ENDS`), and only where that
    comment still carries this handoff's record beside the records the move was
    taken over.
    """
    # Taken before any reading here could carry another road's record onto the state.
    finished = _late_handoffs.read_settled_handoff(state)
    if not _handoff._holds_its_records(gh, issue, state, "move its label past the approval it holds", held):
        return
    if _verdicts.read_returned_verdict(state) is None:
        try:
            gh.set_workflow_label(issue, WorkflowLabel.DOCUMENTING)
        except Exception:
            log.exception(
                "issue=#%s could not relabel to documenting behind a finished "
                "squash; leaving the handoff recorded for the next tick",
                issue.number,
            )
            return
    else:
        log.info(
            "issue=#%s has a later reviewer verdict waiting beside the squash "
            "it finished; ending the handoff without moving the label past it",
            issue.number,
        )
    if not finished:
        return
    durable = _review_comment._read(gh, issue, state, "end the handoff behind the label it moved")
    if durable is None:
        return
    moved = _review_comment._moved(durable.state_data, state.state_data, _handoff._HELD_RECORDS)
    moved += _review_comment._moved(
        durable.state_data, held.comment, (*_handoff._APPROVED_OVER, *_handoff._HELD_APART),
    )
    if moved or _late_handoffs.read_settled_handoff(durable) != finished:
        log.info(
            "issue=#%s its pinned comment no longer carries the squash handoff "
            "this tick finished, or the records it was finished over; leaving "
            "the record as it stands", issue.number,
        )
        return
    _late_handoffs.clear_settled_handoff(durable)
    held.lands(gh, issue, durable, _ENDS)


def _finalize_validating_approval(
    gate, reviewer_run, branch: str,
) -> None:
    """Finalize an approved review: verify gate, approval comment, the approved
    subject, optional squash, in_review handoff watermarks, then relabel to
    `documenting`.

    An empty `VERIFY_COMMANDS` goes on without being evidence that anything passed.
    Any other result short of `ok` parks only over the subject still standing
    behind the gate (`_stands_behind_the_gate`), held to it once more behind the
    park's own notice (`review_parks`). Where it does not stand, nothing is parked
    and what the run left is written; where nothing may be written, nothing is.
    """
    state = gate.state
    verify = _verify._runs_the_gate(reviewer_run.wt)
    held = _handoff._Held.of_the_approval(state, reviewer_run, verify)
    stands = _stands_behind_the_gate(gate, reviewer_run, held)
    if stands is None:
        return
    if stands and verify.status in _VERIFIED:
        _squashes_the_approval(gate, reviewer_run, branch, held)
        return
    if stands:
        # What the run left is the park's own to write, whether or not it lands.
        _review_parks.parks_over_the_subject(
            gate.gh, gate.issue, state, reviewer_run.measured_over(held.comment),
            (*_verify_failures._verify_failure_park(verify), None, held.verdict),
        )
        return
    # An approval whose subject or evidence moved is dropped, and one whose would
    # not read is held; either way what the run left is the write owed.
    held.lands(gate.gh, gate.issue, state, _handoff.RETIRES)


def _squashes_the_approval(gate, reviewer_run, branch: str, held: _handoff._Held) -> None:
    """Announce, record, and squash an approval its verify gate let go on, over the subject still standing.

    The approval comment is a request of its own, so the subject, the checkout
    (`handoff._Held.checkout_stands`), the evidence (`handoff._Held.evidence_stands`), and last
    the pinned comment (`handoff._holds_its_records`), past which nothing goes on where it moved
    or would not read, are asked behind it. The first of the subject, checkout, and evidence
    not proved to stand decides: moved, it drops the verdict, and unread, it keeps it, and either
    way what the run left is written without the approval. Otherwise the approval is staged beside
    the evidence it was proved over, written by whichever write the squash road makes.
    """
    gh, issue, state = gate.gh, gate.issue, gate.state
    _handoff._post_approval_comment(gh, issue, state, reviewer_run)
    stands = _review_coverage._subject_still_stands(gh, issue, state, held.subject)
    proved = stands and held.checkout_stands(gate) and held.evidence_stands(gate)
    if not _handoff._holds_its_records(gh, issue, state, "squash under the approval it posted", held):
        return
    if not proved:
        if proved is False:
            _verdicts.drops_the_verdict(state, only=held.verdict)
        held.lands(gh, issue, state, _handoff.RETIRES)
        return
    held.records_the_approval(state, reviewer_run.subject)
    _squashed_and_handed_off(gate, branch, reviewer_run.pr_number, held)


def _stands_behind_the_gate(gate, reviewer_run, held: _handoff._Held) -> bool | None:
    """Whether an approval's subject still stands once its verify gate has run; None where nothing may be written.

    The subject is resolved first, then, where it stands, the evidence the held verdict was
    proved over, and the comment read behind them, the last of these requests. What another
    road wrote meanwhile is carried onto the state, and that reading is what `held` measures
    the next one from. A comment that will not read is None, and so is one another road
    parked, or put a collapse record on, meanwhile: the verdict waits.

    A subject or evidence nobody could read is no proof either way: it is False,
    with the verdict left for a later tick. A subject proved to have moved,
    evidence proved no longer to stand, or a record the approval was proved over
    that moved is False with that verdict's end staged.
    """
    stands = _review_coverage._subject_still_stands(gate.gh, gate.issue, gate.state, held.subject)
    proved = stands and held.evidence_stands(gate)
    reread = _review_comment._records_stand(
        gate.gh, gate.issue, gate.state, reviewer_run.resolved_over, persisted=True,
    )
    if reread is None:
        return None
    held.comment = reread.read
    if _review_comment._moved(reread.read, reviewer_run.resolved_over, _handoff._HELD_APART):
        log.info(
            "issue=#%s another road parked it, or recorded a squash on it, while its "
            "approval's verify gate ran; acting on and writing nothing over that, and "
            "keeping the verdict for a later tick", gate.issue.number,
        )
        return None
    moved = not reread.stood or bool(_review_comment._moved(
        reread.read, reviewer_run.resolved_over, (*_evidence_records.EVIDENCE_RECORDS, *_handoff._APPROVED_OVER),
    ))
    if moved or proved is False:
        _verdicts.drops_the_verdict(gate.state, only=held.verdict)
    return not moved and bool(proved)
