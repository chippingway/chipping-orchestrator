# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""Select trusted authorization-park replies and retain their consumption boundary.

The last trusted human reply supplies the decision. Stage comments may be
read through after it without consuming intervening human guidance. The
park's reading rules are in `docs/state-machine.md#pinned-state` ("HITL
park").
"""
from __future__ import annotations

from dataclasses import dataclass

from github.Issue import Issue

from orchestrator.github.client import GitHubClient
from orchestrator.github.comments import filter_trusted
from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_values as _pinned_values
from orchestrator.workflow.engine import comments as _comments
from orchestrator.workflow.stages.implementing import (
    late_authorship as _authorship,
    late_command_reading as _late_command_reading,
    late_gate_models as _late_gate_models,
    parked_replies as _parked_replies,
    state as _state,
)

# The park an adjudicated candidate takes when nothing on the record says a
# human agreed to publish it.
PARK_UNAUTHORIZED_EXEMPTION = "late_unauthorized_exemption"


@dataclass(frozen=True)
class _Answer:
    """The last word a human has written on a standing authorization park.

    `named` is the commit that reply authorizes, whole or EMPTY. Empty is a
    command nobody could act on -- an abbreviation, or an argument that is not
    an object id at all -- and it can never equal the candidate, so it takes
    the refusal road. `comment_id` is the reply itself, which is the address
    a recorded authorization is attributable to.

    `watermark` is how far the READING got, which is a different fact from
    either: the furthest comment this owner actually looked at, ours and
    untrusted ones included. It travels because it is what an answer may
    consume and no more.
    """

    named: str
    comment_id: int
    watermark: int

    def read_through(self, gate: _late_gate_models._Gate, said: int) -> int:
        """How far a tick that answered this reply may say the thread is read.

        Up from what this reading reached, over OUR OWN comments and no
        further: the first comment that is NOT ours ends the walk, whatever
        it says.

        Every id the walk passes is one nobody has to see again -- this tick
        wrote it, or an earlier one did and this reading examined it. A tick
        that posted nothing walks nothing and answers with what it read, which
        costs no request and is every other road here.
        """
        if said <= self.watermark:
            return self.watermark
        reached = self.watermark
        for landed in gate.gh.comments_after(
            gate.issue,
            self.watermark,
            state_comment_id=gate.state.comment_id,
        ):
            identified = _pinned_values.as_identity(getattr(landed, _late_command_reading._COMMENT_ID, 0))
            if identified is None or identified > said:
                break
            if not _late_command_reading._ours(landed, gate.state):
                break
            reached = identified
        return reached


@dataclass(frozen=True)
class _Reading:
    """One look at a standing park's thread, and all three answers it holds.

    Spelled as one record because the three come from ONE fetch and mean
    nothing apart from each other. `answer` is the reply to act on, `spoke`
    says whether any fresh trusted word of somebody else's is there at all --
    an already-answered run-grant command is none -- and `furthest` is how far
    this look got -- ours, untrusted comments, and that command included,
    since what a watermark records is what has been LOOKED at.

    `answer` and `spoke` are deliberately not one field: a None answer is two
    different threads. Nothing new on it is a park with nothing to do but
    stand; a last word that is guidance belongs to the ordinary resume.
    """

    answer: _Answer | None
    spoke: bool
    furthest: int


def _read_the_park(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> _Answer | None:
    """The command a human has written on this park, or None if none has.

    None for an issue not standing on this park, and wherever the last fresh
    trusted reply that is not ours is anything but the whole command.
    """
    if state.get(_state._PARK_REASON) != PARK_UNAUTHORIZED_EXEMPTION:
        return None
    if not state.get(_state._AWAITING_HUMAN):
        return None
    return _reads_the_thread(gh, issue, state).answer


def _reads_the_thread(
    gh: GitHubClient, issue: Issue, state: PinnedState,
) -> _Reading:
    """Everything one look at this park's thread can say, said at once.

    Answered from ONE fetch, so every classification is one some real
    state of the thread supports.

    The door above is the caller's. This owner answers what the thread says;
    whether anybody is waiting behind it is a fact about the record.

    A bare `/orchestrator add-agent-runs` is no word on this park -- the cut
    this reading shares with the frozen resume batch (`parked_replies`).

    A last reply with no readable id is no answer even where it is the
    command: a record made from it would name a comment nothing can locate,
    which is the one thing an authorization may not be.
    """
    examined = gh.comments_after(
        issue,
        state.get(_state._LAST_ACTION_COMMENT_ID),
        state_comment_id=state.comment_id,
    )
    replies = _parked_replies._answering(
        reply for reply in filter_trusted(examined) if not _late_command_reading._ours(reply, state)
    )
    furthest = _late_command_reading._furthest_read(
        examined, _pinned_values.as_identity(
            state.get(_state._LAST_ACTION_COMMENT_ID),
        ) or 0,
    )
    if not replies:
        return _Reading(answer=None, spoke=False, furthest=furthest)
    last = replies[-1]
    identified = _pinned_values.as_identity(getattr(last, _late_command_reading._COMMENT_ID, 0))
    if not _late_command_reading._is_the_command(last) or identified is None:
        return _Reading(answer=None, spoke=True, furthest=furthest)
    return _Reading(
        answer=_Answer(
            named=_late_command_reading._names(last),
            comment_id=identified,
            watermark=max(furthest, identified),
        ),
        spoke=True,
        furthest=furthest,
    )


def _reserved_for_the_park(reply, state: PinnedState) -> bool:
    """Whether this reply is a command only this park's own road may consume.

    Whether it is the LAST fresh reply is the caller's to ask, and it has to.

    Asked only while the park is standing. On any other issue the command is
    prose like anything else, and a reply nothing may ever consume is one
    that would sit in every later batch forever.
    """
    if state.get(_state._PARK_REASON) != PARK_UNAUTHORIZED_EXEMPTION:
        return False
    if not state.get(_state._AWAITING_HUMAN):
        return False
    return _late_command_reading._is_the_command(reply)


def _already_said(gate: _late_gate_models._Gate, marker: str) -> bool:
    """Whether this thread already carries OUR sentence under this receipt.

    Both halves of the receipt are asked (`comments.said_under`) -- the scoped
    marker and the author -- and the pinned record is not in the reading.
    """
    return _comments.said_under(
        gate.gh, gate.issue, marker,
        thread=_authorship._thread_beside_the_record(gate.issue, gate.state.comment_id),
    ) is not None
