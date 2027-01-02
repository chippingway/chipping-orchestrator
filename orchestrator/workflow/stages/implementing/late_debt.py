# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""An approval still standing on the record, paid before the stage runs.

One stands where its push never happened, and also where a push landed over
a checkout it could not prove (`late_push`), the landed commit on both halves.

The debt is paid HERE, ahead of every handler, under the commit and the
lease the approval records. Why the window exists is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`
("An approval with no generation behind it").
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.git.worktrees import naming as _naming
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values
from orchestrator.workflow import transitions as _transitions
from orchestrator.workflow.dev_session import reserved_replies as _reserved_replies
from orchestrator.workflow.late_split import state as _late_state
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_gate_models as _late_gate_models,
    late_park_notices as _late_park_notices,
    late_push as _push,
    late_records as _records,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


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
    """Whether a stage is holding an approval its publication still owes a push or a checkout proof.

    The LEASE is what says this is one of these: an implementing-seam
    approval (`late_approval_state._owes_a_publication`) records none and is
    left to the publication that owns it.

    Neither is an issue under the adjudication, whatever it records.

    Every other label answers True over an approval and its lease, and the
    payment behind this is what says whether the stage may make it. That split is deliberate: a debt this owner
    could not pay and did not SEE is a stage running over a publication or a
    checkout nothing showed the approved commit is on, which is the one
    outcome the whole reconciliation exists to prevent.
    """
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


def _moved_stage_debt(
    gate: _late_gate_models._Gate, label: WorkflowLabel | None,
) -> bool:
    """Stop a tick whose debt belongs to a stage the label has left.

    The stages a debt may be paid from are those
    `transitions.publishes_onto_a_pull_request` names. Paid from any other,
    the push would go onto a branch that stage knows nothing about and the
    handler behind it would be dispatched over the result.

    Announced once where its park's write lands
    (`late_park_notices._already_parked`): nothing this process can repair is
    behind it -- a human moved the label, and only a human can put it back.
    """
    log.error(
        "issue=#%d owes a push onto a pull request and is labelled %r, which "
        "publishes onto none; refusing to publish or to run its stage",
        gate.issue.number, label,
    )
    if gate.state.get(_pinned_keys.PARK_REASON) == _reserved_replies.PARK_MEASUREMENT_FAILED:
        return True
    _late_park_notices._parked(
        gate, _records._reportable(gate, _late_state.read_late_generation(
            gate.state,
        )),
        _MOVED_STAGE_DEBT.format(label=label),
        _MOVED_STAGE_DEBT_PARK.format(
            mentions=config.HITL_MENTIONS,
            label=label,
            candidate=_late_approval_reading._approved_commit(gate.state),
        ),
    )
    gate.gh.write_pinned_state(gate.issue, gate.state)
    return True


def _publishes_the_debt(
    gate: _late_gate_models._Gate, label: WorkflowLabel | None,
) -> bool:
    """Pay an approval still standing on the record, before the stage.

    What is owed is the push under the commit and the lease the approval
    records, through the gate; whether the approval still stands without
    another reading is `late_gate_permission._approved_on_a_reading`'s.

    False is a landed push (`late_push._PushedCandidate`), and the handler
    runs behind it over the same world the tick that approved it would have
    handed over. Everything else stops the tick: a
    hold is the gate's own, a push not confirmed leaves the approval
    standing for the retry, and a checkout that cannot pay it at all is a
    human's to put back. None of the three lets the stage run over a
    publication or checkout this payment did not prove.

    The approved commit is read ONCE and handed to both steps, so the gate
    refuses a checkout standing anywhere but on the commit this debt is for,
    and the approval is left exactly as it is for the retry.
    """
    if not _transitions.publishes_onto_a_pull_request(label):
        return _moved_stage_debt(gate, label)
    approved = _late_approval_reading._approved_commit(gate.state)
    unpayable = _unpayable_debt(gate, approved)
    if unpayable:
        return _unreachable_debt(gate, unpayable)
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
            # same write the receipt rides, since a crash between the
            # two would leave the publication recorded and the round it spent
            # not.
            spends=_owed_by_the_route(gate.state),
        ),
    )
    if published.landed:
        return False
    if published.held or _unpublished_debt(gate):
        gate.gh.write_pinned_state(gate.issue, gate.state)
    return True


def _owed_by_the_route(state: PinnedState) -> _late_gate_models._Spends:
    """What the tick that approved this commit still owes, plus its park.

    The route bookkeeping comes off the record, where the write that granted
    the approval left it (`docs/state-machine.md#pinned-state`, "A held pair's
    continuation"), because no developer ran on this tick.

    Where the issue stands parked, the two fields that clear the park ride
    beside that bookkeeping; they are spelled here rather than read off the
    record, because no route declared them.

    Nothing here applies them: they are handed to the gate as its `spends`,
    and when they are spent is the gate's and the push's rule.
    """
    owed = _late_state.read_late_spends(state)
    if not state.get(_pinned_keys.AWAITING_HUMAN):
        return _late_gate_models._Spends(fields=owed)
    return _late_gate_models._Spends(fields=(
        *owed,
        (_pinned_keys.AWAITING_HUMAN, False),
        (_pinned_keys.PARK_REASON, None),
    ))


def _unreachable_debt(gate: _late_gate_models._Gate, unpayable: str) -> bool:
    """Stop a tick whose approved commit this checkout cannot publish.

    Announced once where its park's write lands
    (`late_park_notices._already_parked`). The condition is not one this
    process can repair -- the commit is on a host this one is not, or behind a
    checkout an operator has to restore. A park already standing for the same
    reading is left exactly as it is.
    """
    if gate.state.get(_pinned_keys.PARK_REASON) == _reserved_replies.PARK_MEASUREMENT_FAILED:
        log.warning(
            "issue=#%d still owes a push it cannot make (%s); holding the "
            "tick without a second notice",
            gate.issue.number, unpayable,
        )
        return True
    _late_park_notices._parked(
        gate, _records._reportable(gate, _late_state.read_late_generation(
            gate.state,
        )),
        unpayable,
        _UNREACHABLE_DEBT_PARK.format(
            mentions=config.HITL_MENTIONS,
            candidate=_late_approval_reading._approved_commit(gate.state),
            refusal=unpayable,
        ),
    )
    gate.gh.write_pinned_state(gate.issue, gate.state)
    return True


def _unpublished_debt(gate: _late_gate_models._Gate) -> bool:
    """Park a debt this tick was allowed to pay and could not.

    The approval and its lease are left exactly as they are, which is what
    makes the retry free: it asks for the same commit against the same head.

    A park already standing for this is left EXACTLY as it is, and that is the
    whole of what this tick does about it. The ordinary way to reach here is
    the second poll of a push that keeps missing: the caller whose own push
    failed parked `push_failed`, this retry asks for the same commit against
    the same head, and it misses again. A fresh mention there is one nobody
    can answer any faster -- and rewriting the reason would replace a
    transient park the stage recoveries retry with one only a human clears,
    so the issue would stop healing itself the moment it started failing.

    So the first miss on an unparked issue -- a crash between a failed push
    and the caller's own park -- is announced under that same transient
    reason, and every miss after it is silent while that park stands on the
    pinned comment. True where this staged something new for the caller to
    write, so a silent retry costs no write either.
    """
    if gate.state.get(_pinned_keys.PARK_REASON) == _PUSH_FAILED:
        log.warning(
            "issue=#%d still owes a push onto pull request #%s that will not "
            "land; holding the tick without a second notice",
            gate.issue.number,
            _pinned_values.as_identity(gate.state.get(_pinned_keys.PR_NUMBER)),
        )
        return False
    _late_park_notices._parked(
        gate, _records._reportable(gate, _late_state.read_late_generation(
            gate.state,
        )),
        _UNPUBLISHED_DEBT.format(
            number=_pinned_values.as_identity(gate.state.get(_pinned_keys.PR_NUMBER)),
        ),
        _UNPUBLISHED_DEBT_PARK.format(
            mentions=config.HITL_MENTIONS,
            candidate=_late_approval_reading._approved_commit(gate.state),
        ),
    )
    # The reason the stage recoveries know how to retry, rather than the
    # measurement park `_parked` writes: nothing here failed to READ anything
    # -- the reading is settled and the push is what missed -- and a transient
    # reason is what lets the route that owns this issue try again on its own.
    gate.state.set(_pinned_keys.PARK_REASON, _PUSH_FAILED)
    return True
