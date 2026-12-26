# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Durable unauthorized-exemption parks, scoped notices, and reply consumption.

A notice receipt is recorded before its post and cleared after delivery.
The standing park must still name this candidate, and reply consumption uses
the command reading's watermark instead of swallowing a later human reply.
Why a receipt may silence a sentence but never attribute a comment is in
`docs/state-machine.md#pinned-state` ("HITL park").
"""
from __future__ import annotations

from types import MappingProxyType

from orchestrator.workflow.late_split import (
    state as _late_state,
)
from orchestrator.workflow.late_split.models import LateGeneration
from orchestrator.workflow.stages.implementing import (
    late_command as _command,
    late_gate_models as _late_gate_models,
    state as _state,
)

# The receipt each sentence this owner writes is stamped with, scoped to the
# one thing it is the answer to: the candidate a park was taken over, and the
# reply a refusal was written for. HTML comments, so both are invisible in the
# rendered thread.
_RECEIPTS = MappingProxyType({
    "parked": (
        "<!--orchestrator-unauthorized-exemption-parked:"
        "issue={issue}:candidate={scope}-->"
    ),
    "refused": (
        "<!--orchestrator-unauthorized-exemption-refused:"
        "issue={issue}:read={scope}-->"
    ),
})


def _receipt(gate: _late_gate_models._Gate, said: str, scope) -> str:
    """The receipt one sentence of ours is stamped with, scoped to its subject."""
    return _RECEIPTS[said].format(issue=gate.issue.number, scope=scope)


def _recorded_as_said(gate: _late_gate_models._Gate) -> None:
    """Catch the record up with a thread that already carries our sentence.

    An outstanding receipt says a tick died between recording a sentence and
    recording having said it. Reaching here is the thread having answered
    which side of the post that was -- everything this owner owes has been
    said -- so the record is brought into line with it.

    Nothing is owed at this point whichever sentence the receipt was for. The
    park's own notice would have taken the announcing road rather than this
    one, and the refusal's at-most-once guard asks the thread for its own
    scoped receipt rather than this field.
    """
    if gate.state.get(_state._HELD_RECEIPT) is None:
        return
    gate.state.set(_state._HELD_RECEIPT, None)
    gate.gh.write_pinned_state(gate.issue, gate.state)


def _owes_the_notice(gate: _late_gate_models._Gate, receipt: str) -> bool:
    """Whether a sentence this park recorded is still owed to the thread.

    A park carrying no such
    receipt has nothing outstanding -- the write past the post dropped it --
    so the ordinary quiet poll is answered without a request. One still
    carrying it asks the thread, for the receipt AND the author; nothing here
    writes the id ledger that says a comment is ours.
    """
    if gate.state.get(_state._HELD_RECEIPT) != receipt:
        return False
    return not _command._already_said(gate, receipt)


def _held(gate: _late_gate_models._Gate, receipt: str) -> None:
    """Make this park, and the receipt it is about to say, durable first.

    Both halves go down in one write, before the comment carrying the
    receipt exists.

    The park's flags are set here rather than left to the guard below, because
    the guard sets them AFTER it posts -- which is the window this write
    exists to close.
    """
    gate.state.set(_state._AWAITING_HUMAN, True)
    gate.state.set(_state._PARK_REASON, _command.PARK_UNAUTHORIZED_EXEMPTION)
    gate.state.set(_state._HELD_RECEIPT, receipt)
    gate.gh.write_pinned_state(gate.issue, gate.state)


def _stands_over(
    gate: _late_gate_models._Gate, generation: LateGeneration,
) -> bool:
    """Whether this park is already up, over this very candidate.

    Both halves of the park are required. The flag and the reason say somebody
    is waiting behind this question rather than behind a timeout, a dirty
    tree, or a reading nobody could take; the recorded candidate says they are
    waiting behind THIS one.

    Read off the durable record, which the freeze ahead of this call has
    already written the pair onto -- so what is compared is the commit the
    park is about rather than a count nothing persists. A park a resumed
    developer's fresh commit has moved past never reaches this owner at all:
    the road in is an exemption naming the candidate in hand, and a hold
    routes the issue to the adjudication, which clears whatever park it
    supersedes on the way.
    """
    if gate.state.get(_state._PARK_REASON) != _command.PARK_UNAUTHORIZED_EXEMPTION:
        return False
    if not gate.state.get(_state._AWAITING_HUMAN):
        return False
    recorded = _late_state.read_late_generation(gate.state)
    return recorded.candidate_sha == generation.candidate_sha


def _consumed(
    gate: _late_gate_models._Gate, answer: _command._Answer, said: int = 0,
) -> None:
    """Record what this tick read as read, and its own answer with it.

    Staged rather than written, so it lands with whatever else the caller is
    recording or not at all: a watermark moved without the answer beside it
    would drop a command nobody acted on.

    It starts at the furthest comment the READING got to, which is what the
    reader hands back rather than a fresh look at the thread.

    Then it reaches the answer this tick POSTED, and `read_through` beside the
    reading decides how far that is: over our own comments and no further.
    """
    gate.state.set(
        _state._LAST_ACTION_COMMENT_ID, answer.read_through(gate, said),
    )
