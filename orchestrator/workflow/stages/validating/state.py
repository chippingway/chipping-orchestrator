# Copyright 2026 Geser Dugarov
# SPDX-License-Identifier: Apache-2.0
"""The wire strings and shared bounds the validating owners key on.

The pinned-state keys and the `park_reason` tokens beside them are part of the
JSON comment live issues already carry, and they outlive this stage: the
fixing handler dispatches its own recovery off `_REASON_PUSH_FAILED` /
`_REASON_AGENT_TIMEOUT`, and dashboards group parks by the same spellings. So
renaming one is a migration of every open issue rather than a refactor.

They sit in one module because the owner that writes a value is almost never
the owner that branches on it: the cap park stamps `review_cap` and the
awaiting-human route is what reads it back to honor
`/orchestrator add-review-rounds`; the dev-fix timeout stamps
`pre_dev_fix_sha` and the silent recovery is what compares HEAD against it.
The outcome tokens are the same shape one level up -- a helper returns
`"pushed"` / `"parked"` / `"cleared"` / `"stuck"` / `"return"` and a different
owner switches on it -- so the strings are declared once rather than spelled
twice.

`_OPEN_DRIFT`, `validating_reviewer_owes_a_round`, `_CAP_GRANTED_ON`, and
`_CYBER_POLICY_FLOOR` -- with `_CYBER_POLICY_NOTICE` beside it -- are the keys
this stage lets outlive their own tick on purpose. A requirements edit resumes
the developer, and that resume can end without answering it: a question, a
timeout, a tree nobody could publish. The reply that clears such a park is a
continuation of the drift road rather than an ordinary fix -- its report is the
one the edit is owed -- so the road it belongs to has to survive the park, and
nothing else on the comment says which road a park came off. Both review stages
write it through the shared drift disposition and `in_review` reads it for the
budget a hand-back owes; it lives exactly as long as the park it was written
with, since the park clearing is what answers it. Additive: an issue without it
has no edit outstanding.

`validating_reviewer_owes_a_round` is the other, and it exists for the gap
between a reviewer-side park clearing and the round that clearing was for. The
drift check stands down for such a park because the reply -- or the silent
recovery -- belongs to the reviewer; the clear then goes out on a tick that
runs no round at all -- the recovery unparks and ends its tick, a report still
owed holds the reviewer behind it -- and the round it released runs on a later
one. The thread it releases has moved the requirements by then, so a tick
reading the park alone finds a plain edit and takes the developer's road ahead
of the reviewer the reply bought. Both roads write this down instead, and the
round that finally runs drops it -- and settles the reply where the value says
one bought it. Additive: an issue without it owes no round. Where a reply
bought the round, the note is joined by the requirements revision of the thread
through that reply, which is what the round is due to hand its reviewer, and
`_discharges_the_owed_round` is the one place both are dropped together.

`_CAP_GRANTED_ON` is the third, and it is the one record that says a cap grant
took. The notice announcing it is posted before the reviewer runs while the
round reset it announces is staged for the reviewer's own write, so a launch
the run circuit refuses keeps the sentence and discards the reset -- and the
same command has to be honored again once an agent-run grant hands the park
back. Written beside the reset, it goes down or does not with it, which is
what tells a grant still owed from one already made and stops a command the
mark was held below resetting every cap the issue later reaches.

`_CYBER_POLICY_FLOOR` is the fourth: the newest comment an
`/orchestrator continue` answering a `reviewer_cyber_policy` park has to
postdate, which is what lets one command buy one reviewer. That park writes
its own notice there, and the run charge that starts the reviewer a command
bought writes that command (`provider_stops`). The thread a park marks read
stops below any reply written while the stopped reviewer ran, the round a
command buys marks it read only as far as its own prompt quoted it, and a
reviewer interrupted, or flagged again under a park edit that never landed,
leaves the park it was bought from standing -- so the batch can still carry a
command that predates the park or already started a reviewer, and with a
newer one deleted, such a command is the newest again. It is read under that
park alone: the usage limit's park is answered by any trusted continue its
batch carries, as it always was. `_CYBER_POLICY_NOTICE` is the notice that
park still owes, landed with it ahead of posting and dropped by the write
that records the notice as the floor, so a notice never posted, or a park
edit refused behind one that was, is said or read back by a later tick
before any continue answers the park.

`_VALIDATING_TRANSIENT_PARK_REASONS`, `_REVIEWER_SIDE_PARK_REASONS`, and
`_CONTINUE_ONLY_PARK_REASONS` are the three groupings that decide behavior on
their own: the first is the set a later tick is allowed to retry silently --
membership here is what says a condition can resolve without anyone
commenting -- and the second is the set whose reply belongs to a fresh
reviewer rather than to the developer, which the drift check stands down for
as well. Four of those never retry themselves: an approval parked without
valid evidence (`reviewer_unverified`) and a verdict parked without room to be
recorded (`reviewer_unrecorded`) wait for exactly that reply, and the third
grouping holds the two that wait for a narrower one still -- the operator's
`/orchestrator continue` -- a reviewer its provider's usage limit stopped
(`reviewer_usage_limit`), since only a human can say the quota has reset, and
one the provider's cybersecurity filter stopped (`reviewer_cyber_policy`),
since another poll hands a fresh reviewer the very subject that was flagged.

`_BOTH_MOVES` is the fourth. A write laid over the pinned comment as it stands
keeps what another road wrote there and what this tick staged, and where both
moved one field it is membership here that decides whether both moves are
kept -- a comment-id watermark keeping whichever reading went further -- or
the field is one road's to say, as every other field both moved is. Both are
kept only over values spelled as the field's writers spell them: a flag where
a comment id belongs is a hand edit nobody can compare, and that move is one
road's to say too. The usage totals are no member: no stage adds to them, the
accounting checkpoint alone does, and lays what it landed onto the tick's
state as the comment's (`usage_checkpoint`), so a total both a reading and
the tick's state moved is one run counted once, never two to add up.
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
# will not produce it by being spawned again unasked, so the park waits for a
# human, and the reply to it buys the fresh reviewer that owes the evidence.
_REASON_REVIEWER_UNVERIFIED = "reviewer_unverified"

# What a returned reviewer's verdict parks under where the pinned comment has no
# room to persist it, or it would not read back as written: acted on unrecorded,
# it would be answered again by a second reviewer the moment the tick died.
# Durable for the same reason as the one above, and answered the same way.
_REASON_REVIEWER_UNRECORDED = "reviewer_unrecorded"

# What a reviewer its provider's usage limit stopped parks under. Durable
# rather than transient: the quota has not reset because another poll ran, so
# no idle tick may spend a launch finding that out. And unlike the two above,
# a reply does not answer it either -- only the operator's own
# `/orchestrator continue`, written once the quota has reset, releases it into
# a fresh reviewer. A Codex reviewer whose last turn the account's usage limit
# failed parks under it, recognized ahead of any VERDICT parse
# (`reviewer._dispatch_reviewer_result`).
_REASON_REVIEWER_USAGE_LIMIT = "reviewer_usage_limit"

# What a reviewer the provider's cybersecurity filter stopped parks under.
# Durable for the same reason, and answered the same way: the next poll would
# hand a fresh reviewer the very subject that was flagged, so only the
# operator's `/orchestrator continue` buys one. A Codex reviewer whose last turn
# that filter failed parks under it, recognized ahead of any VERDICT parse
# (`provider_stops.parks_a_provider_stop`).
_REASON_REVIEWER_CYBER_POLICY = "reviewer_cyber_policy"

# What a squash that could not be finished is filed under. Durable rather than
# event-only, because the recovery ahead of the reviewer retries it on every
# tick -- a human told to reconcile the branch or repair the comment is
# answered by the retry getting further, not by a reply -- and the reason is
# what tells that park's own notice from one to post afresh.
_REASON_SQUASH_FAILED = "squash_failed"

_OUTCOME_PARKED = "parked"

_OUTCOME_CLEARED = "cleared"

_OUTCOME_PUSHED = "pushed"

# A resume that committed nothing and wrote a report: the report is recorded
# and bound to the head the pull request already carries, so the caller routes
# the head rather than parking on it as a question. A drift resume routes it as
# it routes an `ACK:` -- the same head, re-reviewed against the new
# requirements -- and a reviewer-requested round routes it as a landed fix,
# since the report is the handover that round made.
_OUTCOME_REPORTED = "reported"

# The fix-loop outcomes that can leave a recorded report for the caller to
# bind, once its own bookkeeping -- and its relabel, where it makes one -- is
# written.
_REPORTING_OUTCOMES = frozenset((_OUTCOME_PUSHED, _OUTCOME_REPORTED))

# Whether a requirements edit resumed the developer and that resume has not
# answered it yet. Written beside the park the resume ended on and read by the
# reply that clears it, which is then the drift resume's continuation.
_OPEN_DRIFT = "requirements_drift_open"

# What that note holds where a REPLY bought the round rather than a silent
# recovery releasing one: the round owes those words a settlement wherever it
# finally runs, which is not necessarily the tick the park came off. `True` is
# the other shape -- an edit nobody delivered, which the round that discharges
# the note records nothing about.
_ROUND_BOUGHT_BY_A_REPLY = "bought_by_a_reply"

# The requirements revision a round a reply bought is due to hand its reviewer:
# the thread fingerprinted through the last reply that bought it. Written beside
# the note above and dropped with it, so the round can tell that reply -- which
# is the reviewer's to read -- from words written after it, which are a
# requirements change the developer has not answered. Additive: a round bought
# before it existed has none, and is held to the drift baseline instead.
_ROUND_BOUGHT_THROUGH = "validating_reviewer_round_requirements"

# The comment a review-cap grant was WRITTEN for. Staged beside the round
# reset it buys and carried by the same write, so it is durable exactly where
# that reset is. Additive: an issue without it has granted nothing.
_CAP_GRANTED_ON = "review_cap_granted_comment_id"

# The newest comment a continue answering a `reviewer_cyber_policy` park has
# to postdate: the park's own notice, reserved at its widest as the park is
# prepared and landed behind that notice (`review_writes.parks_the_return`) or
# by the tick that delivers it, or the continue whose reviewer the run charge
# started, landed by that start (`provider_stops.spends_the_continue`).
# Additive: a park without it is answered by any continue it has not read.
_CYBER_POLICY_FLOOR = "reviewer_cyber_policy_floor_comment_id"

# The notice a `reviewer_cyber_policy` park still owes its thread, without the
# operator mention: landed with the park ahead of its notice, and dropped by
# the write that records the notice as the floor -- the park's own behind it,
# or a later tick's that reads it back off the thread or says it again
# (`provider_stops.answers_the_park`). No continue answers the park while it
# is owed. Additive.
_CYBER_POLICY_NOTICE = "reviewer_cyber_policy_notice_owed"

# What a field the comment does not carry reads as, apart from one it carries
# as `null`.
_UNSPELLED = object()

# What a continue answering a `reviewer_cyber_policy` park stages for the round
# it buys: the park cleared, with the drift claim it stood over, the note that
# a round is owed and the thread it was bought through, and the command staged
# as the floor its reviewer's start spends.
_FLAGGED_PARK_ANSWER = (
    _pinned_keys.AWAITING_HUMAN,
    _pinned_keys.PARK_REASON,
    _OPEN_DRIFT,
    _pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND,
    _ROUND_BOUGHT_THROUGH,
    _CYBER_POLICY_FLOOR,
)

_OUTCOME_STUCK = "stuck"

# The recovery finished and the tick is over, without anything having healed.
# The size gate took the candidate the retry was about -- parked on a reading
# nobody could take, or handed the issue to the adjudication -- so the caller
# owes no follow-up, no park clear, and no relabel: it would be announcing a
# recovery that did not happen and moving a label the gate has just set.
_OUTCOME_HELD = "held"

# The reading of the BRANCH is what withheld the clear, so the park stands
# exactly as it was filed. Spelled apart from `stuck` because that word is what
# licenses the fixing stage's worktree-drift reroute, and the claim here is a
# different one: a condition that keeps failing may really be a base advance
# nobody synced, while a checkout nothing could place, or one proved to be
# carrying a commit no report describes, is a branch whose publication is the
# very thing being withheld. Rerouted on either, the park comes down and that
# checkout is published by a road staging no report debt for the head it leaves.
_OUTCOME_UNSETTLED = "unsettled"

# The recovery outcomes that heal nothing: the caller clears no park, posts no
# follow-up, and moves no label on any of them. One grouping rather than a
# tuple spelled at each road, since a caller naming only the words it knows
# reads a later addition as a recovery that happened.
_RECOVERY_HOLDS_THE_PARK = frozenset((
    _OUTCOME_STUCK, _OUTCOME_HELD, _OUTCOME_UNSETTLED,
))

_OUTCOME_RETURN = "return"

_VALIDATING_TRANSIENT_PARK_REASONS = frozenset(
    (_REASON_PUSH_FAILED, _REASON_AGENT_TIMEOUT, _REASON_REVIEWER_TIMEOUT, _REASON_REVIEWER_FAILED)
)

# The reviewer-side parks only the operator's `/orchestrator continue` answers:
# a reviewer its provider stopped, on the account's usage limit or on its
# cybersecurity filter. Short of that command no reply buys one a reviewer.
_CONTINUE_ONLY_PARK_REASONS = frozenset((
    _REASON_REVIEWER_USAGE_LIMIT,
    _REASON_REVIEWER_CYBER_POLICY,
))

# The parks whose round is the reviewer's to redo rather than a developer's to
# answer: a reviewer that timed out, crashed, or its provider stopped, and a
# returned verdict parked without its evidence or without room to be recorded.
# A reply to any of them buys a fresh reviewer -- for a provider stop, only a
# reply carrying `/orchestrator continue` -- and the drift check stands down
# for one rather than resuming the developer on an edit made under it.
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
# reading went past a comment it had not read. A watermark is spelled as its
# writers spell a comment id: a whole number, and no flag.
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

    Together, since the revision is about that note's round and no other: left
    behind, it would hold some later round to a reply that round never bought.
    It is dropped only where it is set, so an issue that never carried it is
    not given the key.
    """
    state.set(_pinned_keys.VALIDATING_REVIEWER_OWES_A_ROUND, None)
    if state.get(_ROUND_BOUGHT_THROUGH) is not None:
        state.set(_ROUND_BOUGHT_THROUGH, None)


def _keeps_the_flagged_park(state: PinnedState, standing: dict) -> None:
    """Put back on `state` a `reviewer_cyber_policy` park a continue cleared this tick, as `standing` spells it.

    Asked by a tick that holds the round the continue bought for a later one:
    the clear and the floor are the reviewer's start and return to land, so a
    hold written beside them would spend the continue with no reviewer
    started. Put back, the park stands with its floor and no round is owed,
    so the next tick answers the same continue again. A field
    `standing` does not carry is dropped. Nothing is put back where `standing`
    carries no such park, or `state` carries a park of its own.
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
    other field, and for a value the field never records -- a hand edit, a
    flag or a word where a comment id belongs -- whose move is one road's to
    say like any other field's.
    """
    both = _BOTH_MOVES.get(field)
    moves = (
        state.get(field), read.get(field), since.get(field),
    )
    if both is None or not both.spelled(*moves):
        return False
    state.set(field, both.kept(*moves))
    return True
