# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The wire strings and shared bounds the validating owners key on.

The pinned-state keys and the `park_reason` tokens beside them outlive this
stage: the fixing handler dispatches its own recovery off
`_REASON_PUSH_FAILED` / `_REASON_AGENT_TIMEOUT`, and a park's event carries the
same spelling. What changing one takes is
`docs/contracts.md#c-03-persisted-and-externally-consumed-formats`.

They sit in one module because the owner that writes a value is usually not the
owner that branches on it. The outcome tokens are the same shape one level up
-- a helper returns `"pushed"` / `"parked"` / `"cleared"` / `"stuck"` /
`"return"` and a different owner switches on it -- so the strings are declared
once rather than spelled twice.

What a park and an owed round record, and what drops it, is in
`docs/state-machine.md#pinned-state` ("Pinned state").
"""
from __future__ import annotations

import re
from collections.abc import Callable
from types import MappingProxyType
from typing import Any, NamedTuple

from orchestrator.github.pinned_state import PinnedState
from orchestrator.typed_values import pinned_keys as _pinned_keys, pinned_values as _pinned_values

_ReviewRoundsCommand = tuple[Any, int, str | None]

_ADD_REVIEW_ROUNDS_RE = re.compile(
    r"^\s*/orchestrator\s+add-review-rounds\s+(\d+)\s*$",
    re.IGNORECASE | re.MULTILINE,
)

_PRE_DEV_FIX_SHA = "pre_dev_fix_sha"

_REASON_PUSH_FAILED = "push_failed"

_REASON_AGENT_TIMEOUT = "agent_timeout"

_REASON_REVIEWER_TIMEOUT = "reviewer_timeout"

_REASON_REVIEWER_FAILED = "reviewer_failed"

_REASON_REVIEW_CAP = "review_cap"

# What an approval that relies on no valid verification evidence parks under.
# Durable rather than transient: a reviewer that approved without the evidence
# will not produce it by being spawned again unasked.
_REASON_REVIEWER_UNVERIFIED = "reviewer_unverified"

# What a returned reviewer's verdict parks under where the pinned comment has no
# room to persist it, or it would not read back as written: acted on unrecorded,
# it would be answered again by a second reviewer the moment the tick died.
_REASON_REVIEWER_UNRECORDED = "reviewer_unrecorded"

_REASON_REVIEWER_USAGE_LIMIT = "reviewer_usage_limit"

_REASON_REVIEWER_CYBER_POLICY = "reviewer_cyber_policy"

_REASON_SQUASH_FAILED = "squash_failed"

_OUTCOME_PARKED = "parked"

_OUTCOME_CLEARED = "cleared"

_OUTCOME_PUSHED = "pushed"

# A resume that pushes nothing and wrote a report, which is recorded pending
# its binding.
_OUTCOME_REPORTED = "reported"

# The fix-loop outcomes that can leave a recorded report for the caller to bind.
_REPORTING_OUTCOMES = frozenset((_OUTCOME_PUSHED, _OUTCOME_REPORTED))

# Set while a park stands over a requirements edit whose resume did not answer
# it.
_OPEN_DRIFT = "requirements_drift_open"

# What `validating_reviewer_owes_a_round` holds where a REPLY bought the round,
# whose words that round settles; `True` is a round no reply bought.
_ROUND_BOUGHT_BY_A_REPLY = "bought_by_a_reply"

# The requirements revision a round a reply bought is due to hand its reviewer.
_ROUND_BOUGHT_THROUGH = "validating_reviewer_round_requirements"

# The comment a review-cap grant was WRITTEN for.
_CAP_GRANTED_ON = "review_cap_granted_comment_id"

# The newest comment a continue answering a `reviewer_cyber_policy` park has
# to postdate.
_CYBER_POLICY_FLOOR = "reviewer_cyber_policy_floor_comment_id"

# The notice a `reviewer_cyber_policy` park still owes its thread.
_CYBER_POLICY_NOTICE = "reviewer_cyber_policy_notice_owed"

# What a field the comment does not carry reads as, apart from one it carries
# as `null`.
_UNSPELLED = object()

# What a continue answering a `reviewer_cyber_policy` park stages for the round
# it buys.
_FLAGGED_PARK_ANSWER = (
    _pinned_keys.AWAITING_HUMAN,
    _pinned_keys.PARK_REASON,
    _OPEN_DRIFT,
    _pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND,
    _ROUND_BOUGHT_THROUGH,
    _CYBER_POLICY_FLOOR,
)

_OUTCOME_STUCK = "stuck"

# The recovery finished and the tick is over, without anything having healed:
# the publication seam held the candidate the retry was about.
_OUTCOME_HELD = "held"

# The reading of the BRANCH is what withheld the clear, so the park stands
# exactly as it was filed. Spelled apart from `stuck` because that word is what
# licenses the fixing stage's worktree-drift reroute.
_OUTCOME_UNSETTLED = "unsettled"

# The recovery outcomes that heal nothing. Grouped here, since a caller naming
# only the words it knows reads a later addition as a recovery that happened.
_RECOVERY_HOLDS_THE_PARK = frozenset((
    _OUTCOME_STUCK, _OUTCOME_HELD, _OUTCOME_UNSETTLED,
))

_OUTCOME_RETURN = "return"

# The parks a later tick may retry silently: what they wait on can resolve
# without anyone commenting.
_VALIDATING_TRANSIENT_PARK_REASONS = frozenset(
    (_REASON_PUSH_FAILED, _REASON_AGENT_TIMEOUT, _REASON_REVIEWER_TIMEOUT, _REASON_REVIEWER_FAILED)
)

# The reviewer-side parks only the operator's `/orchestrator continue` answers.
_CONTINUE_ONLY_PARK_REASONS = frozenset((
    _REASON_REVIEWER_USAGE_LIMIT,
    _REASON_REVIEWER_CYBER_POLICY,
))

# The parks whose round is the reviewer's to redo rather than a developer's to
# answer. The drift check stands down for them while no report is owed
# (`drift._defer_validating_drift`).
_REVIEWER_SIDE_PARK_REASONS = frozenset((
    _REASON_REVIEWER_TIMEOUT,
    _REASON_REVIEWER_FAILED,
    _REASON_REVIEWER_UNVERIFIED,
    _REASON_REVIEWER_UNRECORDED,
    *_CONTINUE_ONLY_PARK_REASONS,
))


class _BothMoves(NamedTuple):
    """How a pinned field keeps this tick's move beside another road's, and the shape it keeps them in."""

    # Whether one value is spelled as the field's writers spell it.
    shaped: Callable[[Any], bool]
    # The value both moves leave: from this tick's value, the other road's,
    # and the one both moved from.
    kept: Callable[[Any, Any, Any], Any]

    def spelled(self, ours: Any, theirs: Any, since: Any) -> bool:
        """Whether both moves, and the value they moved from where there was one, are spelled as written."""
        if since is not None and not self.shaped(since):
            return False
        return self.shaped(ours) and self.shaped(theirs)


# Each pinned field a write keeps both moves of. A comment-id watermark keeps
# whichever reading went further: moved back past what the other road read, it
# would hand a comment already answered to the next reader as new, and neither
# reading went past a comment it had not read.
_BOTH_MOVES = MappingProxyType(dict.fromkeys(
    (
        _pinned_keys.LAST_ACTION_COMMENT_ID, _pinned_keys.PR_LAST_COMMENT_ID,
        "pr_last_review_comment_id", "pr_last_review_summary_id",
    ),
    _BothMoves(_pinned_values.whole_number, lambda ours, theirs, _since: max(ours, theirs)),
))


def _standing_park_reason(state: PinnedState) -> str | None:
    """The reason `state` is parked under as recorded, or None where the recorded value is not a string.

    A string no route knows is returned like any other. A hand edit leaving a
    list or an object is read as none rather than asked about a set it cannot
    be a member of.
    """
    reason = state.get(_pinned_keys.PARK_REASON)
    return reason if isinstance(reason, str) else None


def _records_the_bought_round(state: PinnedState, through: str | None) -> None:
    """Note that a reply bought a reviewer round, due to hand its reviewer the thread through `through`, if any.

    With nothing to hand, an earlier round's reach is dropped only where it is
    set, so an issue that never carried it is not given the key.
    """
    state.set(_pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND, _ROUND_BOUGHT_BY_A_REPLY)
    if through:
        state.set(_ROUND_BOUGHT_THROUGH, through)
    elif state.get(_ROUND_BOUGHT_THROUGH) is not None:
        state.set(_ROUND_BOUGHT_THROUGH, None)


def _discharges_the_owed_round(state: PinnedState) -> None:
    """Drop the note that a reviewer round is owed, and what it was due to hand.

    Together, since the revision is about that note's round and no other. The
    revision is dropped only where it is set (`_records_the_bought_round`).
    """
    state.set(_pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND, None)
    if state.get(_ROUND_BOUGHT_THROUGH) is not None:
        state.set(_ROUND_BOUGHT_THROUGH, None)


def _keeps_the_flagged_park(state: PinnedState, standing: dict) -> None:
    """Put back on `state` a `reviewer_cyber_policy` park a continue cleared this tick, as `standing` spells it.

    Put back, the park stands with its floor, so the next tick can answer the
    same continue again. A field `standing` does not carry is dropped. Nothing
    is put back where `standing` carries no such park, or `state` carries a
    park reason of its own.
    """
    if state.get(_pinned_keys.PARK_REASON) is not None:
        return
    if standing.get(_pinned_keys.PARK_REASON) != _REASON_REVIEWER_CYBER_POLICY:
        return
    for field in _FLAGGED_PARK_ANSWER:
        state.state_data.pop(field, None)
        spelled = standing.get(field, _UNSPELLED)
        if spelled is not _UNSPELLED:
            state.set(field, spelled)


def _keeps_both_moves(state: PinnedState, field: str, read: dict, since: dict) -> bool:
    """Keep on `state` both moves of `field`: this tick's, and another road's to what the comment `read` holds.

    Both moved from what `since`, the comment as read before, held. True where
    the field is one of `_BOTH_MOVES` and every value is spelled as its writers
    spell it (`_BothMoves.spelled`); False, `state` left as it is, for any
    other field or value.
    """
    both = _BOTH_MOVES.get(field)
    moves = (
        state.get(field), read.get(field), since.get(field),
    )
    if both is None or not both.spelled(*moves):
        return False
    state.set(field, both.kept(*moves))
    return True
