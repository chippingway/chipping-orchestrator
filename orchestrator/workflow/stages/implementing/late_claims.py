# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""What a post-publication record claims, and the claims nothing may act on.

Two readings of the same pinned fields, taken together because they are the
same question asked twice: does this issue still owe the gate something, and
can the record it owes it under be read at all.

The raw fields are read here, before anything is parsed into
a shape that can lose them, and a claim that cannot be made whole parks.
Why, and on which stages, is in
`docs/state-machine.md#the-size-gate-on-a-published-pull-request-every-push-onto-an-open-pr`
("A record that CLAIMS a reading it cannot produce").
"""
from __future__ import annotations

import logging
from types import MappingProxyType

from orchestrator import config
from orchestrator.github.pinned_state import PinnedState
from orchestrator.workflow import transitions as _transitions
from orchestrator.workflow.late_split import (
    keys as _late_keys,
    rewrite_reading as _rewrite_reading,
    state as _late_state,
)
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.implementing import (
    late_approval_reading as _late_approval_reading,
    late_gate_models as _late_gate_models,
    late_measurement_state as _late_measurement_state,
    late_park_notices as _late_park_notices,
    late_records as _records,
    state as _state,
)
from orchestrator.workflow.state import WorkflowLabel

log = logging.getLogger("orchestrator.workflow")


def _awaits_its_count(recorded: LateGeneration) -> bool:
    """Whether a live post-publication record still owes its measurement.

    False once the split that reading earned has settled: a candidate that
    became children owes no count.
    """
    if not recorded.publication.is_complete or recorded.cancelled:
        return False
    if recorded.split_has_settled:
        return False
    return bool(recorded.candidate_sha) and recorded.additions is None


# Every field one frozen reading is written with, paired with the reading that
# has to survive the parse for it. The pinned comment carries all of them from
# one durable write, so a value it CARRIES and the parse drops is damage
# rather than a tick part-way through: the readers behind this answer "absent"
# for it, which is what an issue that froze nothing answers too. A malformed
# candidate reads as no reading owed and the stage runs; a malformed base is
# re-frozen from a remote that has moved, so the same generation is measured
# over a different pair; a malformed count is taken again against it; and a
# malformed marker hides the whole group from the comparison that proves the
# publication has not moved.
#
# `_MINTED_EVIDENCE` is the part that write puts down in ONE go, so it is
# required rather than merely checked when present: a comment carrying late
# fields and missing one of these is the same damage read from its other end.
# The three below it are legitimately absent -- a base the remote would not
# name is recorded missing so the retry has one exact object to ask for, a
# count lands only once the diff is taken, and a generation entered before
# publication carries none of the group.
_MINTED_EVIDENCE = (
    (_late_keys.CYCLE_ID, lambda recorded: bool(recorded.cycle_id)),
    (_late_keys.GENERATION, lambda recorded: bool(recorded.generation)),
    (_late_keys.ROOT_ISSUE, lambda recorded: bool(recorded.root_issue)),
    (
        _late_keys.CURRENT_ISSUE,
        lambda recorded: bool(recorded.current_issue),
    ),
    (
        _late_keys.CANDIDATE_SHA,
        lambda recorded: bool(recorded.candidate_sha),
    ),
    (_late_keys.THRESHOLD, lambda recorded: recorded.threshold is not None),
    (_late_keys.PHASE, lambda recorded: recorded.phase is not None),
)


_FROZEN_EVIDENCE = _MINTED_EVIDENCE + (
    (_late_keys.BASE_SHA, lambda recorded: bool(recorded.base_sha)),
    (_late_keys.ADDITIONS, lambda recorded: recorded.additions is not None),
    (
        _late_keys.POST_PUBLICATION,
        lambda recorded: recorded.publication.post_publication,
    ),
    (
        _late_keys.SOURCE_STAGE,
        lambda recorded: recorded.publication.source_stage is not None,
    ),
    (
        _late_keys.PUBLISHED_PR_NUMBER,
        lambda recorded: bool(recorded.publication.published_pr_number),
    ),
    (
        _late_keys.PUBLISHED_SHA,
        lambda recorded: bool(recorded.publication.published_sha),
    ),
)


# How a record can claim a post-publication reading it cannot produce. Each is
# spelled as the park comment reads it, because what an operator has to repair
# differs by which half of the claim is missing.
_DAMAGED_EVIDENCE = (
    "the record carries frozen evidence the pinned comment cannot produce -- "
    "a field is there and is not a value this domain can read back"
)


_DAMAGED_SPENDS = (
    "the record says a hold owed route bookkeeping and cannot produce it as "
    "one group -- a member names no field this workflow closes, or is not a "
    "value the pinned comment can carry"
)


_DAMAGED_PUBLICATION = (
    "the record carries part of a publication group and not the whole of one "
    "-- the marker saying it was entered on a publication, the stage it came "
    "from, the pull request, and the head that pull request was standing on "
    "go down in one write and are not all there"
)


_DAMAGED_APPROVAL = (
    "the record says a commit is owed a push onto a pull request and cannot "
    "name the commit and the head to pin it against as a pair"
)


_DAMAGED_TRANSFER = (
    "the record says a transfer settled and still owes the sinks an account "
    "of it, and cannot produce one -- the note saying which reading proved "
    "that push landed stands over a permission, a phase, or a reading nothing "
    "here can account for"
)


_DAMAGED_RECORD_PARK = (
    "{mentions} this issue's pinned comment claims a record taken over a pull "
    "request the remote already carries, and {refusal}. None of it can be "
    "worked out from anywhere else -- the label it names has been replaced, "
    "the pull request is not the plan one beside it, the head is a commit the "
    "branch has moved off, and which reading proved a push landed is a fact "
    "about the remote at the moment of that push -- and the stage may not run "
    "over the claim either, since it would hand a reviewer a pull request "
    "nobody can say received the work, or carry a verdict nothing here can "
    "account for. Nothing was pushed and nothing was discarded. Repair the "
    "pinned comment and the next tick reads it again."
)


def _unreadable_record(
    label: WorkflowLabel | None, state: PinnedState,
) -> str:
    """Why this issue's late record may not be acted on, or "" if it may.

    Asked of the RAW fields, because the parse is what loses them: a group
    missing one member comes back as no group, and an approval missing its
    lease comes back as no approval, and both of those read to the
    reconciliations behind this as an ordinary issue with nothing owed.

    All five claims on the five stages that publish onto a pull request the
    remote already carries, and they are named off the transition graph's own
    set rather than derived from it.
    `workflow:decomposing` is the adjudication's, and it is asked TWO of them.
    """
    if label == WorkflowLabel.DECOMPOSING:
        asked = _ADJUDICATION_CLAIMS
    elif _transitions.publishes_onto_a_pull_request(label):
        asked = _CLAIMS
    else:
        return ""
    for claims, refusal in asked:
        if claims(state):
            return refusal
    return ""


def _claims_a_reading(state: PinnedState) -> bool:
    """Whether the comment carries frozen evidence the parse cannot produce.

    Three ways, and they are one damage read from three sides.

    A field the comment CARRIES that no reader will type is one every owner
    behind this treats as absent -- so the reconciliation finds nothing owed,
    the freeze re-derives the half it cannot see from a remote that has moved,
    and the stage runs over a reading nobody can defend.

    A field the comment does NOT carry at all is the same gap with nothing
    left to notice it by. The write that mints a generation puts
    `_MINTED_EVIDENCE` down in one go, so a record missing one of those is a
    record something edited -- and each reader answers for the hole exactly as
    it answers for an issue that froze nothing: no ceiling reads as a
    candidate that is never oversized, no phase as a generation standing at no
    boundary, no identity as a reading no audit line or lineage can be joined
    to, and no candidate as a record about no commit at all.

    The base is the one field asked conditionally, because a reading that
    could not freeze one is a state this domain PERSISTS -- the failure goes
    down beside the identity so the retry has an exact object to ask for. A
    COUNT beside it is what makes the absence damage: a number is taken over a
    pair, so a record carrying one and unable to show the base it was measured
    from cannot defend the answer it holds.

    A cancelled cycle is none of these. The cancellation owner reads the same
    record and ends it, and a group half-cleared on the way out is that
    owner's to finish rather than a human's to repair.
    """
    recorded = _late_state.read_late_generation(state)
    if recorded.cancelled:
        return False
    carried = [
        survives
        for key, survives in _FROZEN_EVIDENCE
        if state.get(key) is not None
    ]
    if not carried:
        return False
    if any(not survives(recorded) for survives in carried):
        return True
    if any(not survives(recorded) for _, survives in _MINTED_EVIDENCE):
        return True
    return recorded.additions is not None and not recorded.base_sha


def _claims_a_spend(state: PinnedState) -> bool:
    """Whether recorded route bookkeeping cannot be restored as one group.

    The reader hands back all of it or none of it, because the caller that
    restores a hold cannot tell which half it got: a round advanced without
    the bookmark it was spent for leaves the next re-entry rerunning a
    developer over feedback that was already answered. So an empty read
    against a key the comment still carries is the damage, and it parks here
    rather than the reconciliation quietly closing nothing.
    """
    if state.get(_late_keys.SPENDS) is None:
        return False
    return not _late_state.read_late_spends(state)


# Every raw field one publication group is written with, the marker
# included. The group is asked from EITHER end, because the marker is a member
# rather than the question: a comment carrying the stage, the pull request,
# and the head with no marker over them reads back as a pre-publication record
# -- nothing owed, nothing frozen -- and the stage below runs on a candidate
# nobody measured and nobody pushed. Asked this way the same edit is damage
# whichever member of the four it took.
_PUBLICATION_GROUP = (
    _late_keys.POST_PUBLICATION,
    _late_keys.SOURCE_STAGE,
    _late_keys.PUBLISHED_PR_NUMBER,
    _late_keys.PUBLISHED_SHA,
)


def _claims_a_publication(state: PinnedState) -> bool:
    """Whether a partial publication group cannot produce all four members.

    One durable write puts all four down together and a pre-publication record
    carries none of them, so a comment holding SOME of the group is a comment
    something edited. Which one it took makes no difference to what follows:
    the marker gone reads as an entry taken before publication, and any of the
    other three gone reads as a marker standing over nothing.

    A cancelled cycle is not one of these, for the reason `_claims_a_reading`
    gives.
    """
    if not any(state.get(key) is not None for key in _PUBLICATION_GROUP):
        return False
    recorded = _late_state.read_late_generation(state)
    if recorded.cancelled:
        return False
    return not recorded.publication.is_complete


def _claims_an_approval(state: PinnedState) -> bool:
    """Whether a recorded debt cannot produce the pair it is spent as.

    The commit and the head it is pinned against are written together and
    mean nothing apart, so either one standing alone on a stage that publishes
    onto an existing pull request is half a claim. Read raw first, because a
    value the parse rejects is exactly the damage this is looking for.
    """
    claimed = any(
        state.get(key) is not None
        for key in (_state._APPROVED_SHA, _state._APPROVED_LEASE)
    )
    if not claimed:
        return False
    return not (
        _late_approval_reading._approved_commit(state) and _late_approval_reading._approved_lease(state)
    )


# Every claim a record can make and fail to produce, in the order an operator
# reads them: the evidence itself, then the publication it was entered on,
# then the debt it says is owed, then the bookkeeping a hold left behind, and
# last the account a settled transfer still owes the sinks. Each names what
# has to be repaired, because the pieces are not interchangeable.
#
# The transfer's own reader answers for the last rather than a question worded
# here: what "cannot produce it" means for that note is its owner's to say, and
# spelled twice the two would drift, so this seam would walk past the very
# state the recovery on the other side of the same window refuses.
_CLAIMS = (
    (_claims_a_reading, _DAMAGED_EVIDENCE),
    (_claims_a_publication, _DAMAGED_PUBLICATION),
    (_claims_an_approval, _DAMAGED_APPROVAL),
    (_claims_a_spend, _DAMAGED_SPENDS),
    (_rewrite_reading.stranded_transfer_proof, _DAMAGED_TRANSFER),
)


# The two the adjudication is asked instead. It is mid-way through deciding the
# reading and the approval, so neither is a claim it has failed to produce; the
# publication group and the transfer note are records it did not write and
# cannot repair.
_ADJUDICATION_CLAIMS = (
    (_claims_a_publication, _DAMAGED_PUBLICATION),
    (_rewrite_reading.stranded_transfer_proof, _DAMAGED_TRANSFER),
)


# Whether the record still reads, by each late field one of the claims above
# judges, for a caller holding one field rather than the whole record: a
# captured completion's handoff frozen over it
# (`workflow/engine/completion_prerequisites.py`), which holds the capture
# where its field no longer reads and has no reader for any field missing
# here. The frozen evidence reads where the reading does, a publication
# member where the reading and the group whole both do, and the bookkeeping
# a hold left where it reads back as one group. The approved pair is not
# here: the adjudication legitimately leaves it half written, so its claim
# would call a move there damage.
_FIELD_READS = MappingProxyType({
    **dict.fromkeys(
        (key for key, _survives in _FROZEN_EVIDENCE),
        lambda state: not _claims_a_reading(state),
    ),
    **dict.fromkeys(
        _PUBLICATION_GROUP, lambda state: not (_claims_a_reading(state) or _claims_a_publication(state)),
    ),
    _late_keys.SPENDS: lambda state: not _claims_a_spend(state),
})


def _parks_the_damage(gate: _late_gate_models._Gate, refusal: str) -> bool:
    """Stop a tick whose record claims a reading it cannot produce.

    Announced ONCE. Nothing this process can repair is behind it, so a fresh
    notice every poll would be a mention nobody can answer any faster; a park
    already standing for the same reading is left exactly as it is.
    """
    if gate.state.get(_state._PARK_REASON) == _late_measurement_state.PARK_MEASUREMENT_FAILED:
        log.warning(
            "issue=#%d still carries a record nothing can read (%s); holding "
            "the tick without a second notice",
            gate.issue.number, refusal,
        )
        return True
    log.error(
        "issue=#%d records a post-publication claim it cannot produce (%s); "
        "refusing to run its stage over a claim nothing can check",
        gate.issue.number, refusal,
    )
    _late_park_notices._parked(
        gate, _records._reportable(gate, _late_state.read_late_generation(
            gate.state,
        )),
        refusal,
        _DAMAGED_RECORD_PARK.format(
            mentions=config.HITL_MENTIONS, refusal=refusal,
        ),
    )
    gate.gh.write_pinned_state(gate.issue, gate.state)
    return True
