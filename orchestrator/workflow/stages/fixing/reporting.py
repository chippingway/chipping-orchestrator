# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""A fix round that finished on a report, and the write that closes it.

What such a round consumed and what its route spent ride the RECORD of that
report, applied by the write that completes its publication:
`docs/state-machine.md#_handle_fixing-label-workflowfixing`. A round on an issue
owing no report closes its own bookkeeping in `resume`.
"""
from __future__ import annotations

import logging

from orchestrator import config as _config
from orchestrator.git.verification import status as _worktree_status
from orchestrator.git.worktrees import naming as _naming
from orchestrator.typed_values import pinned_keys as _pinned_keys
from orchestrator.workflow.dev_session import (
    parks as _dev_parks,
    session_read as _dev_session_read,
    state as _dev_state,
)
from orchestrator.workflow.engine import (
    guards as _guards,
    report_binding as _report_binding,
    report_delivery as _report_delivery,
    report_outcomes as _report_outcomes,
    report_records as _report_records,
    report_refusal_notices,
)
from orchestrator.workflow.stages.fixing import (
    models as _models,
    report_publication as _publication,
    round_marks as _round_marks,
    state as _state,
)
from orchestrator.workflow.stages.implementing import late_gate_models as _late_gate_models
from orchestrator.workflow.stages.validating import (
    fix_disposition as _fix_disposition,
    models as _validating_models,
    state as _validating_state,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")

# The mark this route's settlement raises beside the bookkeeping it closes.
_SETTLES_THE_ROUND = ((_state._SETTLED_ROUND, True),)

# The park a resume answers, which the report its run hands on is recorded
# decided on as the tick read it (`report_records.HandedRun.decided_on`), so a park
# recorded meanwhile refuses it. Why is in the docs section the module links.
_PARK_FLAGS = frozenset((_pinned_keys.AWAITING_HUMAN, _pinned_keys.PARK_REASON))

# The parks a hand-back takes down. Why an `agent_timeout` park is not one is in
# the docs section the module links.
_PARKS_A_PUBLICATION_ANSWERS = frozenset((
    _validating_state._REASON_PUSH_FAILED, _state._REASON_UNPROVED_BRANCH,
))

_MISREAD_PARK = (
    "{mentions} this issue's developer run answered the pull request feedback "
    "with a message that reaches for the completion-report contract and does "
    "not keep it -- most often an `ACK:` line written beside a report, which "
    "the two readings contradict each other on. Nothing was published: any "
    "commit the run made is still in the worktree, the branch is untouched, "
    "and no report went onto the pull request. Read either half alone this "
    "would be wrong in a way nothing later could undo -- the `ACK:` returns "
    "the pull request to review as needing no change, and the report claims "
    "work nobody published. Reply and the orchestrator resumes the session; "
    "the answer it gives then is the one that counts."
)

# The road this stage's rounds are recorded on, through the recorder every fix
# road shares; the clauses word the hold of one that committed and did not
# FINISH.
_ROAD = _fix_disposition.FixRoad(
    _guards._ROUTE_DEV_FIX,
    left="left committed work on the branch answering the pull request feedback",
    earned_by="a review round",
)

_STALLED_PARK = (
    "{mentions} this issue still owes its pull request a developer report, and "
    "no road left on this workflow can get it there: there is no unread "
    "feedback to answer, nothing on the branch left to publish, and the "
    "publication itself declines -- most often because the issue was edited "
    "after the report was written, so the report answers requirements that "
    "have moved. Nothing was discarded: the report is still on the pinned "
    "comment and the pull request stands exactly where it did. Reply and the "
    "orchestrator resumes the session; the report it writes then answers the "
    "issue as it stands, supersedes the one that could not, and is the one "
    "that gets published. It needs no new commit to deliver it."
)

_UNDESCRIBED_PARK = (
    "{mentions} this issue's developer run committed work while a report an "
    "earlier run wrote is still owed to the pull request, and answered the "
    "feedback with no report of its own. Nothing was published: the commit is "
    "still in the worktree, the branch is untouched, and the earlier report is "
    "still on the pinned comment exactly as it was. That report describes the "
    "branch as it stood before this commit, so publishing it against the new "
    "head would hand a reviewer a description of work it does not cover -- and "
    "a report is the one thing this orchestrator cannot write for itself. "
    "Reply and the orchestrator resumes the session; the report it writes then "
    "describes the branch as it stands, supersedes the one that could not, and "
    "is the one that gets published."
)


def _holds_for_a_human(
    ctx: _models._FixingContext, run: _models._FixingResumeRun,
) -> bool:
    """The two replies this round may act on no half of, held for a human.

    True is a tick this call ended, with nothing published, any commit still in the worktree and the branch
    untouched. A reply that reached for the report CONTRACT and missed is the first: its halves can contradict each
    other, so neither is acted on. A round that COMMITTED with no report of its own while the issue still owes one
    (`report_delivery.owes_a_report`) is the second: a report already recorded, if any, describes the branch before
    the commit, so the work is recorded as UNDESCRIBED, whatever ended the run. A head that did not read after the
    run is no evidence of a commit; one that read after it over none read before counts as one.

    The two are asked INDEPENDENTLY and only the notice picks between them,
    because a reply can be both: a malformed message is no report, so a run
    that wrote one and committed has left work over a standing debt exactly
    as a plain question would. The notice is the misread one there, since the
    reply is what the human has to fix, save for a run an account quota stopped,
    which parks as the session limit whichever of the two held.
    """
    misread = not run.reported and _report_outcomes._reached_for_a_report(
        run.dev_result,
    )
    undescribed = (
        not run.reported
        and bool(run.after_sha)
        and run.after_sha != run.before_sha
        and _report_delivery.owes_a_report(ctx.state)
    )
    if not misread and not undescribed:
        return False
    if undescribed:
        ctx.state.set(_report_delivery.UNREPORTED_WORK, True)
    if _dev_session_read._is_session_limit(run.dev_result):
        # The same debt under the session limit, for the reason
        # `fix_disposition.FixRoad.records` gives.
        ctx.state.set(_report_delivery.OWED_REPORT, True)
        _dev_parks._on_question(ctx.gh, ctx.issue, ctx.state, _guards._ParkedRun(
            run.dev_result, _guards._ROUTE_DEV_FIX, before_sha=run.before_sha,
        ))
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return True
    notice = _MISREAD_PARK if misread else _UNDESCRIBED_PARK
    _report_delivery.parks_an_undeliverable_report(
        ctx.gh, ctx.issue, ctx.state,
        notice.format(mentions=_config.HITL_MENTIONS) + report_refusal_notices.snapshot_placement_note(run.dev_result),
    )
    return True


def _is_report_only(
    ctx: _models._FixingContext, run: _models._FixingResumeRun,
) -> bool | None:
    """Whether this run's whole answer is the report it wrote, or None.

    True is a completed run that moved no head, over a tree PROVED clean, on a pull request read AGAIN and
    standing on that head. Every reading is POSITIVE, because no absence proves the report describes what the
    pull request carries: a HEAD nobody could read comes back empty. The pull request is read again because this
    road pushes nothing, so no lease refuses a remote that moved while the developer was out.

    None is a reading that proved nothing -- a pull request or a head that did not read, a status that cannot
    vouch for the tree -- and says nothing about the round. False is an answer about it: a run that timed out or
    left a head other than the one read before it, a pull request this report may not go onto, or a tree PROVED
    to be carrying something.
    """
    if run.dev_result.timed_out or (
        run.after_sha and run.after_sha != run.before_sha
    ):
        return False
    if not run.after_sha:
        log.info(
            "issue=#%d could not read the checkout's head to say whether its "
            "report describes the published one; holding it for a tick that "
            "can", ctx.issue.number,
        )
        return None
    standing = _publication._stands_on(ctx, run.after_sha)
    if standing.unread:
        return None
    if standing.pull_request is None:
        return False
    tree = _worktree_status._worktree_status(run.worktree)
    return tree.is_clean if tree.readable else None


def _recording_stops_the_tick(
    ctx: _models._FixingContext,
    run: _models._FixingResumeRun,
    consumed: tuple,
    owed: _late_gate_models._Spends,
) -> bool:
    """Record this round's report, or hold the round over it.

    True is a tick this call ended, with nothing published. Which recordings
    end one is `FixRoad.records`' to say (`_ROAD`).

    The silent-park streak comes down BEFORE the recording: a round whose whole
    answer was its report makes no push that would reset it, and one later
    transient failure could rotate a session this round proved healthy.
    """
    if run.reported:
        ctx.state.set(_dev_state._SILENT_PARK_COUNT, 0)
    return _ROAD.records(ctx.gh, ctx.issue, ctx.state, _validating_models._DevFixRun(
        run.worktree, run.dev_result, run.before_sha or "",
        handed=_report_records.HandedRun(
            route=WorkflowLabel.FIXING,
            requirements_revision=run.requirements_revision,
            watermarks=consumed,
            spends=owed.fields + _SETTLES_THE_ROUND,
            decided_on=_PARK_FLAGS,
        ),
    ))


def _hands_the_round_back(ctx: _models._FixingContext) -> None:
    """Retire the mark the round settled on, then send the reviewer the head.

    The write goes out ahead of the relabel. A tick dying between the two leaves
    the mark down and, where one was raised, the transaction stamped, which is
    what a later tick retakes the relabel on
    (`round_marks._hand_back_left_unlanded`).

    A mark that cannot be PLACED comes down all the same, with no relabel (`docs/state-machine.md#pinned-state`, "Pinned
    state"). The parks a landed publication ANSWERS come down here, whichever road filed them.
    """
    places = _round_marks._places_the_round_in_hand(ctx.state)
    if places:
        _round_marks._stamps_the_round_handed_back(ctx.state)
    if ctx.state.get(_pinned_keys.PARK_REASON) in _PARKS_A_PUBLICATION_ANSWERS:
        ctx.state.clear_park()
    ctx.state.set(_state._SETTLED_ROUND, None)
    ctx.state.set("pre_implement_sha", None)
    ctx.gh.write_pinned_state(ctx.issue, ctx.state)
    if places:
        ctx.gh.set_workflow_label(ctx.issue, WorkflowLabel.VALIDATING)


def _holds_an_unpublished_report(
    ctx: _models._FixingContext, candidate: str = "",
) -> _models._ReportHold:
    """Put this round's report on the pull request; say where it is still owed.

    Bound to the publication first and posted second, in the engine's own two
    steps (`report_binding.binds_and_publishes`).

    `candidate` is the commit the CALLER proved, and it is the only subject
    this binding will take. The receipt this stage writes on a landed push is
    deliberately not read here: it is persistent, so on any tick that did not
    push it may name an older round's commit -- and a report bound to that one
    describes work that commit does not carry. An empty candidate binds nothing,
    and nor does any over work recorded as UNDESCRIBED: a report is about the
    branch as its own run left it, and commits it never saw stand over that.
    """
    if not candidate or ctx.state.get(_report_delivery.UNREPORTED_WORK):
        return _models._ReportHold(
            owed=_report_delivery.owes_a_report(ctx.state),
        )
    standing = _publication._stands_on(ctx, candidate)
    if standing.pull_request is None:
        return _models._ReportHold(
            owed=_report_delivery.owes_a_report(ctx.state),
            unread=standing.unread,
        )
    _report_binding.binds_and_publishes(
        ctx.gh, ctx.issue, ctx.state, _report_binding.ReportPublication(
            pull_request=standing.pull_request,
            repo_slug=ctx.spec.slug,
            branch=_naming._resolve_branch_name(
                ctx.state, ctx.spec, ctx.issue.number,
            ),
            commit=candidate,
            describes_the_issue=standing.describes_the_issue,
        ),
    )
    return _models._ReportHold(
        owed=_report_delivery.owes_a_report(ctx.state),
    )


def _holds_a_stalled_report(ctx: _models._FixingContext) -> None:
    """Announce a report no road left on this issue can move, once.

    One way in is a transaction the engine will not settle because the
    REQUIREMENTS it was written against have moved: a human edited the issue or
    commented on it after the report was recorded, the publication stands down
    for a drift resume, and this stage has none. What supersedes such a report
    is another report, and what brings one is the reply this park asks for.

    A park already standing is left exactly as it is, whoever took it:
    replacing its reason would answer a human's question on their behalf, or
    end the quiet retry this stage's own `stranded_unproved` park still earns.
    """
    if ctx.state.get(_pinned_keys.AWAITING_HUMAN):
        return
    _report_delivery.parks_an_undeliverable_report(
        ctx.gh, ctx.issue, ctx.state,
        _STALLED_PARK.format(mentions=_config.HITL_MENTIONS),
    )


def _finishes_a_reported_round(
    ctx: _models._FixingContext,
    owed: _late_gate_models._Spends,
    candidate: str,
) -> None:
    """Put this round's report on the pull request and close the round on it.

    A report still owed afterwards holds the relabel and leaves the round open:
    what closes it is the write that completes the transaction, here or in the
    reconciliation ahead of a later handler.

    A reading the binding could not TAKE buys no WRITE either: the attempt
    behind it staged nothing worth one, and a write could go over what somebody
    else wrote in between.

    With nothing owed, the caller's own `owed` is applied whichever report
    settled. A round whose report rode a record has had these very fields
    written by the settlement already, so re-applying the frozen values is a
    no-op; one that brought no report of its own may have settled another
    route's record, which closes none of them.
    """
    hold = _holds_an_unpublished_report(ctx, candidate)
    if hold.unread:
        return
    if hold.owed:
        ctx.gh.write_pinned_state(ctx.issue, ctx.state)
        return
    _late_gate_models._spend(ctx.state, owed)
    _hands_the_round_back(ctx)
