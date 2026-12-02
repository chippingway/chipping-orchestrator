# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Recover an approved commit whose push never happened.

The window the frozen pair cannot cover, one step past it. A candidate the
gate measures at or under the ceiling is APPROVED and its generation retired
in a single durable write, deliberately and before the push -- so a tick that
dies past that write leaves no record to reconcile from and an approval naming
a commit the pull request never received.

Nothing on the stage below reads it. `validating` spawns a reviewer over the
head the pull request already has, the merge gate behind that offers a human a
pull request the work is not on, and the docs pass commits on top of a branch
review never saw. Recovery publishes the commit and uses the lease on its
approval. If a fix still needs its developer report, the approval stays
pinned while the fixing handler obtains the report.
"""
from __future__ import annotations

import logging
from dataclasses import replace

from orchestrator import config
from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow import transitions as _transitions
from orchestrator.workflow.engine import (
    comments,
    repair_parks,
    report_delivery,
    report_delivery_state,
)
from orchestrator.workflow.late_split import (
    keys as _late_keys,
    models as _late_models,
    payloads as _payloads,
    state as _late_state,
)
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_command,
    late_fix_report,
    late_gate_models as _late_gate_models,
    late_park_notices as _late_park_notices,
    late_push as _push,
    late_records as _records,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


# The revision a checkout's own head is named by.
_HEAD = "HEAD"


# Why a checkout cannot pay the debt standing on this issue. Each is spelled
# as the park comment reads it, because what an operator has to put back
# differs by which of the three it is.
_ABSENT_CHECKOUT = "the checkout that commit was made in is not on this host"


_UNREADABLE_CHECKOUT = (
    "the checkout that commit was made in cannot say what it is standing on"
)


_MOVED_CHECKOUT = "the checkout is standing on `{head}` instead"


_UNREACHABLE_DEBT_PARK = (
    "{mentions} this issue's committed candidate was measured and allowed to "
    "join its pull request, and the push that would have put it there never "
    "happened -- and it cannot be made from here, because {refusal}. So the "
    "pull request does not carry `{candidate}` and no stage has been run over "
    "it: a reviewer would vote on a head nobody adjudicated. Restore the "
    "checkout to that commit -- or repair the pinned comment if the work is "
    "gone -- and the next tick publishes it, without re-running any agent."
)


# What a debt this tick could not pay is reported as.
_UNPUBLISHED_DEBT = (
    "the commit an approval owes a push for could not be pushed onto pull "
    "request #{number}"
)


# The park a publication that missed leaves, and the flag standing beside it.
# Spelled here rather than imported from the four stage packages that write it,
# for the reason `late_records` keeps route bookkeeping out of this domain: a
# stage's own vocabulary stays that stage's to describe.
_PUSH_FAILED = "push_failed"


_AWAITING_HUMAN = "awaiting_human"


_UNPUBLISHED_DEBT_PARK = (
    "{mentions} this issue's committed candidate was measured and allowed to "
    "join its pull request, and the push that would have put it there never "
    "landed -- so the pull request has not received it and no stage has been "
    "run over it. A push refused here is usually the lease doing its job, "
    "which means something landed on that pull request while the publication "
    "was outstanding. Reconcile the branch with what landed and `{candidate}` "
    "is published from there, without re-running any agent."
)


def _owes_a_published_push(
    label: WorkflowLabel | None, state: PinnedState,
) -> bool:
    """Whether an existing PR has an approval to resolve before dispatch.

    A fixing approval identifies an existing PR on any label. A live
    adjudication owns that approval until settlement. For other approvals,
    the recorded commit and lease identify a push owed to an existing PR.
    """
    if state.get(_state._APPROVED_FIX_REPORT) is not None:
        return label != WorkflowLabel.DECOMPOSING or not _late_state.read_late_generation(state).is_present
    if label is None or label == WorkflowLabel.DECOMPOSING:
        return False
    return bool(
        _late_approval_reading._approved_commit(state) and _late_approval_reading._approved_lease(state),
    )


def _unpayable_debt(gate: _late_gate_models._Gate, approved: str) -> str:
    """Why this approval cannot be paid from here, or "" where it can.

    An approval is a claim about ONE commit, so the only checkout it can be
    paid from is the one standing on it. Three readings say it is not, and
    every one of them is evidence rather than an absence: a checkout this host
    does not have, one whose head nothing could read, and one standing
    somewhere else.

    The commit is handed IN rather than read here, because the reading this
    proof takes and the one the gate takes behind it have to be about the same
    approval -- and it is the caller that names it to the gate.

    None of them lets the stage run. The debt says a commit the pull request
    does NOT carry was measured and allowed to join it, so a handler run
    behind any of these works from a publication the approved work is not on
    -- the reviewer votes on a head nobody adjudicated, the merge gate offers
    a human that head, and the docs pass commits on top of it. Which of the
    three it is changes only what the operator has to put back, so the refusal
    names it and stops.

    A branch some owner deliberately moved OFF the approved commit is not one
    of these, and never reaches here: an approval whose commit was abandoned
    is superseded, and the owner doing the abandoning drops it -- the auto
    rebase's own reset does exactly that when its push is refused.
    """
    if not gate.worktree.exists():
        return _ABSENT_CHECKOUT
    proved = _measurement_commits._prove_candidate_commit(gate.worktree, _HEAD)
    if not proved.is_frozen:
        return _UNREADABLE_CHECKOUT
    if proved.sha == approved:
        return ""
    return _MOVED_CHECKOUT.format(head=proved.sha)


_MOVED_STAGE_DEBT = (
    "the stage it was approved on publishes onto a pull request and this "
    "issue is on `{label}`, which does not"
)


_MOVED_STAGE_DEBT_PARK = (
    "{mentions} this issue's committed candidate was measured and allowed to "
    "join its pull request, the push that would have put it there never "
    "happened, and the label has since moved to `{label}` -- a stage with no "
    "pull request to publish onto. So the debt cannot be paid from here and "
    "the stage may not run either: it would work from a publication that "
    "never received `{candidate}`. Put the label back on the stage the "
    "approval was taken on and the next tick publishes it, without re-running "
    "any agent."
)


def _checks_fix_report(state: PinnedState, stage: WorkflowLabel | None) -> bool:
    """Apply the fix gate unless the approval or its outstanding delivery identifies another route."""
    if state.carries(_state._APPROVED_FIX_REPORT):
        return state.get(_state._APPROVED_FIX_REPORT) is not None
    if stage == WorkflowLabel.FIXING or state.get(_late_keys.FIX_REPORT_REQUIRED):
        return True
    if state.get(report_delivery.UNREPORTED_WORK) or state.get(report_delivery.OWED_REPORT):
        return True
    delivery = report_delivery_state.read_delivered_report(state)
    return (
        delivery is None or delivery.route != stage
        or state.get(_state._PARK_REASON) == report_delivery.UNDELIVERABLE_REPORT
    )


def _publishes_the_debt(
    gate: _late_gate_models._Gate, label: WorkflowLabel | None,
) -> bool:
    """Pay an approval the tick that took it never got to, before the stage.

    Nothing is measured again: the gate already ruled on this commit and the
    record that said so is gone, so what is owed is the push under the id it
    decided about and the head it decided against. Both come off the approval,
    which is the only place either still exists.

    False lets the stage handler run. A landed push has paid the debt and
    written its receipt. A fix awaiting its developer report also returns
    False on fixing so its handler can resume the developer on a reply. A
    relabel to another PR-backed stage holds that stage and keeps the approval.
    Other gate holds, failed pushes, and unusable checkouts stop the tick.

    The approved commit is read ONCE and handed to both steps. The proof above
    and the gate below each take their own reading of the checkout's head, and
    between the two the worktree is writable -- so a commit landing in that
    window would pass a proof taken against the approval and then be measured,
    pushed, and receipted by a gate that was told to publish whatever it found.
    Named, the two are one decision: the gate refuses a checkout standing
    anywhere but on the commit this debt is for, and the approval is left
    exactly as it is for the retry.

    What the route still owed is restored with it and closed BY the landing.
    There is no run behind this tick to re-derive a reviewer round, a consumed
    fix batch, or a docs receipt from, and no later tick goes back for them:
    the caller whose push failed parked and returns to a stage that
    short-circuits on the park. So the obligations the approval carried past
    its own retirement ride the receipt's write, and the transient park that
    failed push left goes with them -- the condition it names is over the
    moment the commit reaches the pull request, and a park nobody clears is an
    issue waiting on a human for a failure that has already healed.
    """
    approved = _late_approval_reading._approved_commit(gate.state)
    gate = replace(gate, review_fix=_checks_fix_report(gate.state, label))
    if gate.state.get(_state._APPROVED_FIX_REPORT) is not None and label != WorkflowLabel.FIXING:
        notice = f"Restore `{WorkflowLabel.FIXING}` to publish the approved fix `{approved}` on its recorded PR."
        if not late_command._already_said(gate, notice) and late_fix_report.still_current(gate):
            comments._post_issue_comment(gate.gh, gate.issue, gate.state, f"{config.HITL_MENTIONS} {notice}")
            gate.gh.write_pinned_state(gate.issue, gate.state)
        return True
    if _unreachable_debt(gate, label, approved):
        return True
    log.info(
        "issue=#%d records a commit an approval owes a push for and no "
        "generation to reconcile it from; publishing it before the stage runs",
        gate.issue.number,
    )
    published = _push._publishes(
        gate,
        _naming._resolve_branch_name(
            gate.state, gate.spec, gate.issue.number,
        ),
        _late_gate_models._Entered(
            reconciling=True,
            # The approval IS the reading this call is answering, so the
            # switch has nothing left to say about the commit it names.
            answering=True,
            # The head the approval was frozen against. The generation that
            # froze the pull request's head was retired by the write that
            # approved the commit, so re-reading it would answer with wherever
            # that pull request has moved to since.
            head=_late_approval_reading._approved_lease(gate.state),
            # The commit the approval is FOR, which is the only one this push
            # may publish: the debt was granted about it, the receipt will
            # name it, and a checkout something moved past the proof above is
            # refused rather than published in its place.
            candidate=approved,
            # This tick has no caller behind it to close any of that once
            # the call returns, and the landing is what closes it -- in the
            # same durable write the receipt rides, since a crash between the
            # two would leave the publication recorded and the round it spent
            # not.
            spends=_owed_by_the_route(gate.state),
        ),
        check_fix_report=gate.review_fix,
    )
    if published.needs_report:
        if label != WorkflowLabel.FIXING:
            repair_parks.FixReportRepair.for_fix_approval(approved).park(gate.gh, gate.issue, gate.state)
        return label != WorkflowLabel.FIXING
    if published.landed:
        return False
    if published.held:
        gate.gh.write_pinned_state(gate.issue, gate.state)
    else:
        _park_failed_push(gate, _late_state.read_late_generation(gate.state))
    return True


def _owed_by_the_route(state: PinnedState) -> _late_gate_models._Spends:
    """What the tick that approved this commit still owes, plus its park.

    The route bookkeeping comes off the record, where the write that granted
    the approval left it: a reviewer round a fix spends, the bookmarks a
    consumed batch clears, the head a finished docs pass produced. Restored
    rather than re-derived, because no developer ran on this tick and nothing
    else on the issue remembers what its caller was part-way through.

    The park is the other half of the same recovery and is spelled here rather
    than on the record, because it is not something a route DECLARED -- it is
    what the unfinished publication itself left behind. An approval standing
    beside a park is always that: this reconciliation runs ahead of every
    handler, so a debt never survives into a later tick's park -- the only way
    the two are on one comment is that the tick which took the approval could
    not finish the publication and stopped for a human. A push that missed
    parks `push_failed`, and a checkout that moved or dirtied around one that
    landed parks `late_candidate_moved`; both name a condition a landed
    republication has just ended, and the steps ahead of it prove exactly
    that -- the checkout is on the approved commit, its tree is provably
    clean, the pull request carries the commit, and the checkout is still on
    it afterwards.

    Applied only where the push LANDS, since the pairs travel to the write the
    receipt makes and nothing applies them otherwise. So a tick that misses
    again leaves the park exactly as it found it.
    """
    owed = _late_state.read_late_spends(state)
    if not state.get(_AWAITING_HUMAN):
        return _late_gate_models._Spends(fields=owed)
    return _late_gate_models._Spends(fields=(
        *owed,
        (_AWAITING_HUMAN, False),
        (_state._PARK_REASON, None),
    ))


def _unreachable_debt(gate: _late_gate_models._Gate, label: WorkflowLabel | None, approved: str) -> bool:
    """Park once if the stage or its checkout cannot publish this approval.

    A fixing approval's park is the gate's checkpoint (`_Gate.checkpoint`), so
    a report withdrawn while its notice was posted is kept.
    """
    if _transitions.publishes_onto_a_pull_request(label):
        refusal = _unpayable_debt(gate, approved)
        if not refusal:
            return False
        notice = _UNREACHABLE_DEBT_PARK.format(mentions=config.HITL_MENTIONS, candidate=approved, refusal=refusal)
    else:
        refusal = _MOVED_STAGE_DEBT.format(label=label)
        notice = _MOVED_STAGE_DEBT_PARK.format(mentions=config.HITL_MENTIONS, candidate=approved, label=label)
    if _late_park_notices._already_parked(gate) or not late_fix_report.still_current(gate):
        return True
    _late_park_notices._parked(
        gate, _records._reportable(gate, _late_state.read_late_generation(gate.state)), refusal, notice,
    )
    gate.checkpoint()
    return True


def _park_failed_push(gate: _late_gate_models._Gate, recorded: _late_models.LateGeneration) -> None:
    """Persist the first rejected push and leave its approval available for retry.

    Each poll tries the same commit and lease. A standing push_failed park
    already tells the operator about the rejection. A fixing approval's park
    is the gate's checkpoint, so it keeps a report withdrawn meanwhile.
    """
    if gate.state.get(_state._PARK_REASON) == _PUSH_FAILED:
        log.warning(
            "issue=#%d still owes a push onto pull request #%s that will not "
            "land; holding the tick without a second notice",
            gate.issue.number,
            _payloads.as_identity(gate.state.get(_state._PR_NUMBER)),
        )
        return
    _late_park_notices._parked(
        gate, _records._reportable(gate, recorded),
        _UNPUBLISHED_DEBT.format(
            number=_payloads.as_identity(gate.state.get(_state._PR_NUMBER)),
        ),
        _UNPUBLISHED_DEBT_PARK.format(
            mentions=config.HITL_MENTIONS,
            candidate=_late_approval_reading._approved_commit(gate.state) or recorded.candidate_sha,
        ),
    )
    # The reason the stage recoveries know how to retry, rather than the
    # measurement park `_parked` writes: nothing here failed to READ anything
    # -- the reading is settled and the push is what missed -- and a transient
    # reason is what lets the route that owns this issue try again on its own.
    gate.state.set(_state._PARK_REASON, _PUSH_FAILED)
    gate.checkpoint()
