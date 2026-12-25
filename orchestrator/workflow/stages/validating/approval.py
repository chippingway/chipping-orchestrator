# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Everything an approved review still has to survive before it hands off.

The reviewer's verdict is not the last gate. The local verify run comes first
so an obviously-broken branch never reaches `in_review`, where the next reader
is a human deciding whether to merge; a default-empty `VERIFY_COMMANDS`
short-circuits to an explicit not-run result that advances without claiming
anything passed, and a failure parks in `validating` with a durable
reason rather than advancing. The squash follows, and its failure parks
WITHOUT relabeling on purpose -- the original commits are still on the branch,
and only a human can decide whether to keep the history or force it flat. The
notice it parks with says which of the four places the failure left the branch
in, because the errand differs: the approved commits at HEAD, the approved
commits off the tip and in the reflog behind a recorded head, the approved
commits still in the branch's own history under work committed on top of them,
or a reading that placed them nowhere at all.

The arc is reached only through the approval proof (`unverified_approvals`),
from a returned approval persisted with the evidence it rests on
(`review_verdicts`) -- in the tick its reviewer returned, or in a later one
finishing the approval left waiting (`review_resume`). Either way it holds one
verdict at most: the approval its own run returned, of that round and subject,
waiting on the pinned comment (`handoff._Held`). Every write the arc makes
retires that verdict and no other -- one another road put in its place is that
road's to finish -- save where the subject could not be read, which is no
proof the approval stands or fell: that write keeps it for a later tick, and
no second reviewer is spent answering a round already reviewed.

Behind the verify gate, whatever it said, the subject is resolved again and
the pinned comment read last, since a verification can run long enough for the
report to be edited, the head pushed, the issue edited or pointed at another
pull request, a later report or verification evidence settled, or the verdict
replaced -- and an approval of the earlier subject is not one the squash may be
taken under, nor a failure of it one to ask a human about. What moved there is
carried before anything is written, and a move refuses the approval: the run is
recorded and the next tick's reviewer is handed the subject as it stands. The
evidence the held verdict was proved over is proved again behind the gate and
behind the approval comment as well (`handoff._Held.evidence_stands`), since
its artifact can be deleted or edited on the pull request where no pinned
record shows it, and evidence that no longer proves refuses the approval the
same way. So does a checkout that no longer stands on the head the approval
was of, or carries changes nobody committed, once the approval comment is
posted (`handoff._Held.checkout_stands`): the branch is taken from it. A
failed gate over the subject still standing parks through the funnel every park
of a reviewed subject takes (`review_parks`), which holds it to that subject
once more behind its notice. What the approval covers is recorded only once the
gate has passed and the approval comment is posted, and the subject resolved
and the comment read once more behind that comment, ahead of the squash: the
comment is a request long enough for any of those moves too, and a squash
taken over one publishes work nobody reviewed. That record rides whichever
write the tail makes, beside the pull request, the head, the requirements, and
the developer report the reviewer was handed -- and beside the evidence claim
the approval was proved over, which every later move of it past the squash is
held to as far as the rewrite leaves it provable -- its records and its
artifact (`approved_evidence`) -- the recovery of a squash an
earlier tick began included.

A rewrite leaves the evidence the approval rests on answering for the head
the reviewer was handed rather than the one the rewrite published, so the tail
carries it onto that head only by tree equivalence (`squash_evidence`) --
the run the verify gate made on the approved head in its place, where that
run binds, as orchestrator-executed evidence naming the commit it ran on, and
the reviewer's own evidence where it does not: an empty configuration, which
runs nothing, and the recovery of a squash an earlier tick began, which runs
no gate. The carry is decided ahead of the comment its handoff write is laid
over, staged into that write with the approval's claim pointed at the carried
transaction, and the relabel held for the next tick, whose reconciliation
publishes and settles it ahead of the handoff that moves the label. A refused
carry invalidates the evidence and drops the handoff in that same write, for
a fresh reviewer.

The tail both roads share holds its relabel until the approval still covers
the report, the requirements, and the head the rewrite published, each read
afresh once it is published -- on the road that finishes a squash an earlier
tick began, a second asking: the report and requirements are held to that
approval before anything is pushed as well (`squash_approval`) -- and posts
its notice, writes its
handoff, parks its failure, and moves the label only while the pinned comment
still carries the report, pull-request, verdict, and evidence records in hand
(`handoff._holds_its_records`). Each of those writes is laid over the comment
as read just ahead of it, so what another road wrote behind the approval
comment, a notice, or the relabel is kept, and lands as a guarded commit over
the comment read afresh (`squash_writes`), decided on those records, the
review subjects and the approval's claim, the report debt, the park, and the
collapse record and its handoff as that reading spells them
(`handoff.HELD_ON`): one another road moved under the commit, an owned field
it moved, a comment that will not read or parse or was replaced, or a
candidate past what one comment holds refuses the write with nothing written
-- recording only what the tail posted, and retiring the verdict it holds
where a record the approval was proved over moved -- and an edit GitHub never
confirmed is acted on no further. A park or a collapse record another road
put down behind any request of the arc, the verify gate included, is neither
laid over the state nor cleared or ended by it: the arc writes nothing over
it but what it posted, and the verdict waits for a later tick. Nothing
that depends on a write that did not land is made: no park reported, no
handoff ended, no label moved. The squash is handed a client that guards and
follows its own writes -- the collapse record it puts down before the
rewrite, the size gate's (`squash_writes`): each is held to the same records,
laid over the comment first, and landed through the same commit, one whose
records moved or whose commit did not land refused as GitHub refusing it
would be, and the reading behind the squash is measured from the last of
them, or from the reading before it where it wrote none. So a field another
road wrote while it ran is kept too, and the push goes to the pull request the
tail was handed. Every later
reader that would act on this approval -- the settled handoff below, the
in_review stage -- holds it to that report, so a report that changes on an
unchanged commit is sent back to a reviewer rather than carried past one. The
same record retires the final-docs verdict and the ready ping an earlier
approval left, since each is keyed on a head this approval may share.

The ordering inside the handoff matters too. The squash notice is posted
BEFORE `handoff` is asked to seed the watermarks, so that its own id lands in
the recorded orchestrator set and the seed walk steps past it; the reverse
order would hand in_review an informational post as fresh human PR feedback
and wake the dev on it.

A notice that was OWED and did not post is the one step that stops the
handoff, and what stops it is the record. The count that notice is worded
from lives on the pinned comment and nowhere else, so dropping it there would
put the announcement beyond every later tick; kept, the next tick's recovery
finds the collapse the remote already carries, republishes it as the leased
no-op it is, and words the notice again.

The relabel goes to `documenting`, not straight to `in_review`: the final docs
pass runs against the approved head, and everything seeded here survives that
hop. It goes LAST, behind the pinned write rather than ahead of it, because
the record of an unfinished collapse ends in that write: past the relabel the
issue belongs to a stage that never runs this recovery, so a process dying
between the two would leave a claim standing that nothing there would ever
answer -- and the watermarks the same write carries would be lost with it. A
returned verdict still waiting there is a later review of the branch than the
approval this handoff finishes, so the label is not moved past it. One
persisted while the relabel runs, or a squash handoff another road puts down
then, is past every reading here: the move lands over it, and the documenting
tick that finds it hands the issue straight back to this stage, which answers
both, before any docs pass runs.

That write does not leave the boundary empty, though, because the relabel can
fail on its own, and the write itself can land with its response lost. What it
ends is the CLAIM; what it leaves is the commit the move is owed over -- for
an approval that collapsed nothing as much as for one that did, over the head
it was given -- and the route ahead of the next reviewer reads that and moves
the label rather than running a second review over a branch already approved,
squashed, and published. The record of it is dropped behind the label, in a
guarded commit of its own over the comment read again once the label has
moved.
"""
from __future__ import annotations

import logging
from types import MappingProxyType

from github.Issue import Issue

from orchestrator.git.publication import models as _publication
from orchestrator.github import (
    client as _client,
    pinned_state as _pinned_state,
)
from orchestrator.workflow.engine import (
    report_commits as _commits,
    review_subjects as _review_subjects,
    verification_proof as _proof,
    verify_failure_notices as _verify_failures,
)
from orchestrator.workflow.late_split import (
    collapses as _collapses,
    handoffs as _late_handoffs,
    payloads as _payloads,
)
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
from orchestrator.workflow.stages.validating.models import _ReviewerRun
from orchestrator.workflow.stages.validating.state import _PARK_REASON, _REASON_SQUASH_FAILED
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The pull request this issue's work is on, read off the pinned comment rather
# than off a reviewer run: the tail below is reached with one behind it and
# without, and the record is the same either way. The squash subject is the one
# thing each road hands its own number to, beside the gate and the branch.
_PR_NUMBER = "pr_number"

# The park flag both roads here read and write, spelled beside the pull
# request for the same reason: the tail below is reached from a reviewer's
# approval and from a recovery a park is already standing over.
_AWAITING_HUMAN = "awaiting_human"

# What a write the squash tail makes is about to do, for the log where the
# comment moved under the requests ahead of it and nothing it holds is written.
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


# The end of the handoff record behind the label it was owed, decided on every
# record the tail holds as the comment read once the label moved spells it.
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
    it was, the only one the park retires (`_squashed_and_handed_off`).

    No two of the four are the same place and a human acts on the difference.
    The ordinary failure aborts before anything destructive or restores what
    it rewound, so the commits the reviewer approved are on the branch and
    squashing by hand starts from them. A failure taken over a collapse this
    tick could not finish leaves the branch standing on the squash -- the
    approved history is in the reflog and on the remote, not at HEAD -- so an
    operator told to squash it by hand would be looking for commits that are
    not there. A branch that grew PAST the recorded head is neither: nothing
    was rewritten, so those commits are in its own history under the work on
    top of them, and the reflog sentence would send that operator straight
    past them. And a failure the squash owner could not place at all says so,
    since named as any of the others it points somewhere nothing established.

    The park itself goes down through `review_parks`, which prepares it as
    the guarded commit it lands as before its notice, holds it to the records
    in hand and to the approved subject behind that notice, lands it only
    behind a notice that was identified, and reports it once its commit is
    down (`parks_the_failed_squash`). A park already standing for this reason
    retires the verdict in a guarded commit of its own (`handoff.RETIRES`).
    """
    if state.get(_AWAITING_HUMAN) and state.get(_PARK_REASON) == _REASON_SQUASH_FAILED:
        # Already parked on a squash that would not go: the notice is on the
        # thread and the condition behind it is one only a human ends. The
        # recovery retries every tick, so a fresh mention here would be one
        # per poll for an answer nobody can give any faster.
        _verdicts.drops_the_verdict(state, only=held.verdict)
        held.lands(gh, issue, state, _handoff.RETIRES)
        return
    left = _LEFT[squashed.standing]
    _review_parks.parks_the_failed_squash(
        gh, issue, state, f"squash-on-approval failed ({squashed.error}); {left}", held,
    )


def _squashed_and_handed_off(gate, branch: str, pr_number, held: _handoff._Held) -> None:
    """Squash what the branch carries and hand the issue on, or stop.

    The whole of what an approval owes past the reviewer, and the whole of
    what a collapse an earlier tick did not finish owes without one: the same
    squash call, the same notice, the same watermarks, the same write, the
    same relabel. Both roads reach it because the answer is about the BRANCH
    rather than about which reading sent them -- a recovery that finished a
    landed collapse owes the pull request exactly the announcement the tick
    that made it would have posted, and the label it never moved. The
    recovery reaches it only under the approval its squash was begun under,
    still standing behind the push, or over a landing this issue's own receipt
    proves, whose push is leased on the commit it already published: anything
    else is parked ahead of it (`squash_approval`).

    The subject the size gate decides about, and the branch the rewrite
    lands on, are handed in rather than rebuilt: each road already holds
    every part of them, and the checkout in particular is one only that road
    may decide -- a recovery reads the worktree where it stands and rebuilds
    it only where it is absent.

    `pr_number` is handed in on the same terms: the pull request the squash
    subject references, which the approval holds on its reviewer run and the
    recovery reads off the pinned comment. It is read as an identity before
    the squash sees it, so a value that is not a whole positive number
    references nothing rather than spelling a pull request no link reaches.

    `held` is what the tail holds across its writes (`handoff._Held`): the
    returned verdict the approval behind this squash finishes, the only one
    any write here retires -- the recovery of a squash an earlier tick did not
    finish holds none, so a verdict persisted since, a later round's, is left
    for the road that finishes it and holds the relabel
    (`_hands_to_documenting`) -- the subject that approval was of, and the
    pinned comment as the tail last read or wrote it.

    The squash is reached on every approval, whatever `SQUASH_ON_APPROVAL`
    says. The switch decides whether a NEW collapse is made and the squash
    owner asks it there: a collapse an earlier tick already made has to be
    finished either way, and an issue with nothing recorded costs an install
    with the switch off no probe, no reading, and no write.

    The last two steps are ordered and neither is optional. The pinned write
    ends the collapse record and lands BEFORE the relabel, since past the
    label the issue belongs to a stage that never runs the squash recovery --
    and what it leaves in that record's place is the commit the relabel is
    owed over, so a move that does not land, or a write whose response was
    lost, is the next tick's to make rather than the next reviewer's to
    re-review. And a notice this squash OWED and
    could not post stops the handoff outright: the count it is worded from
    lives on that record, so it is kept, the label stays, and the next tick
    finishes the collapse the remote already carries and announces it then.

    A park this recovery took over an earlier attempt ends here too. Reached
    from the recovery road, the issue may be standing on one -- the branch was
    reconciled or the comment repaired, and the retry is what proves it -- and
    an `awaiting_human` carried past the relabel would hold the issue in
    `documenting` over a condition nobody is waiting on any more.
    """
    gh, issue, state = gate.gh, gate.issue, gate.state
    # The squash writes the state in hand wherever it writes, and what it
    # hands back does not say whether it did: its gate's client follows those
    # writes, so the reading behind it is measured from the last one -- or,
    # where it wrote nothing, from the comment as the tail read it before.
    squashed = _squash._squash_and_force_push(
        held.follows(gate), branch, _payloads.as_identity(pr_number),
    )
    if squashed.held:
        # The gate owns the issue from here, and it owns it in one of two
        # shapes. Routed, the squashed commit is on the branch, the label is
        # the adjudication's, and an authorized settlement publishes it -- so a
        # `_park_squash_failure` over that would post a notice about a failure
        # that did not happen and put `awaiting_human` on an issue an agent is
        # about to run for. PARKED, the gate has already worded the notice its
        # own reading earned and left the flags in memory for whoever ran it.
        # The write is this caller's either way: the routed hold made its own
        # and this one changes nothing, while the park has nothing behind it
        # to carry the flags to the pinned comment -- and an issue left with a
        # frozen candidate, no `awaiting_human`, and no `park_reason` is one
        # every later tick re-runs the reviewer on -- unless the comment moved
        # under the rewrite, where only what was posted is recorded over it.
        if _handoff._holds_its_records(gh, issue, state, _HELD, held):
            _verdicts.drops_the_verdict(state, only=held.verdict)
            held.lands(gh, issue, state, _handoff.RETIRES)
        return
    # The rewrite and its force-push are time another road can settle a later
    # report or evidence revision in, point the issue at another pull request,
    # or replace the verdict this approval finishes -- and everything below
    # would write the records in hand back over any of them and move the label
    # under an approval of them. Nothing more is posted, and nothing is
    # written but what was (`handoff._holds_its_records`); the collapse the
    # squash recorded is the next tick's recovery to finish, over the records
    # the comment carries then. Each write below follows requests of its own
    # and is held to the same records again before it goes out, the verdict
    # retired only then.
    if not _handoff._holds_its_records(gh, issue, state, "finish its squash under the approval it holds", held):
        return
    if not squashed.success:
        _park_squash_failure(gh, issue, state, squashed, held)
        return
    pinned_pr = state.get(_PR_NUMBER)
    if not _handoff._squash_notice_posted(gh, issue, state, pinned_pr, squashed.count):
        # The notice this collapse owed did not go out, and the count behind
        # it is on the record the next tick would drop. Keep it, persist what
        # did land, and leave the label here: the recovery republishes the
        # commit the remote already carries and words the notice again.
        if _handoff._holds_its_records(gh, issue, state, _HELD, held):
            _verdicts.drops_the_verdict(state, only=held.verdict)
            held.lands(gh, issue, state, _handoff.RETIRES)
        return
    # Behind the notice on purpose: the snapshot the seed is read off carries
    # the notice's own id, so the walk steps past it. Seeded ahead of the post
    # instead, that notice would reach in_review as fresh human PR feedback
    # and wake the dev on an informational orchestrator post.
    _handoff._seed_in_review_handoff_watermarks(gh, issue, state, pinned_pr)
    _persists_then_relabels(gate, squashed.sha, held)


def _persists_then_relabels(gate, sha, held: _handoff._Held) -> None:
    """Land everything this handoff owes durably, and only then move the label.

    The label is moved only while the approval it is owed over still covers
    the evidence it was proved over -- its records and its artifact, the parts
    of the proof the rewrite left standing (`approved_evidence.stands`) -- the
    report the pull request carries and the requirements the issue carries,
    read afresh, and while the pull request, read afresh, still stands on
    `sha` -- the commit this tail published, or, where it rewrote
    nothing and named none, the head the approval was given.

    And only while that evidence answers for the published head. A rewrite
    leaves it answering for the head the reviewer was handed, so it is carried
    onto the new one only on a proved equal tree and an unchanged context,
    subject, and publication (`squash_evidence`): decided ahead of the comment
    this write is laid over, since the decision is requests of its own, and
    staged into this write -- the carried transaction and the approval's claim
    on it, or, refused, the evidence invalidated -- the approval with it -- and the handoff dropped for a
    fresh reviewer. Either way the label stays this tick: a carry is published
    and settled by the next tick's reconciliation, ahead of the handoff that
    moves the label over it (`collapse._finished_handoff`), and a reading
    nobody could take is decided again there. The rewrite and
    its force-push are time a human can edit the report or the issue in, or
    push, and the recovery of a squash an earlier tick did not finish reaches
    here with no reviewer behind it at all -- so the approval is asked again
    here, on both roads, and a report, an issue, or a head moved in the
    meantime is work nobody reviewed. The rewrite itself is finished either
    way, since a branch may not be left standing mid-rewrite; what is held is
    the move, and the settled record this write leaves is what the next tick
    answers: dropping it for a fresh reviewer or for the drift check, or
    moving the label once everything reads again.

    The rewrite is over and announced, so what stays on the comment is not a
    claim any more but the commit the move behind this write is owed over --
    recorded for an approval that rewrote nothing too, over the head it was
    given. Dropped outright, a relabel that does not land, or this write
    landing with its response lost, would leave an issue on `validating` with
    nothing saying the move is owed -- and the next tick spawns a second
    reviewer over a branch this stage already approved and published.

    That write follows requests of its own -- the notice, the watermarks'
    reads -- so it goes out only while the comment still carries the report,
    pull-request, verdict, and evidence records in hand, laid over the comment
    as read then, and otherwise records only what was posted
    (`handoff._holds_its_records`). It lands as a guarded commit
    (`handoff.HANDOFF`) owning the verdict it retires, the approval and its
    claim, the park, and the collapse record and its handoff -- and, where the
    squash's evidence earns a carry or an invalidation, what that writes
    (`squash_evidence.SquashEvidence.writes`) -- and the label is moved only
    behind one that landed. A carry is held to the complete candidate that
    commit sends, another road's writes since included: one the comment has no
    room to record or settle is invalidated in its place
    (`handoff._Held.settles`).

    Everything the caller staged rides the same write: the watermarks seeded
    behind the notice, and the verdict the approval finishes -- `held`'s --
    retired. So does the end of a park this recovery may have taken over an
    earlier attempt: the branch is published and the label is about to move,
    so an `awaiting_human` carried into `documenting` would hold an issue over
    a condition that is answered.
    """
    gh, issue, state = gate.gh, gate.issue, gate.state
    state.set(_AWAITING_HUMAN, False)
    state.set(_PARK_REASON, None)
    _collapses.settle_pending_collapse(state, sha)
    published = sha or _review_subjects.ReviewSubject.commit_recorded_in(
        state.get(_review_subjects.APPROVED_SUBJECT),
    )
    # An approval that collapsed nothing owes the same move, over the head it
    # was given: without the record, a relabel that fails -- or this write
    # landing with its response lost -- leaves nothing saying the move is owed,
    # and the next tick pays a second reviewer for the approved head.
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

    The last step of both roads, and the only one with nothing durable behind
    it: the notice, the watermarks, and the settled record all landed in the
    write ahead of this call. What that write left is the commit this move is
    owed over, so a relabel that does not land is not raised past here -- the
    tick ends, and the recovery ahead of the next reviewer moves the label
    instead of a second review being run over a published branch. Raised, the
    same state would reach the tick loop as a failed issue and the retry would
    be the reviewer's.

    The record goes in a write of its own, BEHIND the label rather than ahead
    of it, because it is the label that it is about -- composed over the
    comment read again once the label has moved and committed guarded by that
    reading (`_ENDS`), so that write ends the record and nothing else, and
    lands nowhere where any record the move was taken over moves under it. It
    ends only the record this handoff finished, taken
    before any reading here could carry another road's onto the state: a
    record another road put in its place meanwhile -- during the relabel above
    all -- is that road's, and is left standing for the recovery that answers
    it. A returned verdict still waiting -- one the approval behind this
    handoff did not own, since it retired its own before this -- is a later
    review of the branch, so the label is not moved past it and the record
    ends all the same, leaving that verdict to the road that finishes it.
    Either one put down while the relabel runs is read by nothing here, and
    the move lands over it; the documenting stage does not act on either, but
    hands the issue back to this one on its next tick
    (`documenting.handoff._hands_back_what_validating_owes`). So is anything
    else the relabel's time let another road move among the records the move
    was taken over -- a later report settled, the issue repointed, evidence
    settled or retired, a review subject or the evidence claim replaced or
    removed: the record is
    not ended over it but left standing, for that hand-back and for the
    recovery behind it, which holds the move to an approval of what the
    comment carries then and proves the evidence it went over again.
    What no record shows -- the report edited in place at its location, or a
    move landing after the record is ended -- is caught on the far side
    instead: the documenting stage opens by asking whether the approval still
    covers the report the comment records and as it reads at its location,
    and the evidence it was proved over, and hands the issue back where it
    does not.

    Both callers asked GitHub several things before this -- the report at its
    location, the issue, the pull request -- and another road can settle a
    later report or evidence revision on this comment, point the issue at
    another pull request, or persist a later verdict in that time. So the
    comment is read again first and has to carry the report, pull-request,
    verdict, and evidence records in hand (`handoff._holds_its_records`):
    where it does not, the label stays and nothing it holds is written, since
    that write would put the replaced records back and move the label under
    an approval of them -- or past a verdict still waiting. The record left
    standing is the next tick's to answer, over what the comment carries then.
    """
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
    # The relabel is a request of its own, long enough for another road to
    # write this comment, so the record is ended over the comment read afresh
    # rather than the state in hand: that write would put back whatever the
    # other road wrote. One that will not read keeps the record, which the
    # next reading answers, and so does one carrying another record than the
    # one this handoff finished -- or the one it finished beside a report,
    # pull-request, verdict, or evidence record the move was not taken over,
    # or beside review subjects or an evidence claim other than the ones the
    # comment carried just ahead of the move: the evidence the move went over
    # answers for those and on that claim, and the record kept is what hands
    # the issue back to have it proved -- or, unclaimed, invalidated.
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
    gate, reviewer_run: _ReviewerRun, branch: str,
) -> None:
    """Finalize an approved review: verify gate, the approved subject, approval
    comment, optional squash, in_review handoff watermarks, then relabel to
    `documenting`.

    The verify gate is the first gate after the reviewer so an obviously-broken
    branch never reaches `in_review` (GitHub CI still runs against the PR for
    the human merging it). Default-empty `VERIFY_COMMANDS` short-circuits to
    "not_run", which advances without being evidence that anything passed. A
    failed / timed-out command, a worktree not proven clean before or after a
    command, or a moved HEAD or tree parks awaiting_human in `validating`
    with a stable `park_reason` -- only over the subject still standing behind
    the gate (`_stands_behind_the_gate`), and held to it once more behind the
    park's own notice (`review_parks`); otherwise the run is recorded and
    nothing is parked. A failed squash / force-push also parks and STAYS in
    `validating` (no relabel), and its notice says which of four places it
    left the branch: the approved commits at HEAD, a collapse it could not
    finish standing over them in the reflog, a branch grown past the head that
    collapse records with them in its own history, or a reading that placed
    them nowhere (`_park_squash_failure`). On success the (possibly squashed)
    head routes through `documenting` for a final docs pass before in_review
    picks up; the watermarks, approval, and squash comment seeded here are
    preserved across the documenting hop.

    The approval's verdict, where one waits (`handoff._Held.of_the_approval`),
    is retired by whichever write this makes -- the park that lands, the drop,
    or the squash road's -- save where the subject could not be read. Each is
    a guarded commit decided on the records the tail holds
    (`handoff.HELD_ON`), so a verdict another road put in its place, or an
    approval another road recorded, refuses it rather than being written over.

    The squash and everything behind it are the tail beside this one, because
    a collapse an earlier tick did not finish owes the same steps with no
    reviewer having run: what the branch is owed does not depend on which
    reading sent the tick -- which is why the gate and the branch arrive here
    already built, from whichever road did the deciding.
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
        # Held to the subject once more behind its notice, and written by the
        # park itself where it lands and where it does not.
        _review_parks.parks_over_the_subject(
            gate.gh, gate.issue, state, reviewer_run.measured_over(held.comment),
            (*_verify_failures._verify_failure_park(verify), None, held.verdict),
        )
        return
    # An approval the subject moved out from under is dropped, and one whose
    # subject would not read is held; either way what the run left is the
    # write owed.
    held.lands(gate.gh, gate.issue, state, _handoff.RETIRES)


def _squashes_the_approval(gate, reviewer_run: _ReviewerRun, branch: str, held: _handoff._Held) -> None:
    """Record, announce, and squash an approval whose verify gate passed over the subject still standing.

    The approval comment is a request of its own, long enough for a push, an
    edit of the issue or the report, a later report or evidence revision, the
    evidence's artifact deleted or edited on the pull request, or a verdict
    another road put in place of the one this approval finishes. No rewrite
    goes out over any of them, since a squash and a handoff under an approval
    of the older subject hand on work nobody reviewed: the subject is resolved
    again behind the comment, the checkout the branch is taken from is proved
    to stand on the head that subject names with nothing left uncommitted
    (`handoff._Held.checkout_stands`) -- the gate proved it only while its
    commands ran, and a checkout ahead of the pull request is one the
    documenting stage publishes as its own work where no squash rewrites it --
    the evidence the held verdict was proved over is proved again
    (`handoff._Held.evidence_stands`), and the pinned comment is read last and
    held to the records in hand (`handoff._holds_its_records`) -- where they
    moved, only the comment's own ledger entry and the end of the verdict are
    written. Where the subject or the checkout moved, or the evidence no
    longer proves, the verdict is dropped and the run's records written
    without the approval; where any would not read, they are written keeping
    the verdict. Otherwise the approval is staged beside the evidence it was
    proved over, written by
    whichever write the squash road makes, so an approval nothing recorded is
    never one a later tick acts on; the state is laid over the comment as that
    reading found it, measured from the reading behind the gate, so a round
    spent or a run charged behind the approval comment is kept rather than
    written back over by the squash's own writes, which are held to the same
    records in turn (`handoff._Held.follows`).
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


def _stands_behind_the_gate(gate, reviewer_run: _ReviewerRun, held: _handoff._Held) -> bool | None:
    """Whether an approval's subject still stands once its verify gate has run; None where nothing may be written.

    The verification can outlast a report or evidence settling on the same
    head, an edit of the report, a push, an edit of the issue, a repoint, or
    a verdict put in place of the one `held` holds, and nothing past this asks
    again before the approval comment -- or before the park a failed gate
    takes, since a failure over a head nobody reviewed is no failure of the
    approval, and a fresh reviewer answers the head as it stands without
    anybody's reply. So the subject is resolved again first, whatever the gate
    said, and the comment read behind it, the last of these requests, watching
    the verdict beside the report's records and the pointer
    (`review_comment._records_stand`); whatever another road wrote during
    either is carried onto the state before anything writes, and that reading
    is what `held` measures every later one from. Verification evidence
    recorded or settled meanwhile moves the subject as surely as a later
    report: the approval would rest on evidence no longer current. So does
    the evidence's artifact deleted or edited on the pull request, which no
    record shows: behind a subject that stands, the evidence the held verdict
    was proved over is proved again, ahead of that reading
    (`handoff._Held.evidence_stands`). So does a report recorded as owed, a
    debt the subject stands only without. A comment that will not read is None,
    and so is one another road parked, or put a collapse record on, meanwhile:
    a park is a human's to answer and a collapse the recovery's, so nothing
    the arc would write -- the park cleared, the collapse ended -- goes out
    over either, and the verdict waits.
    A subject or evidence nobody could read is no proof either way: nothing is
    acted on or parked, and the verdict is left for the caller's write to keep
    for the next tick rather than retired for a second reviewer. A subject
    proved to have moved, or evidence proved no longer to stand, retires it
    here; one that stands is retired by whatever the caller does with it.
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
        reread.read, reviewer_run.resolved_over, (*_review_comment._EVIDENCE_RECORDS, *_handoff._APPROVED_OVER),
    ))
    if moved or proved is False:
        # Only the verdict this approval holds: one another road put in its
        # place, carried onto the state by that reading, is that road's.
        _verdicts.drops_the_verdict(gate.state, only=held.verdict)
    return not moved and bool(proved)
