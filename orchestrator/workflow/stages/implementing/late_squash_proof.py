# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Prove a squash's checkout, retained ownership, publication receipt, and retry lease.

A changed checkout is held without resetting work this squash did not make.
An approval, receipt, or live generation keeps its squash standing, and a
receipt for that exact rewrite lets recovery lease the already-published tip --
which, over a checkout standing on that tip with no other push owed, makes the
recovery a leased no-op that publishes nothing new. Which holds keep the
rewrite, and why, is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`.
"""
from __future__ import annotations

import logging

from orchestrator import config
from orchestrator.git.measurement import commits as _measurement_commits
from orchestrator.workflow.late_split import (
    collapses as _collapses,
    state as _late_state,
)
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_claims as _claims,
    late_gate_models as _late_gate_models,
    late_park_notices as _late_park_notices,
    late_publication_state as _late_publication_state,
    late_records as _records,
)

log = logging.getLogger("orchestrator.workflow")



# The revision a checkout's own head is named by.
_HEAD = "HEAD"


# How a squash can fail to be the thing this owner publishes. Each is spelled
# as the park comment reads it, because what an operator has to reconcile
# differs by which side of the push it was noticed on.
_MOVED_CHECKOUT = (
    "the squash made `{squashed}` and the checkout stands on `{head}`"
)


_MOVED_SQUASH_PARK = (
    "{mentions} the reviewer approved this pull request and the orchestrator "
    "squashed its commits, but the checkout it squashed in is not the one the "
    "squash left behind: {refusal}. Something committed over the worktree "
    "while the publication was being made, so nothing has been handed on -- "
    "and the branch is left exactly as it was found rather than reset, since "
    "whatever moved it made a commit nobody here can account for. Reconcile "
    "the worktree with what landed and the next tick squashes afresh."
)


def _rewrite_stands(gate: _late_gate_models._Gate, squashed: str) -> bool:
    """Whether a HELD squash must be left on the branch it rewrote.

    Left wherever a record names the squash (`_named_by`) or the checkout is
    not the squash at all: the branch may go back
    only where nothing durable is left pointing at what is on it.

    The checkout is proved again here rather than taken from the reading
    before the push, and the two guard different steps: that one decides
    whether to PUBLISH, and a whole gated push stands between it and the
    reset this one decides.
    """
    if _named_by(gate.state, squashed):
        return True
    proved = _measurement_commits._prove_candidate_commit(gate.worktree, _HEAD)
    return not (proved.is_frozen and proved.sha == squashed)


def _named_by(state, squashed: str) -> bool:
    """Whether this record names the squash as work something still owns.

    Three fields, because three different things point at a commit and each
    outlives the step that wrote it: the receipt says the remote has it, the
    approval says a push is owed for it, and a live generation says a reading
    is about it. Any one of them left naming a commit the branch no longer has
    is a record every later tick trips over -- so the reset is the destructive
    step wherever one of them answers.
    """
    named = (
        _late_publication_state._published_commit(state),
        _late_approval_reading._approved_commit(state),
        _late_state.read_late_generation(state).candidate_sha,
    )
    return bool(squashed) and squashed in named


def _standing_on_the_squash(gate: _late_gate_models._Gate, squashed: str) -> bool:
    """Whether the checkout is still the commit the squash just made.

    Proved rather than read: a revision this host cannot peel is not a head
    that matches anything. A checkout standing somewhere else is not rolled
    back to the pre-squash head either -- whatever moved it committed
    something, and a reset would destroy work nobody here can account for. It
    parks with the branch exactly as it was found.
    """
    proved = _measurement_commits._prove_candidate_commit(gate.worktree, _HEAD)
    if proved.is_frozen and proved.sha == squashed:
        return True
    return _refuses_the_squash(
        gate,
        _MOVED_CHECKOUT.format(
            squashed=squashed, head=proved.sha or "an unreadable head",
        ),
    )


def _refuses_the_squash(gate: _late_gate_models._Gate, refusal: str) -> bool:
    """Park a squash whose checkout is not the commit it was handed, and stop.

    Reported and parked the way every other reading this gate could not take
    is, so an operator sees one shape for "the checkout is not what this was
    about" whichever side of the push it was noticed on. The flags are left in
    memory for the caller that ran this to persist, exactly as the gate's own
    parks are.
    """
    log.error(
        "issue=#%d cannot publish the squash it made (%s); refusing to hand a "
        "checkout nobody squashed to the pull request",
        gate.issue.number, refusal,
    )
    _late_park_notices._parked(
        gate, _records._reportable(gate, _late_state.read_late_generation(
            gate.state,
        )),
        refusal,
        _MOVED_SQUASH_PARK.format(
            mentions=config.HITL_MENTIONS, refusal=refusal,
        ),
    )
    return False


def _leased_head(
    gate: _late_gate_models._Gate,
    recorded: _collapses.LateCollapse,
    squashed: str,
) -> str:
    """The head a resumed collapse is entered on, of the two it may be.

    The recorded head is the ordinary one: the collapse was made over it, the
    pull request is still standing there, and the force-push that finishes the
    rotation is what moves it.

    The SQUASH itself is the other, and only where a durable receipt says this
    issue's own push put it there -- the commit recorded as published, dated
    to this attempt by the head it replaced.

    A recovery handed the one commit it may publish as a no-op
    (`_Gate.no_op_of`) is entered on that commit and nothing else, whatever
    the receipt reads by now, so its push can only find the remote already
    there.
    """
    if gate.no_op_of:
        return gate.no_op_of
    if _already_published(
        gate.state, recorded.head, squashed,
        _late_publication_state._recorded_pull_request(gate.state),
    ):
        return squashed
    return recorded.head


def _already_published(
    state, replaced: str, squashed: str, pull_request: int,
) -> bool:
    """Whether a durable receipt says this issue's push put the squash out.

    The receipt, the head it was pinned to, and the pull request it went onto
    date one
    push to one collapse -- the commit that went out, from the head this record
    says was rewritten, onto the publication the caller is proving against.
    """
    return _late_publication_state._publication_from(
        state, replaced, pull_request,
    ) == squashed


def _receipted_landing(gate: _late_gate_models._Gate, recorded: _collapses.LateCollapse) -> str:
    """The commit finishing `recorded` publishes as a no-op, a push this issue's own receipt proves landed; or "".

    The receipt has to name the commit this issue pushed from the head the
    record says was rewritten, onto the pull request it records
    (`_already_published`), and the checkout has to stand on exactly that
    commit, proved rather than read -- so the resume is entered, and its push
    leased, on that very commit (`_leased_head`): a remote standing anywhere
    else refuses the push rather than receiving it. A checkout still on the
    recorded head is no rewrite at all, and one on any other commit would be
    published under the recorded head's lease instead.

    And nothing else may be left owing a push of its own: no approval naming a
    commit, and no generation still awaiting its count, either of which the
    publication reconciliation pays whatever this answered.

    The commit is handed on rather than a yes, because the proof is a reading
    of a checkout that stays writable: the recovery is bound to it
    (`_Gate.no_op_of`), refusing a checkout that has moved off it since and
    leasing its push on it whatever the receipt reads by then.
    """
    proved = _measurement_commits._prove_candidate_commit(gate.worktree, _HEAD)
    if not proved.is_frozen or proved.sha == recorded.head:
        return ""
    pull_request = _late_publication_state._recorded_pull_request(gate.state)
    if not _already_published(gate.state, recorded.head, proved.sha, pull_request):
        return ""
    owed = _late_approval_reading._approved_commit(gate.state) or _claims._awaits_its_count(
        _late_state.read_late_generation(gate.state),
    )
    return "" if owed else proved.sha
