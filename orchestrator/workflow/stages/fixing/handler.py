# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""One fixing tick, in the order its questions have to be asked.

The preflight runs before anything else, and everything inside it outranks the
fix-loop rather than merely preceding it. A merged or closed PR is the answer
to every remaining question, so the terminal arcs are drained BEFORE the
rescan -- otherwise a closed issue whose PR merged sits closed and labeled
`fixing` forever. A closed issue with no resolvable PR is left alone instead of
parked, because parking a closed issue helps nobody. A `fixing` label with no
pinned `pr_number` can only have come from a manual relabel (in_review holds
the PR before it routes here), so it parks once and waits for a human to put
the label back.

A failed PR fetch ends the tick the same way, deliberately quietly: PyGithub
failures here are transient, and because no watermark has moved yet the next
tick re-fetches and picks up exactly where this one stopped.

A report this issue recorded and never bound is answered ahead of all of it,
because the scan is what the damage runs through: the input that run consumed
rides the same record, and until something applies it the scan reads the same
feedback as unread and pays a second developer to answer it. A reviewer's
change request handed over here whose developer's run wrote nothing is
answered right behind it (`validating/review_resume.py`), since its feedback is
the orchestrator's own comment the scan filters out: left to the bounce, a
second reviewer would be spent on a round already reviewed.

Then the rescan, the parked dispatch, and the resume. The nothing-to-act-on
exit between them is the one that is easy to miss, and it answers to two
readings. Nothing unread means a prior tick already consumed the batch (or an
operator advanced the watermarks by hand). And a report the issue still OWES
may have answered every item the rescan did find: the readers a settlement
would move are held back until that publication lands, so the batch that report
was written for reads as unread for as long as the push or the post keeps
failing -- and resumed on, it pays a second developer to write a second report
over the identical prompt, on every poll. The record's own frozen pairs are
what says so; a comment above them, or an accepted `/orchestrator continue`,
runs as usual. Either way the issue would otherwise sit in `fixing` with no
work. It clears the route bookkeeping and bounces to `validating` for a fresh
reviewer read of the current head -- after publishing whatever an earlier run
committed and never pushed, because on the validating route this exit is the
only tick left that can. That route's feedback is a reviewer comment the
orchestrator authored itself, which the rescan filters out, so a run whose
outcome was discarded (a `paused` label applied mid-run) is never re-run:
without the publish here the reviewer would read a head that is missing the fix
it asked for. While a report is still owed that same road holds the relabel
instead, and announces the wait nothing left can end.

The relabel is held on one more reading, and it is the one the publish above
depends on: a branch nothing could place against its pull request. "Nothing to
publish" and "nothing could be read" are the same silence from the probe and
opposite facts about the branch, so the bounce acts only on the first. The
refusals wait instead, under one notice naming which reading refused -- this
exit is the last road of the tick, so an issue held in silence would find the
same answer on every poll with nobody told.

That park waits on a READING rather than on a person, which is what makes it
different from every other park this stage files: the parked dispatch sends a
quiet poll straight back here with the flags untouched, so the reading is
taken again, whatever it places is published, and the hand-back retires the
park in the write that relabels. A refusal that comes back the same holds
again in silence -- the standing park already says what a second notice would.
"""
from __future__ import annotations

import logging

from github.Issue import Issue

from orchestrator import config
from orchestrator.config import models as _config_models
from orchestrator.git.worktrees import creation as _worktree_creation, naming as _naming
from orchestrator.github.client import GitHubClient
from orchestrator.workflow.engine import (
    guards as _guards,
    record_admission as _record_admission,
    report_delivery as _report_delivery,
    terminals as _terminals,
)
from orchestrator.workflow.stages.fixing import (
    bookmarks as _bookmarks,
    feedback as _feedback,
    models as _models,
    parked as _parked,
    report_recovery as _report_recovery,
    reporting as _reporting,
    resume as _resume,
    state as _state,
)
from orchestrator.workflow.stages.implementing import (
    late_gate_models as _late_gate_models,
    late_publication_state as _late_publication_state,
    late_push as _late_push,
    late_reconcile as _late_reconcile,
    late_records as _late_records,
)
from orchestrator.workflow.stages.validating import review_resume as _review_resume, stranded as _stranded
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

_PR_NUMBER = "pr_number"

_UNPROVED_BRANCH_PARK = (
    "{mentions} this issue has nothing left to act on and cannot be handed "
    "back for review, because {detail}. A commit this checkout is carrying "
    "and the pull request is not would be published on this step, and that "
    "cannot be established as things stand -- so nothing was pushed, nothing "
    "was consumed, and the branch and the pull request are exactly as they "
    "were. Clear the checkout, or reconcile it with the pull request's "
    "branch, and the next tick publishes whatever is outstanding and returns "
    "the issue to review; reply and the orchestrator resumes the session on "
    "your words instead."
)

_UNREPORTED_STRANDED_PARK = (
    "{mentions} commit `{commit}` is still in the worktree and was not pushed: "
    "no developer report this workflow could use describes it for PR #{pr}. "
    "Reply to have the developer write a fresh report or verify the correct report on that PR."
)


def _park_fixing_without_pr(gh: GitHubClient, issue: Issue, state) -> None:
    """Park a `fixing` issue that carries no pinned `pr_number`.

    `fixing` is only ever entered with a recorded PR (in_review holds the PR
    before routing), so reaching here means a manual relabel from outside that
    route. Park once and surface to a human -- the dev-resume path needs the
    PR to push a fix. A no-op when the issue is already awaiting human input.
    """
    if state.get(_state._AWAITING_HUMAN):
        return
    _guards._park_awaiting_human(
        gh, issue, state,
        # The two names the human has to type into GitHub are the labels
        # verbatim; the prose before them names the stage.
        f"{config.HITL_MENTIONS} `{WorkflowLabel.FIXING}` without a pinned "
        "`pr_number`; manual relabeling suspected. Set the workflow "
        f"label back to `{WorkflowLabel.IN_REVIEW}` (or "
        f"`{WorkflowLabel.VALIDATING}`) after attaching a PR.",
        reason="missing_pr_number",
    )
    gh.write_pinned_state(issue, state)


def _fixing_preflight(gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state):
    """Fetch the PR and run the pre-rescan guards shared with
    `_handle_in_review`: PR-state terminals, a closed issue with no
    resolvable PR, and a `fixing` label with no pinned `pr_number`.

    Returns the fetched PR to continue the fix loop on, or ``None`` when
    the tick is fully handled -- a terminal finalized, a closed issue was
    left alone, a missing-PR park was posted, or the PR fetch failed -- and
    the caller must return immediately.
    """
    pr_number = state.get(_PR_NUMBER)
    # Bind `pr` up front so the post-terminal guard below can branch on
    # it even when `pr_number` is None (in which case the fetch is
    # skipped entirely).
    pr = None

    # PR-state terminals (mirrors `_handle_in_review`). Run BEFORE any
    # rescan / debounce so a closed-fixing issue with a merged PR
    # finalizes to `done` on this tick instead of sitting closed +
    # `fixing` forever, and an external merge on an open issue also
    # short-circuits the resume cycle.
    #
    # PyGithub failures here are typically transient (network blip, rate
    # limit, 5xx). Catch and bail with `pr=None` so the caller also
    # short-circuits -- the next tick re-fetches and picks up wherever we
    # left off; the watermarks are unchanged so no feedback is lost.
    if pr_number is not None:
        try:
            pr = gh.get_pr(int(pr_number))
        except Exception:
            log.exception(
                "issue=#%s could not fetch PR #%s in fixing terminal "
                "branch; falling through", issue.number, pr_number,
            )
            pr = None
        if _terminals._drain_review_pr_terminals(
            gh, spec, issue, state, pr, stage="fixing",
        ):
            return None

    # Closed issue with no PR (or a PR lookup failure): nothing to
    # finalize via the PR-state arcs above. Leave alone rather than
    # parking a closed issue.
    if getattr(issue, "state", "open") == "closed":
        log.info(
            "repo=%s issue=#%s closed fixing issue with no resolvable PR; "
            "leaving alone (relabel manually to finalize)",
            spec.slug, issue.number,
        )
        return None

    if pr_number is None:
        _park_fixing_without_pr(gh, issue, state)
        return None

    # `pr_number` was set but `gh.get_pr` raised above. The exception is
    # already logged; bail this tick so the caller's rescan does not
    # dereference `None`. PyGithub failures here are typically transient
    # (network blip, rate limit, 5xx), so the next tick re-fetches and
    # picks up wherever we left off; the watermarks are unchanged so no
    # feedback is lost.
    if pr is None:
        return None

    return pr


def _publish_stranded_fix(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state, spends,
) -> _models._StrandedPublication:
    """Push a fix an earlier run committed to the worktree but never published.

    The live-pause guard promises that work committed while `paused` was on
    reaches the PR once the label comes off, and on the validating route the
    bounce below is the only tick left to keep it: the reviewer feedback that
    started the round is orchestrator-authored, so the rescan filters it out
    and no later run rediscovers it. Probing here is what makes the bounce
    honor that promise instead of relabeling over a head the fix never reached.

    It is one of the seams a candidate reaches a published pull request
    through, so the size gate stands in front of this push exactly as it does
    in front of the shared dev-fix one -- a stranded commit is work nobody
    measured, and a bounce that pushed it would be the way past a gate every
    other route passes. A held candidate stops the bounce outright: the gate
    has moved the issue to the adjudication, and relabeling over that would
    publish the very question it just opened.

    A stranded fix is still a developer fix, so the push asks the same report
    decision the live one does (`check_fix_report`): a report still owed, or
    a commit other than the one the outstanding report proves -- an
    uncaptured delivery's `source_sha` included -- keeps the candidate local.
    Pushed, the binding behind it would refuse that report with the pull
    request already moved. Where the decision holds for a report it is
    announced, as the live fix's is (`report_undeliverable`), since this is
    the last road of the tick and nothing else would ever say so.

    `pushed` is True only when the branch actually moved, so the caller counts
    a reviewer round for a fix the reviewer can now see. `spends` is that same
    round handed to the gate up front, for the exit where the caller never
    gets to count it: a hold relabels, so bookkeeping applied afterwards is
    lost to any crash in that window and no later tick goes back for it.

    The worktree may be gone (a terminal cleanup, a fresh host) and a failed
    push leaves the commit on disk for the next round's push to carry rather
    than claiming a publish that did not happen.

    What goes out is the commit the reading COUNTED rather than whatever the
    checkout points at by the time the gate looks: no developer ran on this
    tick, so nothing in the worktree is this route's output and a head that
    moved under it is a different candidate entirely.

    Every reading short of a proof stops the bounce instead of passing for an
    empty branch. "Nothing was proved stranded" is the same answer the probe
    gives a tree nobody could read, a tree holding loose work, a fetch that
    failed, a divergence git would not count, a remote that moved, and a
    checkout something moved between the count and the read of its own HEAD --
    and each of those may be a branch carrying the very commit this exit is
    the last tick to publish. Only a branch PROVED to be standing where its
    publication is lets the relabel through.

    The branch is resolved before any of it, the absent checkout's answer
    included: a record naming no branch live work may use raises
    `naming.BranchRefused`, so a pull request recorded with no branch beside
    it is never handed back to review with its round's bookkeeping cleared.
    A checkout standing at the issue's path is held to that branch next,
    reading only (`creation._retained_checkout`, as the seam behind this
    proves it): a tree on any other branch refuses before it is fetched for,
    and before an in-sync reading of it could hand the pull request back.
    """
    branch = _naming._resolve_branch_name(state, spec, issue.number)
    wt = _worktree_creation._retained_checkout(spec, issue.number, rebasing=True)
    if wt is None:
        # Nothing to publish is the ordinary answer, and it is not the whole
        # one: a pair this issue froze and never counted has no checkout to
        # be measured in either, and bouncing on it would hand the reviewer a
        # head the pull request never received.
        return _models._StrandedPublication(
            held=_late_reconcile._holds_absent_checkout(gh, spec, issue, state),
        )
    evidence = _stranded._stranded_evidence(spec, wt, state, issue)
    stranded = evidence.stranded
    if not stranded:
        return _models._StrandedPublication(
            unproved=not evidence.settled, refusal=evidence.refusal,
        )
    published = _late_push._publishes(
        _late_records._gate(gh, spec, issue, state, wt), branch,
        _late_gate_models._Entered(
            spends=spends,
            # The remote head the stranded proof was taken against, which is
            # the branch this push replaces. Left for the gate to read
            # afterwards, a head somebody landed between that proof and this
            # push becomes the lease and is force-overwritten by work proved
            # against the head it used to be on.
            head=stranded,
            # The LOCAL commit that same proof counted, which is the work
            # going out. No developer ran on this tick, so the checkout is
            # writable throughout it -- another tick, an operator, a stray
            # descendant -- and a commit landing between the count and the
            # gate's own proof is a different candidate: measured, pushed and
            # receipted as the stranded work while nothing here ever read it.
            # Named, the two are one decision and a checkout standing anywhere
            # else refuses.
            candidate=evidence.candidate,
        ),
        check_fix_report=True,
    )
    if published.needs_report:
        _report_delivery.parks_an_undeliverable_report(
            gh, issue, state, _UNREPORTED_STRANDED_PARK.format(
                mentions=config.HITL_MENTIONS, commit=evidence.candidate, pr=state.get(_PR_NUMBER),
            ),
        )
    if published.held:
        return _models._StrandedPublication(held=True)
    if published.landed:
        return _models._StrandedPublication(pushed=True)
    log.warning(
        "repo=%s issue=#%s could not push the stranded fix on the "
        "no-feedback bounce; leaving it on the branch",
        spec.slug, issue.number,
    )
    return _models._StrandedPublication()


def _binds_the_stranded_report(ctx: _models._FixingContext) -> bool:
    """Publish the report the push this bounce made is for; say if this ends.

    The commit that push carried to the pull request is the one the report an
    earlier round recorded describes, and binding it here is the only road
    left: nothing else republishes this commit, so a delivery left unbound
    would never become a transaction anything could finish. The commit is read
    off the receipt the gate wrote for THIS attempt, never the standing value,
    which on a tick that pushed nothing names an older round.

    True is a road that is over. A report still OWED leaves the label where it
    is and the bookmarks with it, for the reconciliation ahead of a later
    handler to settle from the record. A settlement THIS route's own round
    raised the mark for has already applied the pairs that record froze, so
    nothing is written on top of it and the hand-back goes through the same
    correlation every other settlement-driven relabel does -- which is what
    keeps a settlement that landed under a label a human moved the issue to
    from taking it straight off again.

    False is a settlement that closed NOTHING of this route's, and the bounce
    carries on to spend the round it froze itself. A delivery is claimed by one
    key whoever wrote it, and this stage is not the only writer: an
    implementing candidate and the validating drift route each record one, and
    either can still be owed when a reviewer's change request moves the issue
    here. Settling such a record applies ITS route's frozen pairs and raises no
    mark of this stage's, so the bookmarks this bounce consumed and the
    reviewer round its push earned are still this caller's to write. Read as
    this round's settlement instead, the absent mark is what an unclaimed
    hand-back places on nothing at all: the relabel goes out over a
    `pending_fix_at` nothing cleared and a `review_round` nothing counted, and
    the next fixing round reads an in_review batch as a validating one.
    """
    if _reporting._holds_an_unpublished_report(
        ctx, _late_publication_state._published_commit(ctx.state),
    ).owed:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return True
    if not ctx.state.get(_state._SETTLED_ROUND):
        return False
    _report_recovery._finishes_a_settled_round(ctx)
    return True


def _holds_an_unproved_branch(
    ctx: _models._FixingContext, refusal: str,
) -> None:
    """Hold the bounce over a branch nothing could prove, and say so once.

    The relabel is the one thing this exit cannot take back, so it waits for a
    reading rather than for the absence of one. Nothing has moved while it
    waits: no round is spent, no bookmark is cleared, and the commit -- if
    there is one -- stays exactly where the last run left it, so the poll that
    finally takes the reading publishes it. A report recorded for that
    publication waits the same way and on this same park: the record is
    untouched, so the poll that publishes the commit binds the report to it and
    hands the round back over the park in one go.

    Announced rather than held in silence, because this is the last road of
    the tick: every other has already declined, so the alternative is an issue
    finding the same answer on every poll for as long as the pull request
    stays open with nobody told. What the notice names is the finding itself,
    which is the whole point of the probe answering in words -- a checkout an
    operator has to clear and a network request that did not return are the
    same silence from a bounce that only said "could not be established".

    Said once. The parked dispatch sends every later quiet poll back to this
    same exit, so a condition that keeps refusing reaches here again and
    again; announced each time it would bury its own first notice under a
    thread of identical ones. A park anybody ELSE has taken is left exactly as
    it is for a different reason: the issue is already waiting on a human and
    replacing their question with this one answers it on their behalf.

    BOUNDED, like every park that lands behind a reading it did not take
    itself. The rescan that found nothing to act on was taken at the top of
    the tick and placing the branch is a network call, so a human writing in
    that window wrote something this tick never looked at -- and it is
    numbered below the notice posted after it. Stamped at that notice, the
    watermark would carry their comment with it and the next quiet poll would
    place the branch, bounce, and hand the reviewer a head over guidance
    nobody ever answered. The bounded walk crosses our own comments and stops
    at theirs, so the reply stays unread for the resume it is owed.
    """
    if ctx.state.get(_state._AWAITING_HUMAN):
        return
    _guards._park_awaiting_human(
        ctx.gh, ctx.issue, ctx.state,
        _UNPROVED_BRANCH_PARK.format(
            mentions=config.HITL_MENTIONS, detail=refusal,
        ),
        reason=_state._REASON_UNPROVED_BRANCH,
        bounded=True,
    )
    ctx.state.set(_state._PARK_REASON, _state._REASON_UNPROVED_BRANCH)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)


def _bounce_without_feedback(
    gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue, state, pr,
) -> None:
    """Drop the route bookkeeping and hand the issue back to `validating`.

    The stranded publish runs first because a commit that reaches the PR here
    spends a reviewer round exactly like one a dev run pushed -- the head the
    reviewer is about to read is not the head it rejected -- so it earns the
    same `review_round` bookkeeping the pushed-fix exit applies. The route
    discriminator is read BEFORE the clear below drops it, which is what keeps
    the in_review route's reset apart from this route's bump.

    A report the issue still OWES changes every one of those answers, because
    the record is already carrying this route's bookkeeping for the write that
    completes its publication. The push is still made -- this bounce is the one
    tick that republishes a stranded commit, so a delivery left unbound here
    would never become a transaction anything could finish -- and nothing is
    spent, cleared or relabelled until the report is really there.

    Only a report of THIS route's changes them, though, and one that settled
    somewhere else drops this exit back onto its own pushed road: what the
    binding hands back is whether the settlement was this round's, and where it
    was not, the bookkeeping the record applied was some other route's.

    A branch the probe could not place against its pull request holds the same
    way, and it is answered AHEAD of the report, because it says the more
    particular thing about why nothing went out and it is the one of the two
    that can clear on its own. What is refused there is the relabel rather than
    the publish: nothing was pushed because nothing could be proved
    publishable, and a reviewer sent to the head anyway may be reading a pull
    request short of a commit this tick was the last to carry. The report rides
    that same wait -- it is the publication it was written for that is missing,
    not a road -- so the park is the retryable one and the poll that finally
    takes the reading publishes the commit, the report bound to it, and the
    hand-back behind both. Read as a report nothing can move, the same
    condition takes a park only a human clears, and the reading coming back a
    poll later ends nothing at all.
    """
    ctx = _models._FixingContext(gh, spec, issue, state, pr)
    pending_fix_at_was_set = state.get(_state._PENDING_FIX_AT) is not None
    # Frozen before the push and re-applied after it, so the gate's own write
    # and this tail cannot disagree: re-applying a value already written is a
    # no-op, where recomputing the round from the pinned comment would count
    # it twice.
    owed = _resume._spends_fix_round(state, pending_fix_at_was_set)
    # A report this issue still owes is carrying the same bookkeeping on its
    # own record, so the gate is handed NOTHING to close while one stands: a
    # receipt write that cleared the bookmarks here would leave an outstanding
    # publication with no batch to replay and a round already spent for a
    # report that may still fail to post. What closes them then is the write
    # that completes the transaction.
    reporting = _report_delivery.owes_a_report(state)
    stranded = _publish_stranded_fix(
        gh, spec, issue, state,
        _late_gate_models._SPENDS_NOTHING if reporting else owed,
    )
    if stranded.held:
        # The gate owns the issue from here -- parked, or handed to the
        # adjudication -- and the relabel below belongs to a bounce that is
        # not happening. The round it would have counted was spent inside the
        # gate's own write, ahead of the label it moved. The write still is
        # this caller's: a park posts its notice and leaves the flags in
        # memory for its caller to persist.
        gh.write_pinned_state(issue, state)
        return
    if stranded.pushed:
        # The report the push this bounce just made is the publication for
        # goes out first, and where it settles a round of THIS route's the
        # write that took it has already applied the pairs the record froze --
        # so the road ends there and nothing is written on top of it. A
        # settlement that closed some other route's bookkeeping ends nothing:
        # this bounce still owes the round its own push earned, exactly as it
        # would on a tick that never carried a report at all.
        if reporting and _binds_the_stranded_report(ctx):
            return
        _late_gate_models._spend(state, owed)
    elif stranded.unproved:
        # The probe could not say where the branch stands against its pull
        # request, and "nothing to publish" is the answer it gives to that as
        # well as to an empty branch. This exit is the last tick that would
        # publish a commit an earlier round stranded, so it waits for a
        # reading instead of relabelling on the absence of one: nothing is
        # spent, nothing is cleared, and the wait is announced rather than
        # repeated silently on every poll.
        #
        # Asked ahead of an owed report, and that order is the difference
        # between a park a poll clears and one only a human does. A report
        # still owed here is owed a PUBLICATION, and the reading that refused
        # is the whole reason there is none: held as a report no road can move,
        # the retry never happens and the reading coming back a poll later
        # ends nothing. Held as the reading it is, the next quiet poll comes
        # straight back to this exit, publishes the commit, binds the report
        # to it, and hands the round back over the same park.
        log.warning(
            "repo=%s issue=#%s could not prove where the branch stands "
            "against PR #%s on the no-feedback bounce; holding the relabel",
            spec.slug, issue.number, state.get(_PR_NUMBER),
        )
        _holds_an_unproved_branch(ctx, stranded.refusal)
        return
    elif reporting:
        # Nothing was published, the branch PROVED it is carrying nothing to
        # publish, and a report is still owed -- which is the one thing this
        # exit may not clear or relabel past: the bookmarks below are what an
        # outstanding publication replays from, and a reviewer sent to the head
        # instead would read work nothing on the pull request describes. The
        # record stands for the tick that publishes it -- and since this exit
        # is the last road of the tick, a wait nothing left can end is
        # announced here rather than held in silence.
        _reporting._holds_a_stalled_report(ctx)
        gh.write_pinned_state(issue, state)
        return
    else:
        # Nothing was published, so no round was landed -- but the bookmarks
        # this bounce read are consumed either way, and a later
        # in_review->fixing route must write fresh values rather than mix
        # rounds with them.
        _bookmarks._clear_pending_fix_bookmarks(state)
    _reporting._hands_the_round_back(ctx)


def _handle_fixing(gh: GitHubClient, spec: _config_models.RepoSpec, issue: Issue) -> None:
    state = _record_admission.admitted_state(gh, issue)

    pr = _fixing_preflight(gh, spec, issue, state)
    if pr is None:
        return

    # A report an earlier tick recorded and never bound is answered BEFORE the
    # scan below, because the scan is what the damage runs through: the input
    # that run consumed rides the same record, and until it is applied this
    # tick reads the same feedback as unread, pays a second developer to answer
    # it, and replaces the first developer's report with the second's.
    #
    # A binding that TOOK that delivery ends the tick. Settling it writes the
    # route bookkeeping the record froze -- the `pending_fix_*` bookmarks among
    # them -- so the rescan below would read this issue under a route it has
    # just left and answer an in_review batch as a validating one; and a
    # binding whose post did not land leaves a transaction the reconciliation
    # ahead of the next handler owns, which the no-feedback bounce below would
    # otherwise relabel straight past.
    #
    # A reviewer's change request handed over here whose developer's run wrote
    # nothing is answered right behind it, before the scan: its feedback is a
    # comment this orchestrator posted, which the scan filters out, so the
    # bounce below would spend a second reviewer on a round already reviewed.
    if _report_recovery._answers_a_report_first(
        _models._FixingContext(gh, spec, issue, state, pr),
    ) or _review_resume.finishes_a_handed_request(gh, spec, issue, state):
        return

    feedback = _feedback._rescan_fixing_feedback(gh, issue, pr, state)

    # `replay_batch` is set only by an accepted `/orchestrator continue`
    # command inside `_dispatch_parked_fixing`: the PRESERVED PR-feedback batch
    # (plus any genuinely new feedback that arrived with the command) to resume
    # the fresh dev on, instead of the per-tick rescan. It carries its surfaces
    # apart exactly as the rescan does, because the resume settles what it
    # replayed. It skips the debounce and re-grounds a dropped session in the
    # resume tail.
    #
    # `_dispatch_parked_fixing` bails (`stop=True`) unless something new has
    # arrived since the park bump: the watermarks were advanced past the
    # previously-consumed feedback, so `feedback` can only carry genuinely new
    # content, and without that guard a single poisoned tick would loop on
    # every poll, spamming the same dev-resume prompt.
    replay_batch: _models._FixingFeedback | None = None
    if state.get(_state._AWAITING_HUMAN):
        parked = _parked._dispatch_parked_fixing(
            _models._FixingContext(gh, spec, issue, state, pr), feedback,
        )
        if parked.stop:
            return
        replay_batch = parked.replay_batch

    # Nothing this tick may act on, which is two readings rather than one.
    # The watermarks already cover the triggering bookmarks (a prior tick
    # consumed them, or an operator advanced them manually); or a report the
    # issue OWES has already answered every item the rescan found. That second
    # one is not visible in the readers at all: they are held back until the
    # publication lands, so the batch that report was written for reads as
    # unread for as long as the push or the post keeps failing -- and resumed
    # on, it pays a second developer to write a second report over the
    # identical prompt, on every poll. The record's own frozen pairs are what
    # says so. An explicit `/orchestrator continue` (`replay_batch` set) still
    # replays, and a comment that landed since stands above those pairs and
    # runs as usual.
    #
    # Either way the road is the same: publish whatever is stranded on the
    # branch, bind the report that push is the publication for, and bounce
    # back to `validating` so the reviewer re-evaluates against the current
    # head -- except while a report is still owed, where that road holds the
    # relabel rather than leaving the issue stuck in `fixing` with no work.
    if not feedback.all_items or (
        replay_batch is None
        and _feedback._read_by_an_owed_report(state, feedback)
    ):
        _bounce_without_feedback(gh, spec, issue, state, pr)
        return

    if _feedback._fixing_debounce_open(feedback, replay_batch):
        return

    _resume._resume_fixing_and_dispatch_result(
        _models._FixingContext(gh, spec, issue, state, pr), feedback, replay_batch,
    )
