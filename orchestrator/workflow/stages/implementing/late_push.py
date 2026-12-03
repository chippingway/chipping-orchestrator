# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The push a gated publication makes, and everything it spends.

The effect half. Every push onto a pull request the remote already carries
goes through the one call here -- the dev-fix publication and the bounce
behind it, both validating recoveries, the conflict resolution, the
recovered-commit and clean-rebase conflict publications, the base-sync auto
rebase and its own crash recovery, and the final documentation pass -- because
the three steps are one decision and splitting them across nine seams is how
one of them ends up measuring and not pinning, or pushing and not clearing the
debt.

What the answer hands back is spent rather than merely obeyed: the push is
NAMED against the commit that was measured, so a checkout something moved
between the reading and the push publishes the measured commit rather than
whatever it became, and it is PINNED to the head the entry froze, so a pull
request somebody pushed to in that same window rejects the push instead of
being overwritten. Past the push the receipt and the debt are settled in one
durable write, and the checkout is proved again -- what went out is right, and
what can be wrong by then is the tree every stage behind this gate reads.
Whose checkout it is gets asked on entry, last before the push, first of the
handoff's questions, and once more behind the settlement's write, since a
tree switched onto the flat branch at the measured commit passes every
reading of that commit and tree; a lease the gate froze none for is read
here, ahead of that last proof, rather than by the transport inside the push.

That one write is also where a rewrite's exemption finally moves. The permit
`late_transfer` granted licensed this push and rotated nothing, because the
commit it is about was on no remote when it was granted; here it is, so the
verdict, the identity beside it, and the phase that spends the permission go
down with the receipt that says the remote has it -- `late_rotation` owns
which of those the comment owes, this owner owns the write they ride, and
`late_transfer_telemetry` is asked past that write for the one record a move
that really landed leaves.

`late_transport.send` handles the send for every gated publication. The base
refresh and its recovery supply the git owner's transport for their exact
rebase candidate (`git/base_sync/rewrite_transport.py`). Measurement and
settlement on either side of the send belong here.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, replace as _replace

from orchestrator.git import branch_transport as _branch_transport
from orchestrator.git.worktrees import creation as _worktree_creation
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow.stages.implementing import (
    checkout_guards as _checkout,
    late_approval_state as _late_approval_state,
    late_fix_report,
    late_publication as _publication_gate,
    late_publication_state as _late_publication_state,
    late_rotation as _rotation,
    late_transfer_telemetry as _transfer_telemetry,
    late_transport,
)
from orchestrator.workflow.stages.implementing.late_fix_report_records import source_commit
from orchestrator.workflow.stages.implementing.late_gate_models import _UNENTERED, _Entered, _Gate
from orchestrator.workflow.stages.implementing.state import _APPROVED_LEASE, _APPROVED_SHA

log = logging.getLogger("orchestrator.workflow")


@dataclass(frozen=True)
class _PushedCandidate:
    """What one gated publication did with the candidate it was handed.

    `landed` releases the handoff after the push and its settlement. `held`
    stops the handoff. The gate may have parked, routed to adjudication, or
    simply found the publication or its proof had changed. A post-push hold
    preserves the receipt for the commit that reached the remote.

    Two holds return a decision to the caller. `refused` lets a rewrite
    caller handle a declined permit. `needs_report` lets a fix's caller park
    for the report its developer still owes. A stale or unreadable pin earns
    a silent hold because it cannot justify a notice. `undecided` is the
    silent hold a verified report's re-read takes before anything is
    measured -- the read did not return, or the pin moved under it -- with
    nothing decided or written, so a caller that staged a reply as read for
    the decision leaves it unwritten for the poll that decides.
    With all flags clear, the caller handles the failed publication.
    """

    held: bool = False
    landed: bool = False
    refused: bool = False
    needs_report: bool = False
    undecided: bool = False


def _publishes(
    gate: _Gate,
    branch: str,
    entered: _Entered = _UNENTERED,
    *,
    transport: late_transport.Transport | None = None,
    check_fix_report: bool = False,
) -> _PushedCandidate:
    """Measure this candidate, push what it earned, and spend what it paid.

    The whole of one gated publication behind a single call, because the three
    steps are one decision and splitting them across nine seams is how one of
    them ends up measuring and not pinning, or pushing and not clearing the
    debt. Every push onto a pull request the remote already carries goes
    through here: the dev-fix publication and the bounce behind it, both
    validating recoveries, the conflict resolution, the recovered-commit and
    clean-rebase conflict publications, the base-sync auto rebase and its own
    crash recovery, and the final documentation pass.

    Callers publishing or recovering a developer fix -- the live fix, the
    no-feedback bounce's stranded fix, and the retry of a fixing replay -- set
    `check_fix_report`, which holds the fix before anything is measured where
    its report is still owed (`late_fix_report.needs_report`) and holds the
    checkout to the commit the outstanding report proves. A base rebase asks
    the same decision before it changes the checkout
    (`engine/rewrite_fix_hold.py`). On every route a report VERIFIED on this
    pull request is decided before the gate measures
    (`late_transport.report_refusal`): one that cannot settle is a hold the
    size gate never routes and charges a round for, and one the re-read
    accepted while the pin moved is an `undecided` hold, with the tick's
    state withheld from the gate's writes.

    `entered` is what the caller already established and this owner may not
    re-read: a stage a same-tick relabel wrote, and the head the caller pinned
    its own decision to. The BRANCH is added to it here, because this is where
    the two facts meet -- the entry the gate freezes has to be about the pull
    request this push will actually land on, and nothing else in the call has
    both the branch and the reading in hand. All of it is frozen onto the
    record, so the push this tick makes and the one a settled adjudication
    makes later are pinned to the same fact.

    `entered.reconciling` says no developer ran on this tick, which is what
    tells a checkout that moved from a resumed developer's fresh commit -- the
    rebase and recovery seams are all of that kind.

    `transport` replaces the push and nothing else. It is handed the answer
    the gate gave, reads what its push is decided on, and makes the push that
    answer licenses or refuses it; the ending barrier is asked between its
    reading and its push, and the proof and the settlement after the push,
    exactly as they are around the branch push every other caller makes.

    The caller's terms are applied to the subject once, here, so every step
    below is about the same one. The answer half replaces them again on its
    own copy for the entry it freezes; what that copy cannot carry back is
    what the steps PAST it need -- the fields a landed push closes, which ride
    the receipt's own write.

    Past the push there is one durable write and the proof is taken ahead of
    it, so what it says goes down WITH the receipt rather than behind it.
    Settled the other way round -- receipt first, proof after -- a process
    dying in between comes back to a published branch, a paid debt, and
    nothing on the record owing the checkout a proof: the stage below reads a
    dirty worktree as no stranded work and hands a reviewer a checkout nobody
    read. The window that remains is the one before that write, and it is
    recoverable rather than silent: every push that MOVES its publication
    records the debt for it beforehand, so a crash there leaves an approval
    the reconciliation ahead of the next handler pays as a leased no-op and
    then re-proves here.

    Work that ENDED -- an issue a poll saw closed, a pull request somebody
    merged or closed -- is refused immediately before the push and nowhere
    else in this owner, because that is the only point at which the answer is
    still true: every guard above spends a reading, a diff or a request after
    it, and an ending landing in one of those windows would be answered one
    push too late. What work nobody wants may never earn is exactly this
    effect, so the refusal is HELD -- nothing pushed, nothing relabelled,
    nothing announced -- and the record is left exactly as it stands for the
    cleanup it is owed. `late_publication` beside this owns the question,
    since a publication that has ended is the far end of the one it froze.

    The checkout is proven the issue's own before anything else is asked of
    it (`creation._proven_checkout`): a tree at the issue's path on any branch
    but the issue's current one -- the flat layout's, another repository's, a
    detached HEAD no unfinished rebase of that branch accounts for -- raises
    `naming.BranchRefused` with nothing measured, held, pushed, or written,
    however its commits compare with the remote. The same proof is taken
    again last before the push, behind the ending barrier, because the
    gate's and the transport's readings run between the first and the push,
    and a tree switched onto the flat branch at the measured commit passes
    every reading of the commit and the tree. Past the push it is the first
    of the handoff's questions (`_unproven_checkout`), and it is asked once
    more behind the settlement's write (`_publication_paid`), which a tree can
    be switched during as well.
    """
    _worktree_creation._proven_checkout(gate.spec, gate.issue.number, gate.worktree, rebasing=True)
    if check_fix_report and (gate.state.withheld or late_fix_report.needs_report(gate.state)):
        # Asking the developer for a report requires a current pin that still shows the debt.
        return _PushedCandidate(held=True, needs_report=late_fix_report.still_current(gate))
    gate = _replace(
        gate,
        candidate=entered.candidate,
        review_fix=check_fix_report,
        report_source=source_commit(gate.state) if check_fix_report else gate.report_source,
        spends=entered.spends,
        rewrite=entered.rewrite,
        permit_only=entered.permit_only,
    )
    refused = late_transport.report_refusal(gate, branch, gate.candidate)
    if refused is not None:
        return _PushedCandidate(
            held=True,
            needs_report=refused is late_transport.PushOutcome.MISSING_REPORT,
            undecided=refused is late_transport.PushOutcome.HELD,
        )
    published = _publication_gate._holds_published_work(gate, _replace(entered, branch=branch))
    if published.held:
        return _PushedCandidate(held=True, refused=published.refused)
    published = _repinned(published)
    outcome = late_transport.send(gate, branch, published, transport, _pushed)
    if outcome is not late_transport.PushOutcome.LANDED:
        return _PushedCandidate(
            held=outcome is not late_transport.PushOutcome.FAILED,
            needs_report=outcome is late_transport.PushOutcome.MISSING_REPORT,
        )
    held = _publication_paid(gate, published, _unproven_checkout(gate, published.revision))
    return _PushedCandidate(held=held, landed=not held)


def _repinned(
    published: _publication_gate._PublishedCandidate,
) -> _publication_gate._PublishedCandidate:
    """Lease a publication the remote already carries against itself.

    Whether the pull request is standing on this exact commit is asked of the
    REMOTE rather than of the record, because the record is a local note about
    a push and the question is whether the push is still what the pull request
    has. Between a push that landed and the caller's own pinned write there is
    a whole tick's worth of work -- watermarks, a round, a relabel -- and a
    process that dies in it comes back to the same checkout and the same
    commit. Read off the local receipt alone, a publication somebody moved in
    the meantime would answer "landed" for a pull request that no longer
    carries the work, and the caller would go on to hand a reviewer a head
    that is not there. So the head this tick froze IS the answer, whatever any
    record does or does not say about it.

    What it changes is the LEASE and nothing else. A push whose commit the
    pull request already has nothing left to SEND -- git answers "everything
    up-to-date" -- so what it is for is the one thing no local record can
    supply: proof, taken atomically at the remote, that the publication this
    tick froze is still the publication the pull request has. Leased against
    the commit itself, a branch somebody pushed to between the freeze and here
    rejects the request instead of answering it, and the caller stops rather
    than settling a debt and handing a reviewer a head that is not there.

    Skipping the push entirely is what a bare record could do, and it fails
    open on both sides of the same window: the receipt is settled against a
    remote nothing re-read, and the steps behind the push -- the receipt's own
    write and the proof that the checkout is still standing on what went out
    -- never run at all. So the no-op goes through the ordinary tail instead
    of around it, pinned to the head the pull request is on NOW rather than to
    the head an approval was measured against, which the landed push has
    already moved off.

    Named exactly, so work committed on top of the published commit is the
    fresh candidate it is and gets the reading it is owed -- and every other
    candidate is handed back exactly as the gate answered it, including one
    the switch kept out of the gate, where nothing was frozen, nothing is
    known about the remote, and the push resolves it for itself.
    """
    if not published.revision or published.standing != published.revision:
        return published
    return _replace(published, lease=published.standing)


def _unproven_checkout(gate: _Gate, published: str) -> bool:
    """Refuse the handoff where the checkout stopped being what was pushed.

    The window the pre-push proof cannot cover, and the same one the initial
    publication asks about on the far side of its own push -- so it is asked
    with the checkout owner's two questions rather than a second pair worded
    here, behind the one every road asks: whether the tree is still the
    issue's own (`checkout_guards._still_its_own`). One switched onto the flat
    branch at the pushed commit, clean, passes both of the others, and it is
    held without a park, as every checkout found no longer the issue's own is,
    with the claim below recorded for the tick that finds it restored. The
    push is a request and the worktree is writable while it runs: a descendant
    an agent or a cleanup left, or an unstaged edit beside it, is enough. What
    went out is exactly the commit that was named, so the branch and its pull
    request are right; what is wrong is the CHECKOUT, and the checkout is what
    every stage behind this gate works from -- the reviewer reads a head ahead
    of the pushed branch as unpushed work, the squash rewrites what is on it,
    the docs pass commits on top.

    So the publication stands and the HANDOFF stops: the caller is told the
    tick is finished, and it relabels nothing, announces nothing, and spends
    no round.

    It writes nothing, and that is what makes it crash-safe. The answer rides
    the settlement's own write behind it, so a refusal and the receipt it
    refuses over land together or not at all -- there is no window in which
    the branch is published, the debt is paid, and nothing on the record owes
    the checkout a proof. Written by the refusal alone, one step behind that
    settlement, that window exists and is silent: a process dying in it comes
    back to an issue whose stage reads a dirty worktree as no stranded work
    and hands a reviewer a checkout nobody read.

    The two readings of the commit are asked only where the push had a commit
    to be about. A checkout that could not name its own head sent whatever the
    branch was when git ran, so there is nothing those proofs could compare it
    to -- and compared against nothing they read every checkout as moved,
    parking an issue whose head is exactly where it was left and holding the
    handoff its push just earned. Whose checkout it is needs no commit, so it
    is asked either way: a push nobody could name that a switched tree went
    out under holds its handoff all the same, with no claim recorded, since a
    claim is about one object id. Where the two readings of the commit run,
    it is asked again behind them, since a tree switched at the same commit
    while they read passes both -- and that answer is what makes the write
    behind this record the claim even where nothing else was left to settle.
    A tree switched while they read onto a branch carrying a commit or edits
    of its own passes neither: the reading that sees it parks it as a moved
    or dirty checkout, comment and all, before ownership can be asked again.
    That is the one refusal past the push that parks, and the handoff it
    refuses is held as every other is, the claim recorded beside the receipt.
    """
    if not _checkout._still_its_own(gate.spec, gate.issue.number, gate.worktree):
        return True
    if not published:
        return False
    moved = _checkout._moved_after_the_push(
        gate.gh, gate.issue, gate.state, published, gate.worktree,
    )
    if moved or _checkout._dirtied_after_the_push(
        gate.gh, gate.issue, gate.state, published, gate.worktree,
    ):
        return True
    return not _checkout._still_its_own(gate.spec, gate.issue.number, gate.worktree)


def _pushed(
    gate: _Gate,
    branch: str,
    published: _publication_gate._PublishedCandidate,
) -> bool:
    """Push exactly the commit the gate let through, onto the head it froze.

    The one place the two frozen commits are spent, so no seam past the gate
    has to remember to spend them. What it closes is the pair of races either
    half alone leaves open: a checkout that moved after the reading publishes
    the measured commit rather than whatever it became, and a pull request
    somebody pushed to in the same window rejects the push instead of being
    silently overwritten by work measured against the head it used to be on.

    A caller with a head of its OWN is pinned to that one -- the conflict and
    base-sync publications each read the remote for themselves -- because the
    entry froze what they established rather than what this owner would have
    re-read. Where the gate froze nothing at all the push reads the remote
    for itself, which is the behavior an install with the switch off keeps --
    read HERE rather than inside the transport, and the checkout proven the
    issue's own behind that reading: left to the transport, the read would
    run after every proof this owner takes, and a tree switched onto the flat
    branch while it ran would be published from. A remote that would not say
    is the failed push it always was.
    """
    lease = published.lease
    if not lease:
        lease = _branch_transport._remote_branch_read(gate.spec, gate.worktree, branch).sha
        if lease is None:
            return False
        _worktree_creation._proven_checkout(gate.spec, gate.issue.number, gate.worktree, rebasing=True)
    return _branch_transport._push_branch(
        gate.spec, gate.worktree, branch,
        revision=published.revision or None,
        force_with_lease=lease,
    )


def _publication_paid(
    gate: _Gate,
    published: _publication_gate._PublishedCandidate,
    unproven: bool,
) -> bool:
    """Settle what a push that landed paid, and what it still owes; whether the handoff is held.

    The approval a small candidate earns says one commit is still owed a
    publication, and it is written before the push precisely so a tick that
    died in between leaves something on the issue naming the work. Past a push
    that landed there is no debt, and a record left standing would freeze this
    branch out of the ordinary base refresh for as long as the issue lives --
    while every later tick asks for a checkout back for work nothing is going
    to publish. Spent here rather than after the relabel, for the reason the
    initial publication spends it there: past the relabel the issue may belong
    to another stage entirely.

    Written HERE rather than left for the caller's own write, because the
    effect it answers for has already happened: the branch is on the remote,
    and every caller has work still to do between this and its pinned write.
A process that died in that window would leave a paid debt standing,
    which the reconciliation ahead of the next handler answers as the leased
    no-op it is -- the pull request already carries the commit, so there is
    nothing to send and what the republication buys is the receipt and the
    proof this write carries. That is the whole of what makes the one window
    left here recoverable rather than silent: every push that MOVES its
    publication records the debt for it beforehand.

    The receipt rides the same write, and it is the other half of the same
    guarantee: dropping the debt says nothing is owed, and only the receipt
    says WHY. Past this write the caller still has a tick's worth of work to
    do, and a process that dies in it comes back to a commit no record calls
    published -- so the gate would measure it again, against a base that has
    moved and a ceiling that may have been retuned, and could route a change
    the pull request already carries to adjudication. It names one commit and
    only it, so work committed on top gets the reading it is owed.

    What the caller owed rides the same write, and for EVERY caller rather
    than only the reconciliation. Past this write the approval is gone and so
    is the generation it was granted under, so nothing is left on the comment
    for a later tick to restore a round, a consumed fix batch, a docs receipt,
    or a resolved conflict outcome from -- while the caller still has a
    relabel and a write of its own to make. A process dying in that window
    would come back to a published commit, a label already moved on, and
    bookkeeping frozen at what the tick BEFORE the push had. Applied here it
    is one durable write: the publication, the debt it paid, and everything
    the route owed for it land together or not at all.

    The caller applies the same frozen pairs again once this call returns, and
    that is a no-op rather than a second increment: what it hands in is the
    value it computed BEFORE the push, so re-applying writes the same value
    twice. It is not redundant either -- a push whose commit nothing could
    name never reaches this write, and the caller is what closes the round
    there.

    Silent where the pinned comment already says all of it, which is what a
    retry over a publication the remote is already standing on reads: the
    receipt names this commit and no debt is left, so the tick that landed it
    closed what its route owed in this very write and a second application
    would count the same round twice. Silent too where nothing could name the
    commit at all: a receipt is a claim about one object id, and an empty one
    records that a push nobody can identify reached the remote.

    `unproven` is what the proof ahead of this call answered, and it is the
    one thing that breaks that silence: a checkout that stopped being what
    went out owes a CLAIM -- the whole approval, both halves the landed commit,
    since that is the head the pull request stands on now -- and it goes down
    here rather than one write later so the publication and the debt it owes
    the checkout land together. Recorded whole, the reconciliation ahead of
    the next handler reads it as the debt it is: restore the checkout and that
    tick republishes as a leased no-op onto the head this push left the branch
    on, re-proves it, and settles, with nothing re-run and nothing re-measured.
    A commit with no head to pin it against would be half a claim, which that
    owner refuses as damage and parks under a reason only a human clears.

    The exemption a REWRITE earned rides the same write, and it is the one
    thing here that is not about this issue's debt at all. `late_transfer`
    granted a permission for this push and moved nothing, because the commit
    it names was on no remote then; it is on one now, so the verdict, the
    identity beside it, and the phase that spends the permission go down with
    the receipt that says so. Settled one write later, a process dying in
    between would leave the pull request carrying a commit no exemption covers
    -- and the next push would measure a change a human already ruled on past
    the same ceiling and route an approved branch back into adjudication.

    That rotation is asked whether or not anything else here is owed, because
    it is a different question with a different answer: a comment whose
    receipt already names this commit still owes the move if the write that
    should have carried it was lost, and a settlement that skipped it there
    would never come back for it.

    The write is a request, and the proof ahead of it answered for the tree as
    it stood before it. So where that proof passed, the checkout is asked once
    more behind the write (`checkout_guards._still_its_own`): a tree switched
    onto the flat branch while it ran holds the handoff, and the claim the
    refusal ahead of the write would have carried goes down in a write of its
    own, on the grounds read before the settlement dropped them, with the
    receipt standing beside it.
    """
    if not published.revision:
        return unproven
    landed = published.revision
    rotation = _rotation._rotates_the_exemption(gate, published)
    settling = _owes_a_settlement(gate.state, landed)
    if not (settling or unproven or rotation.staged):
        return False
    # Read before the drop below takes them: the accepted road keeps the head
    # this push replaced on the approval's own lease, and the claim an
    # unproven landing puts back rests on whatever granted the debt this one
    # is paying. Read after the drop, that claim would say `unmeasured` for a
    # debt an operator's gesture was behind, which is provenance no reader
    # past this write could recover.
    standing = _late_approval_state._standing_basis(gate.state)
    if settling:
        superseded = _late_approval_state.spend_approval(gate)
        _late_publication_state._record_publication(
            gate.state, landed, superseded, published.pull_request,
        )
    if unproven:
        _late_approval_state._approve(gate.state, landed, landed, standing)
    gate.gh.write_pinned_state(gate.issue, gate.state)
    _transfer_telemetry._reports_the_transfer(gate, rotation)
    if unproven or _checkout._still_its_own(gate.spec, gate.issue.number, gate.worktree):
        return unproven
    _late_approval_state._approve(gate.state, landed, landed, standing)
    gate.gh.write_pinned_state(gate.issue, gate.state)
    return True


def _owes_a_settlement(state: PinnedState, published: str) -> bool:
    """Whether the pinned comment still disagrees with the push that landed.

    Two ways it can. The receipt may name a different commit. And a debt may
    still say this one is owed a push -- which is what every push that MOVES
    its publication leaves behind before it runs, measured or not, so the
    route bookkeeping riding this write is reached whenever there was a window
    to lose it in.

    The approval halves are read RAW rather than through the fail-closed
    readers beside them: a hand-edited value is not an approval, but it is
    still something on the comment that the write below clears.

    Neither is true of a push that found the pull request already standing on
    the commit. It had nothing to send, no debt was recorded for it, and the
    tick that really published it closed the same things in this very write --
    so a second application here would count the same round twice.
    """
    if _late_publication_state._published_commit(state) != published:
        return True
    return any(
        state.get(key) is not None
        for key in (_APPROVED_SHA, _APPROVED_LEASE)
    )
